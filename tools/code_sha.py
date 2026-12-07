#!/usr/bin/env python3
"""Print the code fingerprint for this checkout — the same value GET /api/version reports.

The deployed image does not contain .git (see .dockerignore), so prod cannot name its own commit.
Hashing the source that defines behaviour gives the same answer:

    python tools/code_sha.py
    curl -s https://videogen.dextora.org/api/version -H "x-api-key: $KEY"

Equal sha  -> prod is running exactly this code.
Differing  -> the deploy did not land; do not trust the build log.

Keep the glob identical to server._code_sha.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path


def code_sha(root: Path) -> str:
    h = hashlib.sha256()
    files = []
    for pat in ("*.py", "config/*.py", "pipeline/*.py", "utils/*.py", "subjects/*.py"):
        files.extend(root.glob(pat))
    for p in sorted(files, key=lambda q: str(q.relative_to(root))):
        if "__pycache__" in str(p):
            continue
        h.update(str(p.relative_to(root)).encode())
        h.update(p.read_bytes())
    for p in sorted((root / "data").glob("*.geojson")):
        h.update(p.name.encode()); h.update(str(p.stat().st_size).encode())
    return h.hexdigest()[:12]


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    print(code_sha(root))
