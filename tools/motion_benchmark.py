"""
Veo vs self-hosted motion benchmark — the evidence for replacing Veo.

Replays REAL production clips (same start frame, same prompt, same negatives Veo got) through the
GPU motion service, times every clip, and builds a blind A/B page plus a cost comparison.

    # 1. harvest cases from finished renders (needs the scene_N_clipM.prompt.json sidecars that
    #    every render now writes next to its clips; ffmpeg cuts the matching 8s of Veo footage)
    python tools/motion_benchmark.py harvest output/jobs/*/video --out bench/cases

    # 2. render every case on the GPU box, in each mode
    python tools/motion_benchmark.py run bench/cases --url http://<gpu-box>:8700 --modes quality,fast --out bench/results

    # 3. numbers + blind test page (open bench/results/blind.html, vote, then press Reveal)
    python tools/motion_benchmark.py report bench/results --cases bench/cases --gpu-hourly-usd 3.67

A case is just a folder:  case.json {"prompt", "negative", "seconds"} + start.png [+ veo.mp4].
Hand-make one for any keyframe you have; without veo.mp4 it is timed but left out of the blind test.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

VEO_USD_PER_SEC = 0.15        # Veo 3.1 Fast (docs/COSTING.md)
INR_PER_USD = 85
CLIP_SEC = 8
# clips are trimmed to fit narration: ~80 generated seconds per 60 finished (docs/COSTING.md)
CLIPS_PER_FINISHED_MIN = 10


def harvest(job_dirs: list[Path], out: Path, first_clip_only: bool) -> None:
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for vd in job_dirs:
        for side in sorted(vd.glob("scene_*_clip*.prompt.json")):
            meta = json.loads(side.read_text(encoding="utf-8"))
            if meta.get("engine") != "veo":
                continue
            idx = int(meta.get("clip_idx", 0))
            if first_clip_only and idx:
                continue
            start = Path(meta["start_image"]) if meta.get("start_image") else None
            if start is None or not start.exists():
                print(f"  skip {side.name}: start frame missing (text-to-video or cleaned up)")
                continue
            scene_mp4 = vd / f"scene_{meta['scene_id']}_veo.mp4"
            cid = f"{vd.parent.name}_s{meta['scene_id']}_c{idx}"
            cdir = out / cid
            cdir.mkdir(exist_ok=True)
            shutil.copy2(start, cdir / "start.png")
            (cdir / "case.json").write_text(json.dumps({
                "prompt": meta["prompt"], "negative": meta.get("negative", ""), "seconds": CLIP_SEC,
                "source": str(side), "veo_model": meta.get("model"),
                "veo_render_sec": meta.get("render_sec")}, indent=2), encoding="utf-8")
            if scene_mp4.exists():   # clips are plain-concatenated, so clip i = [8i, 8i+8)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(idx * CLIP_SEC),
                                "-i", str(scene_mp4), "-t", str(CLIP_SEC), "-an", "-c:v", "libx264",
                                "-crf", "18", "-pix_fmt", "yuv420p", str(cdir / "veo.mp4")], check=False)
            n += 1
            print(f"  + {cid}{'' if (cdir / 'veo.mp4').exists() else '  (no Veo reference)'}")
    print(f"{n} cases → {out}")


def run(cases: Path, url: str, modes: list[str], out: Path, seed: int) -> None:
    from utils.motion_client import MotionServiceError, render_clip
    out.mkdir(parents=True, exist_ok=True)
    res_path = out / "results.json"
    results = json.loads(res_path.read_text()) if res_path.exists() else []
    done = {(r["case"], r["mode"]) for r in results if r.get("ok")}
    for cdir in sorted(p for p in cases.iterdir() if (p / "case.json").exists()):
        c = json.loads((cdir / "case.json").read_text(encoding="utf-8"))
        for mode in modes:
            if (cdir.name, mode) in done:
                continue
            dest = out / mode / f"{cdir.name}.mp4"
            dest.parent.mkdir(parents=True, exist_ok=True)
            start = cdir / "start.png"
            print(f"  {cdir.name} [{mode}] …", end="", flush=True)
            row = {"case": cdir.name, "mode": mode}
            try:
                meta = render_clip(url, prompt=c["prompt"], negative=c.get("negative", ""),
                                   image=start if start.exists() else None, dest=dest,
                                   seconds=c.get("seconds", CLIP_SEC), mode=mode, seed=seed)
                row.update(ok=True, **meta)
                print(f" GPU {meta['render_sec']:.0f}s")
            except MotionServiceError as exc:
                row.update(ok=False, error=str(exc)[:500])
                print(f" FAILED: {str(exc)[:120]}")
            results = [r for r in results if (r["case"], r["mode"]) != (cdir.name, mode)] + [row]
            res_path.write_text(json.dumps(results, indent=2))   # after every clip → resumable


def report(results_dir: Path, cases: Path, hourly: float, seed: int) -> None:
    results = json.loads((results_dir / "results.json").read_text())
    lines = [f"GPU price: ${hourly:.2f}/hr · Veo 3.1 Fast: ${VEO_USD_PER_SEC * CLIP_SEC:.2f}/clip "
             f"(₹{VEO_USD_PER_SEC * CLIP_SEC * INR_PER_USD:.0f}) · {CLIPS_PER_FINISHED_MIN} clips per finished minute "
             f"(docs/COSTING.md)", ""]
    clips_per_min = CLIPS_PER_FINISHED_MIN
    for mode in sorted({r["mode"] for r in results}):
        rows = [r for r in results if r["mode"] == mode]
        ok = [r for r in rows if r.get("ok")]
        if not ok:
            lines.append(f"[{mode}] 0/{len(rows)} clips succeeded"); continue
        secs = [r["render_sec"] for r in ok]
        med = statistics.median(secs)
        usd_clip = med / 3600 * hourly
        veo_clip = VEO_USD_PER_SEC * CLIP_SEC
        lines += [
            f"[{mode}] {len(ok)}/{len(rows)} clips OK · GPU sec/clip median {med:.0f} "
            f"(min {min(secs):.0f}, max {max(secs):.0f})",
            f"   cost/clip ${usd_clip:.3f} vs Veo ${veo_clip:.2f}  →  {usd_clip / veo_clip:.1%} of Veo",
            f"   per finished minute: ₹{usd_clip * clips_per_min * INR_PER_USD:.0f} vs Veo "
            f"₹{veo_clip * clips_per_min * INR_PER_USD:.0f} · GPU-minutes per reel-minute "
            f"{med * clips_per_min / 60:.1f} (one GPU, back to back)",
            "   note: includes per-clip model load (CLI reloads weights); assumes the GPU is only "
            "billed while rendering — idle hours are extra.", ""]
    summary = "\n".join(lines)
    (results_dir / "summary.txt").write_text(summary, encoding="utf-8")
    print(summary)

    # blind A/B: every self-hosted clip that has a Veo reference, sides shuffled
    rng = random.Random(seed)
    pairs = []
    for r in results:
        veo = cases / r["case"] / "veo.mp4"
        mine = results_dir / r["mode"] / f"{r['case']}.mp4"
        if r.get("ok") and veo.exists() and mine.exists():
            rel = lambda p: os.path.relpath(p, results_dir)
            veo_left = rng.random() < 0.5
            pairs.append({"a": rel(veo if veo_left else mine), "b": rel(mine if veo_left else veo),
                          "k": base64.b64encode(json.dumps(  # lightly hidden so voters don't see it
                              {"veo": "a" if veo_left else "b", "mode": r["mode"]}).encode()).decode()})
    rng.shuffle(pairs)
    (results_dir / "blind.html").write_text(_blind_html(pairs), encoding="utf-8")
    print(f"blind test: {len(pairs)} pairs → {results_dir / 'blind.html'}")


def _blind_html(pairs: list[dict]) -> str:
    cards = "\n".join(
        f'<section data-i="{i}" data-k="{p["k"]}"><h2>Pair {i + 1} of {len(pairs)}</h2><div class="row">'
        f'<video src="{html.escape(p["a"])}" controls loop muted playsinline></video>'
        f'<video src="{html.escape(p["b"])}" controls loop muted playsinline></video></div>'
        f'<div class="vote"><button data-v="a">Left is better</button><button data-v="tie">Tie</button>'
        f'<button data-v="b">Right is better</button></div></section>' for i, p in enumerate(pairs))
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Motion Blind Test</title>
<style>
:root{{--bg:#fafaf7;--fg:#1b1b1b;--muted:#6b6b6b;--card:#fff;--line:#e3e1da;--accent:#2f6fde}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141414;--fg:#ececec;--muted:#9a9a9a;--card:#1e1e1e;--line:#333;--accent:#7aa7ff}}}}
body{{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:24px 16px}}
section{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:16px 0}}
h2{{font-size:15px;margin:0 0 10px;color:var(--muted)}} .row{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
video{{width:100%;border-radius:6px;background:#000}} @media (max-width:640px){{.row{{grid-template-columns:1fr}}}}
.vote{{display:flex;gap:8px;margin-top:10px}} button{{flex:1;padding:9px;border:1px solid var(--line);border-radius:6px;background:transparent;color:var(--fg);cursor:pointer;font:inherit}}
button.on{{background:var(--accent);border-color:var(--accent);color:#fff}} #out{{white-space:pre-wrap;font-family:ui-monospace,monospace}}
</style></head><body>
<h1>Motion blind test</h1><p>Each pair is the same start frame and prompt. One clip is Veo, one is self-hosted. Pick the better one, or Tie. Press Reveal when you're done.</p>
{cards}
<section><button id="reveal">Reveal results</button><div id="out"></div></section>
<script>
const KEY='motion-blind-votes'; let votes={{}}; try{{votes=JSON.parse(localStorage.getItem(KEY)||'{{}}')}}catch(e){{}}
const save=()=>{{try{{localStorage.setItem(KEY,JSON.stringify(votes))}}catch(e){{}}}};
document.querySelectorAll('section[data-i]').forEach(s=>{{const i=s.dataset.i;
  s.querySelectorAll('button').forEach(b=>{{if(votes[i]===b.dataset.v)b.classList.add('on');
    b.onclick=()=>{{votes[i]=b.dataset.v;save();s.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b))}}}})}});
document.getElementById('reveal').onclick=()=>{{const t={{}};
  document.querySelectorAll('section[data-i]').forEach(s=>{{const v=votes[s.dataset.i]; if(!v)return;
    const k=JSON.parse(atob(s.dataset.k)); const m=t[k.mode]||(t[k.mode]={{win:0,tie:0,loss:0}});
    if(v==='tie')m.tie++; else if(v===k.veo)m.loss++; else m.win++;}});
  document.getElementById('out').textContent=Object.entries(t).map(([m,c])=>{{const n=c.win+c.tie+c.loss;
    return `${{m}}: self-hosted won ${{c.win}}, tied ${{c.tie}}, lost ${{c.loss}} of ${{n}} → wins+ties ${{Math.round(100*(c.win+c.tie)/n)}}%`}}).join('\\n')||'No votes yet.'}};
</script></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("harvest"); h.add_argument("job_dirs", nargs="+", type=Path)
    h.add_argument("--out", type=Path, required=True); h.add_argument("--first-clip-only", action="store_true",
                   help="only clip 0 of each scene (starts from the real Imagen keyframe)")
    r = sub.add_parser("run"); r.add_argument("cases", type=Path); r.add_argument("--url", required=True)
    r.add_argument("--modes", default="quality,fast"); r.add_argument("--out", type=Path, required=True)
    r.add_argument("--seed", type=int, default=42)
    p = sub.add_parser("report"); p.add_argument("results", type=Path); p.add_argument("--cases", type=Path, required=True)
    p.add_argument("--gpu-hourly-usd", type=float, default=3.67, help="a2-highgpu-1g on-demand ≈ $3.67")
    p.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    if a.cmd == "harvest":
        harvest(a.job_dirs, a.out, a.first_clip_only)
    elif a.cmd == "run":
        run(a.cases, a.url, [m.strip() for m in a.modes.split(",") if m.strip()], a.out, a.seed)
    else:
        report(a.results, a.cases, a.gpu_hourly_usd, a.seed)


if __name__ == "__main__":
    main()
