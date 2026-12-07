"""The showtime command line, called as a subprocess (it runs in its own venv in ~/.showtime)."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)
def _skill() -> Path:
    """The installed showtime skill: $SHOWTIME_SKILL, else the folder `showtime setup` recorded, else ~/showtime."""
    if os.getenv("SHOWTIME_SKILL"):
        return Path(os.environ["SHOWTIME_SKILL"])
    rec = Path.home() / ".showtime" / "skill-path"
    if rec.exists() and rec.read_text().strip():
        return Path(rec.read_text().strip())
    return Path.home() / "showtime" / "skills" / "showtime"


SKILL = _skill()
REF = SKILL / "references"


def _bin() -> str:
    # on Windows, setup writes showtime.cmd next to a POSIX `showtime` script that Windows cannot run
    name = "showtime.cmd" if os.name == "nt" else "showtime"
    return shutil.which(name) or str(Path.home() / ".showtime" / "bin" / name)


def run(*args: str, cwd: Path | None = None, timeout: int = 3600, check: bool = False) -> subprocess.CompletedProcess:
    env = {**os.environ, "NO_COLOR": "1", "SHOWTIME_READBACK": "0", "SHOWTIME_AUTO_INSTALL": "1"}
    p = subprocess.run([_bin(), *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                       timeout=timeout, env=env)
    if check and p.returncode != 0:
        raise RuntimeError(f"showtime {' '.join(args[:2])} failed ({p.returncode}): {(p.stderr or p.stdout)[-1500:]}")
    return p


def run_json(*args: str, cwd: Path | None = None, timeout: int = 3600) -> tuple[int, dict]:
    p = run(*args, "--json", cwd=cwd, timeout=timeout)
    text = p.stdout.strip()
    try:
        return p.returncode, json.loads(text[text.index("{"):]) if "{" in text else {}
    except json.JSONDecodeError:
        return p.returncode, {"raw": text[-3000:], "stderr": p.stderr[-2000:]}


def ref(name: str, start: str | None = None, end: str | None = None) -> str:
    """A showtime reference page (or the part between two headings) to brief the author with."""
    text = (REF / name).read_text()
    if start and start in text:
        text = text[text.index(start):]
    if end and end in text[1:]:
        text = text[:text.index(end, 1)]
    return text
