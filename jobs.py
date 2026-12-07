"""Shared job registry — Postgres.

The API and every worker need the SAME view of a job, so it cannot live in a
per-process dict. One table, reached over DATABASE_URL by all of them.

Columns mirror server.py's _PERSIST_KEYS exactly. `walkthrough` is a nested
dict, so it is JSONB; `extra` catches any field a future mode adds without
needing a migration.

Cancellation is cooperative: the API sets status='cancelled', and the worker
holding that render sees it on its next heartbeat and kills its own subprocess.
Signalling across containers is impossible, so pid/host are diagnostic only.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv("DATABASE_URL", "")

# Plain scalar columns. NOTE: the user column is user_email — bare `user` is a
# reserved word in Postgres. _to_dict maps it back so callers still see "user".
_COLS = (
    "id", "status", "prompt", "style", "lang", "bilingual",
    "face_id", "voice",
    "avatar_id", "avatar_preset", "avatar_position", "avatar_shape",
    "run_dir", "video", "video_en", "video_hi",
    "error", "pid", "host", "user_email",
)
_JSON_COLS = ("walkthrough",)          # real columns, but JSONB rather than text

_pool: "ConnectionPool | None" = None


def pool() -> ConnectionPool:
    """Lazily opened, thread-safe pool. The API and each worker get their own."""
    global _pool
    if _pool is None:
        url = DATABASE_URL or os.getenv("DATABASE_URL", "")
        if not url:
            raise RuntimeError("DATABASE_URL is not set (check .env)")
        _pool = ConnectionPool(
            url,
            min_size=1,
            max_size=int(os.getenv("DB_POOL_MAX", "10")),
            timeout=30.0,
            kwargs={"row_factory": dict_row},
            open=True,
        )
    return _pool


def init_db() -> None:
    with pool().connection() as conn:
        # the API and the worker start together on a fresh database, and CREATE TABLE IF NOT EXISTS is not safe
        # against a concurrent create: one process waits here until the other has committed the table
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('dextora_jobs_init'))")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id              TEXT PRIMARY KEY,
                status          TEXT        NOT NULL,
                prompt          TEXT,
                style           TEXT,
                lang            TEXT,
                bilingual       BOOLEAN     NOT NULL DEFAULT FALSE,
                face_id         TEXT,
                voice           TEXT,
                avatar_id       TEXT,
                avatar_preset   TEXT,
                avatar_position TEXT,
                avatar_shape    TEXT,
                walkthrough     JSONB,
                run_dir         TEXT,
                video           TEXT,
                video_en        TEXT,
                video_hi        TEXT,
                error           TEXT,
                pid             INTEGER,
                host            TEXT,
                user_email      TEXT,
                created         TIMESTAMPTZ NOT NULL DEFAULT now(),
                updated         TIMESTAMPTZ NOT NULL DEFAULT now(),
                extra           JSONB       NOT NULL DEFAULT '{}'::jsonb
            )""")
        conn.execute("CREATE INDEX IF NOT EXISTS jobs_created ON jobs (created DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS jobs_user    ON jobs (user_email)")
        conn.execute("CREATE INDEX IF NOT EXISTS jobs_status  ON jobs (status)")


def _to_dict(row) -> "dict | None":
    """Row → the exact shape server.py already hands the frontend."""
    if row is None:
        return None
    j = dict(row)
    extra = j.pop("extra", None) or {}
    for k in ("created", "updated"):
        if isinstance(j.get(k), datetime):
            j[k] = j[k].isoformat()          # the UI expects ISO strings
    j["user"] = j.get("user_email")          # server.py and the UI still say "user"
    j.update(extra)
    return j


def _split(job: dict) -> tuple[dict, dict]:
    """Job dict → (real columns, leftovers destined for the extra blob)."""
    row = {k: job[k] for k in _COLS if k in job}

    if "user" in job and not row.get("user_email"):
        row["user_email"] = job["user"]
    if "bilingual" in job:
        row["bilingual"] = bool(job["bilingual"])
    for k in _JSON_COLS:
        if k in job:
            row[k] = Jsonb(job[k]) if job[k] is not None else None
    handled = set(_COLS) | set(_JSON_COLS) | {"user", "created", "updated"}
    return row, {k: v for k, v in job.items() if k not in handled}


