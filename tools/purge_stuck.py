#!/usr/bin/env python3
"""Purge specific STUCK jobs by id (frozen 'generating' zombies) to free their partial files.

These 8 ids were confirmed dead: frozen at phase=starting/percent=3 with No-space-left errors.
Purging removes the row + the run folder (partial keyframes/clips) — no usable video is lost.
"""
import os
import re
import sys
import urllib.request
from pathlib import Path

BASE = os.getenv("BASE_URL", "https://videogen.dextora.org")
STUCK = [298421581, 306758685, 651209022, 736852423,
         1234579519, 1240742645, 1564090461, 1891283950]


def api_key():
    for line in Path(__file__).resolve().parent.parent.joinpath(".env").read_text().splitlines():
        m = re.match(r"^PORTAL_API_KEY=(.*)$", line.strip())
        if m:
            return m.group(1)
    sys.exit("PORTAL_API_KEY not in .env")


key = api_key()
ok = fail = 0
for i in STUCK:
    req = urllib.request.Request(f"{BASE}/api/v1/videos/{i}?purge=true",
                                 method="DELETE", headers={"X-API-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            ok += 1 if 200 <= r.status < 300 else 0
            print(f"  purged {i}")
    except Exception as exc:
        fail += 1
        print(f"  fail {i}: {str(exc)[:80]}")
print(f"\nDONE: purged={ok} failed={fail}")
