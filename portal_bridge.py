"""
Curriculum bridge — Dextora education portal ↔ video pipeline.

Flow:
  1. fetch_scripts(class, subject, chapter)  → pull authored scripts from the portal
  2. generate_one(item)                      → main.py --from-script (Phase 3/4, no Phase 2)
  3. store {script_id → video_path, status}  → SQLite (output/portal_videos.db)
The portal then fetches finished URLs from our API (see /api/v1/videos in server.py).

The store is the single source of truth keyed by the portal's own script `id`.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import time
import subprocess
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from config import settings

log = logging.getLogger(__name__)

PORTAL_API = os.getenv("PORTAL_API_URL", "https://dextora.org/api/v1/curriculum/video-reel-scripts")
ROOT = Path(__file__).resolve().parent
DB_PATH = settings.OUTPUT_DIR / "portal_videos.db"
RUNS_DIR = settings.OUTPUT_DIR/ "portal_runs"

# in-flight generations, so a job can be stopped by script_id (see cancel())
_RUNNING: dict = {}
_CANCELLED: set = set()
_RLOCK = threading.Lock()
# when each id was accepted by the API (perf_counter) → so we can log queue-wait, the hidden
# latency between the caller's POST returning "queued" and a worker actually starting the render.
_ENQUEUED: dict = {}


def mark_enqueued(script_id) -> None:
    """Record accept-time for a script so generate_one can log how long it waited in the queue."""
    _ENQUEUED[script_id] = time.perf_counter()


def clear_cancel(script_id) -> None:
    """Wipe any stale 'cancelled' flag for this id so a FRESH generate request is honoured.
    A cancel while a job was queued/finished leaves the id in _CANCELLED forever; without this,
    the next generate_one for the same id aborts immediately (re-generation silently fails)."""
    with _RLOCK:
        _CANCELLED.discard(script_id)


def purge(script_id) -> dict:
    """HARD-DELETE: stop it if running, remove the DB row, AND delete the run's files from
    storage. Frees the id completely so a fresh generate starts from scratch."""
    import shutil
    with _RLOCK:
        _CANCELLED.discard(script_id)
        proc = _RUNNING.pop(script_id, None)
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except Exception:
            pass
    with _db_lock, _conn() as c:
        c.execute("DELETE FROM portal_videos WHERE script_id=?", (script_id,))
    run_dir = RUNS_DIR / f"script_{script_id}"
    removed = False
    if run_dir.exists():
        try:
            shutil.rmtree(run_dir); removed = True
        except Exception as exc:
            log.warning("[bridge] purge %s: could not remove files (%s)", script_id, exc)
    log.info("[bridge] script %s PURGED (db row + files removed=%s)", script_id, removed)
    return {"script_id": script_id, "purged": True, "files_removed": removed}


def load_item(script_id):
    """The original script item stored for this id (for re-generation), or None."""
    p = RUNS_DIR / f"script_{script_id}" / "script.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def recover(script_id) -> dict:
    """Re-point the DB row to an already-finished MP4 still sitting on disk, WITHOUT re-rendering.

    Used when a row's status/video_path got wiped (e.g. a stray re-push reset a done video to
    'queued') but the actual render files are intact under renders/. Marks it done again so the
    file URL serves. Prefers the bilingual EN track; falls back to the single-track render.
    """
    renders = RUNS_DIR / f"script_{script_id}" / "renders"
    en = renders / "final_render_en.mp4"
    hi = renders / "final_render_hi.mp4"
    single = renders / "final_render.mp4"
    if en.exists():
        upsert(script_id, status="done", video_path=str(en),
               video_hi_path=str(hi) if hi.exists() else None, error=None)
        log.info("[bridge] script %s RECOVERED from disk -> EN:%s HI:%s",
                 script_id, en, hi if hi.exists() else "(none)")
        return {"script_id": script_id, "recovered": True, "bilingual": hi.exists()}
    if single.exists():
        upsert(script_id, status="done", video_path=str(single), error=None)
        log.info("[bridge] script %s RECOVERED from disk -> %s", script_id, single)
        return {"script_id": script_id, "recovered": True, "bilingual": False}
    return {"script_id": script_id, "recovered": False,
            "reason": "no finished render on disk (renders/final_render*.mp4 not found)"}


def cancel(script_id) -> dict:
    """Stop an in-flight generation for this script_id (SIGTERM its render subprocess) and
    mark it cancelled in the store. Safe whether or not it's currently running."""
    with _RLOCK:
        _CANCELLED.add(script_id)
        proc = _RUNNING.get(script_id)
    was_running = False
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            was_running = True
        except Exception:
            pass
    upsert(script_id, status="cancelled", error="cancelled by user")
    log.info("[bridge] script %s cancel requested (was_running=%s)", script_id, was_running)
    return {"script_id": script_id, "cancelled": True, "was_running": was_running}