def create(job: dict) -> None:
    job = dict(job)
    job.setdefault("status", "queued")
    row, extra = _split(job)
    for k in _COLS:                      # insert every column so defaults are explicit
        row.setdefault(k, None)
    row.setdefault("bilingual", False)
    row["extra"] = Jsonb(extra)
    cols = list(row)
    sets = ",".join(f"{c}=EXCLUDED.{c}" for c in cols if c != "id")
    with pool().connection() as conn:
        conn.execute(
            f"INSERT INTO jobs ({','.join(cols)}) "
            f"VALUES ({','.join(['%s'] * len(cols))}) "
            f"ON CONFLICT (id) DO UPDATE SET {sets}, updated = now()",
            [row[c] for c in cols])


def get(job_id: str) -> "dict | None":
    with pool().connection() as conn:
        return _to_dict(conn.execute(
            "SELECT * FROM jobs WHERE id = %s", (job_id,)).fetchone())


def update(job_id: str, **fields) -> None:
    row, extra = _split(fields)

    # Never allow the primary key to be modified.
    row.pop("id", None)

    sets = []
    args = []

    for k, value in row.items():
        sets.append(f"{k} = %s")
        args.append(value)

    if extra:
        sets.append("extra = extra || %s")
        args.append(Jsonb(extra))

    sets.append("updated = now()")
    args.append(job_id)

    with pool().connection() as conn:
        conn.execute(
            f"UPDATE jobs SET {','.join(sets)} WHERE id = %s",
            args,
        )

def heartbeat(job_id: str) -> str:
    """Stamp liveness and return the CURRENT status in one round trip, so a
    running worker notices a cancel written by the API process."""
    with pool().connection() as conn:
        r = conn.execute("UPDATE jobs SET updated = now() WHERE id = %s "
                         "RETURNING status", (job_id,)).fetchone()
    return r["status"] if r else ""


def recent(limit: int = 30, user_email: str = "", is_admin: bool = False) -> list[dict]:
    q, args = "SELECT * FROM jobs", []
    if not is_admin:
        q, args = q + " WHERE user_email = %s", [user_email]
    q += " ORDER BY created DESC LIMIT %s"
    args.append(limit)
    with pool().connection() as conn:
        return [_to_dict(r) for r in conn.execute(q, args).fetchall()]


def status_counts() -> dict:
    with pool().connection() as conn:
        rows = conn.execute("SELECT status, COUNT(*) AS n FROM jobs "
                            "GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def queue_position(job_id: str) -> int:
    """1-based place in the waiting line (0 if this job is not queued)."""
    with pool().connection() as conn:
        r = conn.execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE status = 'queued' AND created <= "
            "(SELECT created FROM jobs WHERE id = %s AND status = 'queued')",
            (job_id,)).fetchone()
    return int(r["n"] or 0)


def sweep_stale(timeout_s: float = 900.0) -> int:
    """A 'running' job whose worker stopped heartbeating is dead — the container
    was killed or crashed. Mark it interrupted so the UI stops spinning."""
    with pool().connection() as conn:
        cur = conn.execute(
            "UPDATE jobs SET status = 'interrupted', updated = now(), "
            "error = 'worker stopped responding' WHERE status = 'running' "
            "AND updated < now() - make_interval(secs => %s)", (timeout_s,))
        return cur.rowcount


def migrate_from_json(path: "Path | None" = None) -> int:
    """One-shot import of the old output/runs/_jobs.json registry."""
    from config import settings
    path = path or (settings.OUTPUT_DIR / "runs" / "_jobs.json")
    if not path.exists():
        return 0
    n = 0
    for jid, j in json.loads(path.read_text(encoding="utf-8")).get("jobs", {}).items():
        if get(jid) is None:
            j["id"] = jid
            if j.get("status") in ("running", "queued"):
                j["status"] = "interrupted"      # that process is long gone
            create(j)
            n += 1
    return n


if __name__ == "__main__":
    init_db()
    print("connected to", DATABASE_URL.rsplit("@", 1)[-1])
    print("imported from _jobs.json:", migrate_from_json())
    print("rows by status:", status_counts())
