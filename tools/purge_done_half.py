#!/usr/bin/env python3
"""Purge HALF of the done videos to free disk (IRREVERSIBLE — files are deleted).

Writes a manifest of everything it purges FIRST, so the set can be re-rendered later.
Deletes the lower-ID half (rough 'older' proxy — the API exposes no timestamp).

    python3 tools/purge_done_half.py            # dry run
    python3 tools/purge_done_half.py --yes      # purge
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

BASE = os.getenv("BASE_URL", "https://videogen.dextora.org")


def api_key():
    for line in Path(__file__).resolve().parent.parent.joinpath(".env").read_text().splitlines():
        m = re.match(r"^PORTAL_API_KEY=(.*)$", line.strip())
        if m:
            return m.group(1)
    sys.exit("PORTAL_API_KEY not in .env")


def main():
    live = "--yes" in sys.argv
    key = api_key()
    req = urllib.request.Request(f"{BASE}/api/v1/videos", headers={"X-API-Key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.loads(r.read())
    rows = rows.get("videos", rows) if isinstance(rows, dict) else rows

    done = sorted([r for r in rows if r.get("status") == "done"], key=lambda r: r["id"])
    half = done[: len(done) // 2]                    # lower-ID half
    manifest = [{k: r.get(k) for k in ("id", "title", "class_id", "subject_id",
                                       "chapter_id", "language", "duration")} for r in half]
    mpath = Path(__file__).resolve().parent.parent / "output" / "purged_manifest.json"
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, indent=2))
    print(f"done total={len(done)}  ->  purging half={len(half)}  (keeping {len(done)-len(half)})")
    print(f"manifest of purged set written: {mpath}")

    if not live:
        print("\nDRY RUN — nothing deleted. Re-run with --yes.")
        return

    ok = fail = 0
    for n, r in enumerate(half, 1):
        dreq = urllib.request.Request(f"{BASE}/api/v1/videos/{r['id']}?purge=true",
                                      method="DELETE", headers={"X-API-Key": key})
        try:
            with urllib.request.urlopen(dreq, timeout=60) as resp:
                ok += 1 if 200 <= resp.status < 300 else 0
        except Exception as exc:
            fail += 1
            if fail <= 5:
                print(f"  fail {r['id']}: {str(exc)[:80]}")
        if n % 30 == 0:
            print(f"  ...{n}/{len(half)}")
    print(f"\nDONE: purged={ok} failed={fail}")


if __name__ == "__main__":
    main()
