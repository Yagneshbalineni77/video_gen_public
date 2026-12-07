"""Motion-model A/B benchmark: render the same keyframes through two motion setups and compare speed + quality fairly.

Test set: bench/motion_ab/cases.json (10 keyframes chosen to be hard in different ways: faces, hands, walking,
cartoon + readable sign, birds, paper craft, architecture, camera move, 3D macro, small-object physics).

1. render   POST every case to a motion service (motion_service /i2v) in one mode; saves the clips and the GPU seconds
            the service reports (X-Render-Seconds) into bench_runs/<tag>/.
              python tools/motion_bench.py render --url http://<gpu-box>:8700 --mode quality --tag h3_q20
2. compare  pairs two runs into BLIND side-by-side videos: left/right shuffled per case, labels hidden; the answer key
            goes to bench_runs/ab_<a>_vs_<b>/key.json. Prints the speed comparison.
              python tools/motion_bench.py compare h3_q20 flash_6
3. score    after a human has watched the pairs and written votes.json {"<case id>": "L" | "R" | "tie"}, un-blinds
            and prints win / tie / loss for B against A.
              python tools/motion_bench.py score h3_q20 flash_6 votes.json

Adoption rule (docs/MOTION_MODEL_RND_2026-12.md): the cheaper setup is adopted only if it wins or ties >= 80% of
the pairs AND it passes the pipeline's own gates."""
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "bench" / "motion_ab" / "cases.json"
RUNS = ROOT / "bench_runs"


def render(url, mode, tag, seed=42, only=None):
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    out = RUNS / tag
    out.mkdir(parents=True, exist_ok=True)
    tf = out / "timings.json"
    timings = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
    for c in cases:
        if only and c["id"] not in only:
            continue
        dst = out / f"{c['id']}.mp4"
        if dst.exists():
            print(f"{c['id']}: exists, skipped")
            continue
        img = CASES.parent / c["image"]
        t0 = time.time()
        with img.open("rb") as fh:
            r = requests.post(f"{url.rstrip('/')}/i2v", timeout=3600,
                              data={"prompt": c["prompt"], "seconds": c["seconds"], "width": c["width"],
                                    "height": c["height"], "fps": 24, "seed": seed, "mode": mode},
                              files={"image": (img.name, fh, "image/jpeg")})
        wall = time.time() - t0
        if r.status_code != 200:
            print(f"{c['id']}: FAILED {r.status_code} {r.text[:200]}")
            continue
        dst.write_bytes(r.content)
        timings[c["id"]] = {"gpu_s": float(r.headers.get("X-Render-Seconds", "nan")), "wall_s": round(wall, 1),
                            "model": r.headers.get("X-Motion-Model"), "mode": r.headers.get("X-Motion-Mode")}
        tf.write_text(json.dumps(timings, indent=1), encoding="utf-8")
        print(f"{c['id']}: {timings[c['id']]['gpu_s']:.0f} s GPU ({wall:.0f} s wall)", flush=True)
    g = [t["gpu_s"] for t in timings.values()]
    if g:
        print(f"{tag}: {len(g)} clips, mean {sum(g) / len(g):.0f} s GPU per {cases[0]['seconds']:.0f}-s clip")


def compare(a, b, seed=7):
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    out = RUNS / f"ab_{a}_vs_{b}"
    out.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    key = {}
    for c in cases:
        fa, fb = RUNS / a / f"{c['id']}.mp4", RUNS / b / f"{c['id']}.mp4"
        if not (fa.exists() and fb.exists()):
            print(f"{c['id']}: missing in one run, skipped")
            continue
        left, right = (fa, fb) if rnd.random() < 0.5 else (fb, fa)
        key[c["id"]] = {"L": left.parent.name, "R": right.parent.name}
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(left), "-i", str(right), "-filter_complex",
                        "[0:v]scale=540:-2,setsar=1[l];[1:v]scale=540:-2,setsar=1[r];[l][r]hstack=inputs=2,"
                        "drawtext=text='L':x=20:y=20:fontsize=48:fontcolor=white:box=1:boxcolor=black@0.5,"
                        "drawtext=text='R':x=w/2+20:y=20:fontsize=48:fontcolor=white:box=1:boxcolor=black@0.5",
                        "-an", "-c:v", "libx264", "-crf", "18", str(out / f"{c['id']}.mp4")], check=True)
    (out / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    (out / "votes_template.json").write_text(json.dumps({k: "L | R | tie" for k in key}, indent=1), encoding="utf-8")
    ta, tb = (json.loads((RUNS / x / "timings.json").read_text(encoding="utf-8")) for x in (a, b))
    ga = [ta[k]["gpu_s"] for k in key if k in ta]
    gb = [tb[k]["gpu_s"] for k in key if k in tb]
    if ga and gb:
        ma, mb = sum(ga) / len(ga), sum(gb) / len(gb)
        print(f"speed: {a} {ma:.0f} s/clip vs {b} {mb:.0f} s/clip -> {b} is {ma / mb:.2f}x faster (same GPU only!)")
    print(f"{len(key)} blind pairs in {out}  (watch them, fill votes_template.json, then run: score {a} {b} votes.json)")


def score(a, b, votes_path):
    out = RUNS / f"ab_{a}_vs_{b}"
    key = json.loads((out / "key.json").read_text(encoding="utf-8"))
    votes = json.loads(Path(votes_path).read_text(encoding="utf-8"))
    win = tie = loss = 0
    for cid, v in votes.items():
        v = v.strip().lower()
        if v == "tie":
            tie += 1
        elif v.upper() in ("L", "R"):
            if key[cid][v.upper()] == b:
                win += 1
            else:
                loss += 1
    n = win + tie + loss
    print(f"{b} vs {a}: {win} wins, {tie} ties, {loss} losses of {n} -> win-or-tie {100 * (win + tie) / max(1, n):.0f}% "
          f"({'PASSES' if n and (win + tie) / n >= 0.8 else 'does not pass'} the 80% rule)")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("render", "compare", "score"):
        sys.exit(__doc__)
    if a[0] == "render":
        kv = dict(zip(a[1::2], a[2::2]))
        render(kv["--url"], kv.get("--mode", "quality"), kv["--tag"], int(kv.get("--seed", 42)),
               kv.get("--only", "").split(",") if kv.get("--only") else None)
    elif a[0] == "compare":
        compare(a[1], a[2])
    else:
        score(a[1], a[2], a[3])
