"""Seed-diversity audit (the metric from the ReDiverse paper, arXiv 2611.18550) for OUR generated clips/images.
DINO diversity = mean pairwise cosine distance (x100) between the samples of one prompt. Low = the generator repeats itself.
Needs torch + transformers (CPU is fine) and ffmpeg.  Weights: facebook/dinov2-small (downloaded once).
  python tools/seed_diversity.py --group coil a.mp4 b.mp4 c.mp4 --group gym x.mp4 y.mp4 [--out report.json]
"""
import argparse, itertools, json, subprocess, sys, tempfile
from pathlib import Path
import numpy as np


def frames(path, n=4):
    """n evenly spaced frames of a clip (or the image itself) as PIL images."""
    from PIL import Image
    p = Path(path)
    if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        return [Image.open(p).convert("RGB")]
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    dur = float(out or 1)
    imgs = []
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            t = dur * (i + 0.5) / n
            f = Path(td) / f"{i}.png"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(p), "-frames:v", "1", str(f)])
            if f.exists():
                imgs.append(Image.open(f).convert("RGB").copy())
    return imgs


def embed(model, proc, imgs):
    import torch
    with torch.no_grad():
        x = proc(images=imgs, return_tensors="pt")
        e = model(**x).last_hidden_state[:, 0]
    e = torch.nn.functional.normalize(e, dim=-1).numpy()
    v = e.mean(0)
    return v / np.linalg.norm(v)


def diversity(vecs):
    d = [1 - float(a @ b) for a, b in itertools.combinations(vecs, 2)]
    return 100 * float(np.mean(d)), 100 * float(np.min(d))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", nargs="+", action="append", required=True, metavar=("NAME", "FILE"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    from transformers import AutoImageProcessor, AutoModel
    proc = AutoImageProcessor.from_pretrained("facebook/dinov2-small")
    model = AutoModel.from_pretrained("facebook/dinov2-small").eval()
    rep = {}
    for g in a.group:
        name, files = g[0], g[1:]
        vecs = [embed(model, proc, frames(f)) for f in files]
        mean, lo = diversity(vecs)
        pair = {f"{Path(x).stem} vs {Path(y).stem}": round(100 * (1 - float(vecs[i] @ vecs[j])), 1)
                for (i, x), (j, y) in itertools.combinations(enumerate(files), 2)}
        rep[name] = {"n": len(files), "diversity": round(mean, 1), "closest_pair": round(lo, 1), "pairs": pair}
        print(f"{name:10s} n={len(files)}  diversity={mean:5.1f}  closest pair={lo:5.1f}")
        for k, v in pair.items():
            print(f"    {k:32s} {v}")
    if a.out:
        Path(a.out).write_text(json.dumps(rep, indent=1), encoding="utf8")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    raise SystemExit(main())