# ── Delivery A: on-done webhook to the colleague's DB ────────────────────────────────────────────
# When a portal render finishes we POST a signed callback to WEBHOOK_URL. His system then downloads
# the file from the URLs in the payload, writes its own DB row, and (to free our disk) calls back
# `DELETE /api/v1/videos/{id}?purge=true`. We DELETE our copy only on his purge — never before he has
# it. Panel videos never reach this path, so they are never touched. Best-effort + retried; if his
# endpoint is down the render is still safe on disk and he can fall back to polling GET /videos.
def _webhook_media_url(sid, kind: str, lang: str = "") -> str:
    base = os.getenv("PUBLIC_BASE_URL", "https://videogen.dextora.org").rstrip("/")
    key = os.getenv("PORTAL_API_KEY", "")
    qs = []
    if lang:
        qs.append(f"lang={lang}")
    if key:
        qs.append(f"key={key}")
    q = ("?" + "&".join(qs)) if qs else ""
    return f"{base}/api/v1/videos/{sid}/{kind}{q}"


def _post_webhook(sid, status: str, bilingual: bool, error: str | None = None) -> None:
    """POST a signed video.done / video.error callback (blocking; called inside a daemon thread)."""
    url = os.getenv("WEBHOOK_URL", "").strip()
    if not url:
        return
    ready = status == "done"
    payload = {
        "event": "video.done" if ready else "video.error",
        "id": sid,
        "status": status,
        "bilingual": bool(bilingual),
        "video_url": _webhook_media_url(sid, "file") if ready else None,
        "video_hinglish_url": _webhook_media_url(sid, "file", "hi") if ready and bilingual else None,
        "audio_url": _webhook_media_url(sid, "audio") if ready else None,
        "audio_hinglish_url": _webhook_media_url(sid, "audio", "hi") if ready and bilingual else None,
        "thumbnail_url": _webhook_media_url(sid, "thumbnail") if ready else None,
        "error": error,
        "sent_at": _now(),
    }
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "dextora-videogen/1"}
    secret = os.getenv("WEBHOOK_SECRET", "").encode("utf-8")
    if secret:  # HMAC-SHA256 over the exact bytes → he verifies the call is from us
        headers["X-Dextora-Signature"] = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=15) as resp:
                if 200 <= resp.status < 300:
                    log.info("[bridge] webhook %s for %s -> %s", payload["event"], sid, resp.status)
                    return
                log.warning("[bridge] webhook %s for %s got HTTP %s (attempt %d)",
                            payload["event"], sid, resp.status, attempt + 1)
        except Exception as exc:
            log.warning("[bridge] webhook %s for %s failed: %s (attempt %d)",
                        payload["event"], sid, exc, attempt + 1)
        if attempt < 2:
            _sleep_backoff(attempt)
    log.error("[bridge] webhook %s for %s GAVE UP after 3 tries (file safe on disk; he can poll)",
              payload["event"], sid)


def _sleep_backoff(attempt: int) -> None:
    import time
    time.sleep([2, 5][min(attempt, 1)])


def _notify(sid, status: str, bilingual: bool, error: str | None = None) -> None:
    """Fire the callback on a daemon thread so it never blocks or breaks the render worker."""
    if not os.getenv("WEBHOOK_URL", "").strip():
        return
    threading.Thread(target=_post_webhook, args=(sid, status, bilingual, error),
                     name=f"webhook-{sid}", daemon=True).start()


