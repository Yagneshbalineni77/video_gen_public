#!/usr/bin/env python3
"""NUKE: purge EVERY portal video (all statuses) — removes rows AND all run folders.

IRREVERSIBLE. Frees maximum disk. Writes a manifest of what existed first.

    python3 tools/purge_all.py            # dry run — counts only
    python3 tools/purge_all.py --yes      # purge everything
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


key = api_key()
req = urllib.request.Request(f"{BASE}/api/v1/videos", headers={"X-API-Key": key})
with urllib.request.urlopen(req, timeout=30) as r:
    rows = json.loads(r.read())
rows = rows.get("videos", rows) if isinstance(rows, dict) else rows

from collections import Counter
print("current:", dict(Counter(x.get("status") for x in rows)), "| total", len(rows))

manifest = [{k: r.get(k) for k in ("id", "title", "status", "class_id", "subject_id",
                                   "chapter_id", "language")} for r in rows]
mpath = Path(__file__).resolve().parent.parent / "output" / "purge_all_manifest.json"
mpath.parent.mkdir(parents=True, exist_ok=True)
mpath.write_text(json.dumps(manifest, indent=2))
print(f"manifest of ALL {len(rows)} written: {mpath}")

if "--yes" not in sys.argv:
    print("\nDRY RUN — nothing deleted. Re-run with --yes to purge EVERYTHING.")
    sys.exit()

ids = [r["id"] for r in rows]
ok = fail = 0
for n, i in enumerate(ids, 1):
    dreq = urllib.request.Request(f"{BASE}/api/v1/videos/{i}?purge=true",
                                  method="DELETE", headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(dreq, timeout=60) as resp:
            ok += 1 if 200 <= resp.status < 300 else 0
    except Exception as exc:
        fail += 1
        if fail <= 5:
            print(f"  fail {i}: {str(exc)[:80]}")
    if n % 40 == 0:
        print(f"  ...{n}/{len(ids)}")
print(f"\nDONE: purged={ok} failed={fail}")
