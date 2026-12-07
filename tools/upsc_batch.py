"""
Queue a batch of UPSC videos (MiniMax, English + Hinglish) — one line per topic.

    python tools/upsc_batch.py topics.txt            # queue them all
    python tools/upsc_batch.py topics.txt --dry-run  # show what would be queued

topics.txt — one video per line: "<subject> | <topic and what it must cover>". Blank lines and # comments are
skipped. The subject picks the look (and can be overridden with a third field, the --style name):

    polity    | Basic Structure Doctrine — Kesavananda Bharati (1973), Article 368, Golaknath to Minerva Mills
    history   | Revolt of 1857 — causes, spread, leaders, why it failed, Government of India Act 1858
    geography | El Niño, La Niña and the Indian monsoon — Walker circulation, ENSO, Indian Ocean Dipole
    economy   | Repo rate and inflation — how the RBI's monetary policy works | kurzgesagt_vector

Jobs go to the GPU lane of the persistent queue (tools/job_queue.py): two run at once, the motion service renders
one clip at a time, every job resumes after a reboot, and each video passes the final scene review.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# humanities: a mature painterly editorial illustration; processes and systems: clean vector science explainer
STYLE = {
    "polity": "editorial_illustrated", "history": "editorial_illustrated", "art": "editorial_illustrated",
    "culture": "editorial_illustrated", "ethics": "editorial_illustrated", "society": "editorial_illustrated",
    "governance": "editorial_illustrated", "international relations": "editorial_illustrated",
    "geography": "kurzgesagt_vector", "environment": "kurzgesagt_vector", "ecology": "kurzgesagt_vector",
    "science": "kurzgesagt_vector", "technology": "kurzgesagt_vector", "economy": "kurzgesagt_vector",
    "disaster": "kurzgesagt_vector", "security": "editorial_illustrated",
}
PAPER = {"history": "GS Paper 1", "geography": "GS Paper 1", "art": "GS Paper 1", "culture": "GS Paper 1",
         "society": "GS Paper 1", "polity": "GS Paper 2", "governance": "GS Paper 2",
         "international relations": "GS Paper 2", "economy": "GS Paper 3", "environment": "GS Paper 3",
         "ecology": "GS Paper 3", "science": "GS Paper 3", "technology": "GS Paper 3", "disaster": "GS Paper 3",
         "security": "GS Paper 3", "ethics": "GS Paper 4"}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:48]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("topics", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    n = 0
    for raw in a.topics.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|")]
        if len(parts) < 2:
            sys.exit(f"bad line (need '<subject> | <topic>'): {raw}")
        subject, topic = parts[0].lower(), parts[1]
        style = parts[2] if len(parts) > 2 and parts[2] else STYLE.get(subject, "editorial_illustrated")
        paper = PAPER.get(subject, "General Studies")
        name = f"upsc_{slug(subject)}_{slug(topic.split('—')[0].split('-')[0])}"
        prompt = (f"UPSC CSE {paper} ({subject.title()}): {topic}. Exam-focused, factually accurate, with the "
                  f"dates, names, articles and terms an aspirant must remember, for UPSC aspirants.")
        cmd = [sys.executable, str(ROOT / "tools" / "job_queue.py"), "add", "--name", name, "--",
               "env", "MOTION_MODE=fast", "venv/bin/python", "main.py", "--renderer", "minimax", "--bilingual",
               "--style", style, "--output-dir", f"output/upsc/{name[5:]}", "--prompt", prompt]
        n += 1
        print(f"{n:2}. [{style}] {name}")
        if not a.dry_run:
            subprocess.run(cmd, check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    print(f"{'would queue' if a.dry_run else 'queued'} {n} video(s)")


if __name__ == "__main__":
    main()