# portal language → our narration profile key
LANG_MAP = {"english": "indian_english", "hindi": "hindi"}
# subject → visual style key (main.py --style)
SUBJECT_STYLE = {
    # Science → purpose-built subject style packs (CEO content guide §3)
    "physics": "physics", "mathematics": "maths",
    "chemistry": "chemistry", "biology": "biology",
    "computer science": "physics", "informatics practices": "physics",
    # Humanities / UPSC-style subjects → Vox/CGP-Grey infographic pack
    "history": "upsc", "geography": "upsc", "political science": "upsc",
    "sociology": "upsc", "psychology": "upsc",
    "economics": "upsc", "business studies": "upsc", "accountancy": "educational",
    # Languages → warm illustrated storytelling
    "english": "ghibli", "hindi": "ghibli",
}

_db_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(str(DB_PATH), timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _conn() as c:
        c.execute(
            """CREATE TABLE IF NOT EXISTS portal_videos(
                script_id INTEGER PRIMARY KEY, atom_id INTEGER, chapter_id INTEGER,
                subject_id INTEGER, class_id INTEGER, script_type TEXT, language TEXT,
                title TEXT, status TEXT, video_path TEXT, video_hi_path TEXT,
                duration INTEGER, error TEXT, updated TEXT)"""
        )
        # migrate older DBs that predate the bilingual (Hinglish) column
        cols = {r[1] for r in c.execute("PRAGMA table_info(portal_videos)")}
        if "video_hi_path" not in cols:
            c.execute("ALTER TABLE portal_videos ADD COLUMN video_hi_path TEXT")


_FIELDS = ("atom_id", "chapter_id", "subject_id", "class_id", "script_type",
           "language", "title", "status", "video_path", "video_hi_path", "duration", "error")


def upsert(script_id: int, **fields) -> None:
    init_db()
    fields = {k: v for k, v in fields.items() if k in _FIELDS}
    fields["updated"] = _now()
    with _db_lock, _conn() as c:
        exists = c.execute("SELECT 1 FROM portal_videos WHERE script_id=?", (script_id,)).fetchone()
        if exists:
            sets = ", ".join(f"{k}=?" for k in fields)
            c.execute(f"UPDATE portal_videos SET {sets} WHERE script_id=?", (*fields.values(), script_id))
        else:
            keys = ["script_id", *fields.keys()]
            c.execute(
                f"INSERT INTO portal_videos({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})",
                (script_id, *fields.values()),
            )


def get_videos(ids=None, class_id=None, subject_id=None, chapter_id=None) -> list[dict]:
    init_db()
    q, args = "SELECT * FROM portal_videos WHERE 1=1", []
    if ids:
        q += f" AND script_id IN ({', '.join('?' * len(ids))})"
        args += [int(i) for i in ids]
    for col, val in (("class_id", class_id), ("subject_id", subject_id), ("chapter_id", chapter_id)):
        if val is not None:
            q += f" AND {col}=?"
            args.append(int(val))
    q += " ORDER BY datetime(updated) DESC"   # newest first, so the admin sees latest at the top
    with _conn() as c:
        return [dict(r) for r in c.execute(q, args).fetchall()]


# ── portal API ───────────────────────────────────────────────────────────────

def fetch_scripts(class_id: int, subject_id, chapter_id) -> tuple[list, list]:
    """Pull authored scripts for one chapter → (videos, reels)."""
    payload = {"class": class_id, "subject_id": subject_id, "chapter_id": str(chapter_id)}
    req = urllib.request.Request(
        PORTAL_API, data=json.dumps(payload).encode(),
        headers={"Accept": "application/json", "Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read().decode())
    data = d.get("data", {})
    return data.get("videos", []), data.get("reels", [])


# ── generation ───────────────────────────────────────────────────────────────

def generate_one(item: dict, subject_name: str = "", class_id=None, subject_id=None,
                 bilingual: bool = False) -> bool:
    """Generate one video from a portal script item, updating the store. Returns success.

    When bilingual=True, renders BOTH an English and a Hinglish track (two MP4s with
    shared visuals); video_path stores the English file, video_hi_path the Hinglish one.
    The portal then gets both via /api/v1/videos (video_url + video_hinglish_url)."""
    sid = item["id"]
    lang = LANG_MAP.get((item.get("language") or "").strip().lower(), "indian_english")
    # Topic-aware style: subject sets the base look, but strong topic keywords in the
    # title/script pick a better-suited style (e.g. biology-about-microbes → kurzgesagt
    # vector, "solve this derivation" → whiteboard). Returns a preset key directly.
    from config import settings
    _topic_text = f"{item.get('title','')} {item.get('audio_script') or item.get('script') or ''}"
    # ASK what the video teaches when the caller did not say. The portal cannot always send a
    # subject, and without one every downstream choice — the style, and whether science visuals
    # are allowed at all — falls back to counting keywords. Counting cannot tell a topic from its
    # vocabulary: "Environmental ethics ... climate ... ecosystem" reads as science and opens the
    # molecule gate on an Ethics video. One classification call settles it, and because the answer
    # is a real subject it flows into select_style AND --subject below, so the style and the gate
    # agree. Returns "" if unsure, which leaves the previous keyword behaviour untouched.
    if not (subject_name or "").strip():
        from utils import domain_classify
        subject_name = domain_classify.classify(item.get("title", ""), _topic_text) or ""
    style = settings.select_style(subject_name, _topic_text)
    # Bilingual by default for education: always render EN + Hinglish unless AUTO_BILINGUAL is off.
    bilingual = bilingual or getattr(settings, "AUTO_BILINGUAL", True)
    run_dir = RUNS_DIR / f"script_{sid}"
    run_dir.mkdir(parents=True, exist_ok=True)

    upsert(sid, atom_id=item.get("atom_id"), chapter_id=item.get("chapter_id"),
           subject_id=subject_id, class_id=class_id, script_type=item.get("script_type"),
           language=item.get("language"), title=item.get("title"), status="generating",
           video_path=None, video_hi_path=None, duration=item.get("duration_seconds"), error=None)

    renderer = item.get("renderer", "veo")
    item_path = run_dir / "script.json"
    item_path.write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    cmd = [sys.executable, str(ROOT / "main.py"), "--from-script", str(item_path),
           "--renderer", renderer,
           "--subject", subject_name, "--style", style, "--lang", lang,
           "--output-dir", str(run_dir.relative_to(ROOT))]
    if bilingual:
        cmd.append("--bilingual")
    # Picked per script on POST /api/v1/generate and stored in script.json, so a regenerate keeps it.
    renderer = item.get("renderer") if item.get("renderer") in ("veo", "minimax") else "veo"
    cmd += ["--renderer", renderer]
    log_path = run_dir / "run.log"
    try:
        with _RLOCK:                          # a cancel that arrived before we launched wins
            if sid in _CANCELLED:
                _CANCELLED.discard(sid)
                upsert(sid, status="cancelled", error="cancelled by user")
                return False
        with log_path.open("w", encoding="utf-8") as fh:
            # Preamble: the caller reads this log via GET /api/v1/videos/{id}/log. Lead with the
            # queue-wait (POST → render start) + the routing decision, so "why is it slow" is
            # answerable at a glance before the per-stage ⏱ timeline that the subprocess prints.
            waited = time.perf_counter() - _ENQUEUED.pop(sid, time.perf_counter())
            fh.write(
                f"=== Dextora render — script {sid} ===\n"
                f"queue wait (POST → render start): {waited:.1f}s\n"
                f"subject={subject_name or '(auto)'}  style={style}  lang={lang}  bilingual={bilingual}  renderer={renderer}\n"
                f"launching pipeline subprocess…\n"
                f"{'-' * 60}\n")
            fh.flush()
            proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT,
                                    env={**os.environ, "PYTHONUTF8": "1"})
            with _RLOCK:
                _RUNNING[sid] = proc
            proc.wait()
            with _RLOCK:
                _RUNNING.pop(sid, None)
        with _RLOCK:                          # cancelled mid-render → keep 'cancelled', don't mark error
            if sid in _CANCELLED:
                _CANCELLED.discard(sid)
                upsert(sid, status="cancelled", error="cancelled by user")
                return False
        renders = run_dir / "renders"
        if bilingual:
            final_en, final_hi = renders / "final_render_en.mp4", renders / "final_render_hi.mp4"
            if proc.returncode == 0 and final_en.exists():
                upsert(sid, status="done", video_path=str(final_en),
                        video_hi_path=str(final_hi) if final_hi.exists() else None)
                log.info("[bridge] script %s done (bilingual) -> EN:%s HI:%s",
                         sid, final_en, final_hi if final_hi.exists() else "(missing)")
                _notify(sid, "done", bilingual=final_hi.exists())
                return True
        # Single render fallback (covers whiteboard/hyperframe or single-track outputs)
        final = renders / "final_render.mp4"
        if not final.exists() and (renders / "final_video.mp4").exists():
            final = renders / "final_video.mp4"
        if proc.returncode == 0 and final.exists():
            upsert(sid, status="done", video_path=str(final))
            log.info("[bridge] script %s done -> %s", sid, final)
            _notify(sid, "done", bilingual=False)
            return True
        upsert(sid, status="error", error=f"pipeline exit {proc.returncode}")
        log.warning("[bridge] script %s failed (exit %s)", sid, proc.returncode)
        _notify(sid, "error", bilingual=bilingual, error=f"pipeline exit {proc.returncode}")
        return False
    except Exception as exc:  # never let one script kill a batch
        upsert(sid, status="error", error=str(exc))
        log.warning("[bridge] script %s crashed: %s", sid, exc)
        _notify(sid, "error", bilingual=bilingual, error=str(exc))
        return False


def run_chapter(class_id: int, subject_id, chapter_id, subject_name: str = "",
                languages=("English",), types=("VIDEO",), limit=None, workers=2,
                bilingual: bool = False) -> dict:
    """Fetch a chapter's scripts and generate the selected ones. Returns a summary."""
    videos, reels = fetch_scripts(class_id, subject_id, chapter_id)
    pool: list[dict] = []
    if "VIDEO" in {t.upper() for t in types}:
        pool += videos
    if "REEL" in {t.upper() for t in types}:
        pool += reels
    langset = {l.lower() for l in languages}
    pool = [it for it in pool if (it.get("language") or "").lower() in langset]
    if limit:
        pool = pool[:limit]
    log.info("[bridge] chapter %s: generating %d scripts (langs=%s types=%s workers=%d)",
             chapter_id, len(pool), list(languages), list(types), workers)

    ok = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(generate_one, it, subject_name, class_id, subject_id, bilingual) for it in pool]
        for f in futs:
            if f.result():
                ok += 1
    summary = {"chapter_id": chapter_id, "total": len(pool), "done": ok, "failed": len(pool) - ok}
    log.info("[bridge] chapter %s complete: %s", chapter_id, summary)
    return summary


if __name__ == "__main__":
    # CLI: python portal_bridge.py <class> <subject_id> <chapter_id> [subject_name] [limit]
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s – %(message)s", datefmt="%H:%M:%S")
    ap = argparse.ArgumentParser(description="Dextora curriculum bridge — generate videos for a chapter")
    ap.add_argument("class_id", type=int)
    ap.add_argument("subject_id", type=int)
    ap.add_argument("chapter_id", type=int)
    ap.add_argument("--subject", default="", help="subject name (style brief), e.g. Chemistry")
    ap.add_argument("--langs", default="English", help="comma list: English,Hindi")
    ap.add_argument("--types", default="VIDEO", help="comma list: VIDEO,REEL")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    print(run_chapter(a.class_id, a.subject_id, a.chapter_id, a.subject,
                      tuple(a.langs.split(",")), tuple(a.types.split(",")), a.limit, a.workers))
