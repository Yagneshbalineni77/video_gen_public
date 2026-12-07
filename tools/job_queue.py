"""
Persistent render queue — survives Spot preemptions and reboots.

Jobs are JSON files on disk (output/queue/{pending,running,done,failed}/). The runner (a systemd service,
`dextora-queue`) runs two lanes: the gpu lane runs up to QUEUE_GPU_SLOTS jobs (default 2; their clips queue at the
motion service, which renders one at a time) once the motion service is healthy; the cpu lane (Gemini + browser work, e.g. dextora_studio) runs up to QUEUE_CPU_SLOTS jobs at
once and never waits for the GPU.
Every render step caches its outputs by filename, so a job interrupted by a preemption simply runs again
after the reboot and continues where it stopped. A job that fails is retried, then parked in failed/.

    python tools/job_queue.py add --name bhojpuri_litti -- python -m dextora_cut.show influencer --lang bhojpuri ...
    python tools/job_queue.py add --lane cpu --name studio_physics -- venv/bin/python -m dextora_studio ...
    python tools/job_queue.py status
    python tools/job_queue.py run            # the service
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
Q = ROOT / "output" / "queue"
STATES = ("pending", "running", "done", "failed")
MAX_ATTEMPTS = 3
MOTION = "http://127.0.0.1:8700/health"
CPU_SLOTS = int(os.getenv("QUEUE_CPU_SLOTS", "3"))
# GPU jobs at once: the motion service still renders ONE clip at a time, but a second job does its script,
# voice, keyframes, checks and editing meanwhile — the GPU never waits between videos
GPU_SLOTS = int(os.getenv("QUEUE_GPU_SLOTS", "2"))
# Stop the VM when nothing has run or waited for this many minutes (0 = never). A Spot GPU is billed while it
# runs, so a batch box should cost only its working hours. OFF by default: enable it only on a box whose
# start-up is automated (the services and this queue start on boot and resume every job).
AUTO_STOP_MIN = float(os.getenv("QUEUE_AUTO_STOP_MIN", "0"))


def _dirs() -> None:
    for s in (*STATES, "logs"):
        (Q / s).mkdir(parents=True, exist_ok=True)


def add(name: str, argv: list[str], lane: str = "gpu") -> Path:
    _dirs()
    jid = f"{datetime.now():%Y%m%d-%H%M%S}_{name}"
    p = Q / "pending" / f"{jid}.json"
    p.write_text(json.dumps({"id": jid, "argv": argv, "lane": lane, "attempts": 0, "added": datetime.now().isoformat()}, indent=2))
    return p


def _healthy() -> bool:
    """The GPU service takes a minute or two after a boot; a GPU job never starts before it answers."""
    try:
        with urllib.request.urlopen(MOTION, timeout=5) as r:
            return bool(json.loads(r.read()).get("ok"))
    except Exception:
        return False


def _log(msg: str) -> None:
    with (Q / "logs" / "queue.log").open("a") as fh:
        fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def _start(p: Path):
    job = json.loads(p.read_text())
    job["attempts"] += 1
    (Q / "running" / p.name).write_text(json.dumps(job, indent=2))
    p.unlink()
    _log(f"START {job['id']} attempt {job['attempts']} ({job.get('lane', 'gpu')} lane)")
    fh = (Q / "logs" / f"{job['id']}.log").open("a")
    fh.write(f"\n===== attempt {job['attempts']} {datetime.now():%H:%M:%S} =====\n"); fh.flush()
    return subprocess.Popen(job["argv"], cwd=str(ROOT), stdout=fh, stderr=subprocess.STDOUT), fh, job


def _finish(name: str, fh, job: dict, rc: int) -> None:
    fh.close()
    job["finished"], job["exit"] = datetime.now().isoformat(), rc
    dest = "done" if rc == 0 else ("pending" if job["attempts"] < MAX_ATTEMPTS else "failed")
    (Q / dest / name).write_text(json.dumps(job, indent=2))
    (Q / "running" / name).unlink(missing_ok=True)
    _log(f"{'DONE' if rc == 0 else 'FAIL'} {job['id']} exit={rc} → {dest}")


def run() -> None:
    _dirs()
    for p in (Q / "running").glob("*.json"):          # interrupted by a preemption / reboot → run again
        job = json.loads(p.read_text())
        job["attempts"] = max(0, job["attempts"] - 1)   # a preemption is not a failed attempt
        (Q / "pending" / p.name).write_text(json.dumps(job, indent=2))
        p.unlink()
        _log(f"RESUME {p.stem} (was running when the machine stopped)")
    active: dict[str, tuple] = {}                       # file name → (process, log handle, job)
    waiting = False
    idle_since = time.time()
    while True:
        for name, (proc, fh, job) in list(active.items()):
            if proc.poll() is not None:
                _finish(name, fh, job, proc.returncode)
                del active[name]
        busy = [j.get("lane", "gpu") for _, _, j in active.values()]
        for p in sorted((Q / "pending").glob("*.json")):
            lane = json.loads(p.read_text()).get("lane", "gpu")
            if lane == "cpu" and busy.count("cpu") < CPU_SLOTS:
                active[p.name] = _start(p)
                busy.append("cpu")
            elif lane == "gpu" and busy.count("gpu") < GPU_SLOTS:
                if not _healthy():
                    if not waiting:
                        _log("WAIT motion service not healthy; GPU jobs wait, CPU jobs still run")
                    waiting = True
                    continue
                waiting = False
                active[p.name] = _start(p)
                busy.append("gpu")
        if active or any((Q / "pending").glob("*.json")):
            idle_since = time.time()
        elif AUTO_STOP_MIN > 0 and time.time() - idle_since > AUTO_STOP_MIN * 60:
            _log(f"IDLE {AUTO_STOP_MIN:g} min with an empty queue — stopping the VM (QUEUE_AUTO_STOP_MIN)")
            subprocess.run(["sudo", "-n", "shutdown", "-h", "now"])
            return
        time.sleep(15)


def status() -> None:
    _dirs()
    for s in STATES:
        for p in sorted((Q / s).glob("*.json")):
            j = json.loads(p.read_text())
            print(f"{s:8} {j['id']}  attempts={j['attempts']}  exit={j.get('exit', '-')}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--name", required=True)
    a.add_argument("--lane", choices=["gpu", "cpu"], default="gpu",
                   help="cpu: no GPU needed (runs in parallel, never waits for the motion service)")
    a.add_argument("argv", nargs=argparse.REMAINDER)
    sub.add_parser("run")
    sub.add_parser("status")
    args = ap.parse_args()
    if args.cmd == "add":
        argv = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
        print(add(args.name, argv, args.lane))
    elif args.cmd == "run":
        run()
    else:
        status()


if __name__ == "__main__":
    sys.exit(main())
