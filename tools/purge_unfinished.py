#!/usr/bin/env python3
"""Purge unfinished portal videos (error / cancelled / queued) to reclaim disk.

NEVER touches status=done (the 329 finished videos, not yet backed up) or status=generating
(mid-render). Purge removes the DB row AND the run folder, so the guard below is the safety net.

    python3 tools/purge_unfinished.py            # dry run — shows what WOULD go
    python3 tools/purge_unfinished.py --yes      # actually purge
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

BASE = os.getenv("BASE_URL", "https://videogen.dextora.org")
PURGE_STATUSES = {"error", "cancelled", "queued"}
PROTECTED_STATUSES = {"done", "generating"}


def api_key() -> str:
    for line in Path(__file__).resolve().parent.parent.joinpath(".env").read_text().splitlines():
        m = re.match(r"^PORTAL_API_KEY=(.*)$", line.strip())
        if m:
            return m.group(1)
    sys.exit("PORTAL_API_KEY not found in .env")


def get(url, key):
    req = urllib.request.Request(url, headers={"X-API-Key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    live = "--yes" in sys.argv
    key = api_key()
    rows = get(f"{BASE}/api/v1/videos", key)
    rows = rows.get("videos", rows) if isinstance(rows, dict) else rows

    protected = {r["id"] for r in rows if r.get("status") in PROTECTED_STATUSES}
    targets = [r["id"] for r in rows if r.get("status") in PURGE_STATUSES and r["id"] not in protected]

    from collections import Counter
    print("current:", dict(Counter(r.get("status") for r in rows)))
    print(f"protected (never purged): {len(protected)}")
    print(f"to purge: {len(targets)}")
    if not live:
        print("\nDRY RUN — nothing deleted. Re-run with --yes to purge.")
        return

    ok = fail = 0
    for n, i in enumerate(targets, 1):
        req = urllib.request.Request(f"{BASE}/api/v1/videos/{i}?purge=true",
                                     method="DELETE", headers={"X-API-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                ok += 1 if 200 <= r.status < 300 else 0
        except Exception as exc:
            fail += 1
            if fail <= 5:
                print(f"  fail {i}: {str(exc)[:80]}")
        if n % 40 == 0:
            print(f"  ...{n}/{len(targets)}")
    print(f"\nDONE: purged={ok} failed={fail}")


if __name__ == "__main__":
    main()
