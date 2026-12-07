# Dextora Creator — GPU Server Spec (Avatar / Lipsync)

**Purpose:** run the open-source **Wan-based talking-avatar model** (InfiniteTalk / Wan2.2-S2V)
that turns *avatar photo + narration audio → lipsynced talking video*. This is the only part of
the pipeline that needs a GPU. Everything else (script, TTS, reel background, compositing) keeps
running on the existing CPU server.

---

## TL;DR — what to request

**Start / budget tier (recommended to begin):**
> **1× NVIDIA L4 (24 GB)** — GCP machine type **`g2-standard-8`** (8 vCPU, 32 GB RAM),
> **200 GB SSD**, Ubuntu 22.04, CUDA 12.x. ~**$0.70/GPU-hr** on-demand.

**Comfortable tier (if we want 720p, longer clips, faster turnaround):**
> **1× NVIDIA A100 40 GB** — GCP machine type **`a2-highgpu-1g`** (12 vCPU, 85 GB RAM),
> **250 GB SSD**, Ubuntu 22.04, CUDA 12.x. ~**$3.67/GPU-hr** on-demand.

Start with the L4. It runs InfiniteTalk at 480p in ~3 min/clip. We upgrade to A100 only if we
need 720p / much longer clips / higher throughput.

---

## Full spec (hand this to infra)

| Component | Minimum (start) | Recommended |
|---|---|---|
| **GPU** | 1× NVIDIA **L4 24 GB** | 1× NVIDIA **A100 40 GB** (or L40S 48 GB) |
| GCP machine type | `g2-standard-8` | `a2-highgpu-1g` |
| vCPU | 8 | 12+ |
| System RAM | 32 GB | 64–85 GB (model offload spills to CPU RAM) |
| Disk | **200 GB SSD** (balanced/NVMe) | 250 GB SSD |
| OS | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| CUDA / driver | CUDA **12.1+**, driver **535+** | same |
| Python / torch | Python 3.10–3.11, PyTorch 2.x (cu121) | same |
| Network | egress to HuggingFace (one-time ~60 GB weight pull) | same |

**Why 200 GB disk:** Wan2.2-S2V-14B weights ~30–60 GB + InfiniteTalk weights + CUDA + venv +
render workspace. SSD (not standard HDD) matters — big weight files load faster.

**Why 24 GB is enough to start:** InfiniteTalk (Wan-based, made for long talking videos) renders
on a 24 GB card at 480p (~200 s/clip). 480p is fine because the avatar is a **small corner bubble**
on the reel, not full-frame. The 80 GB "official" number is for full-precision 720p full-frame — we
don't need that yet.

---

## Architecture (why this stays cheap)

```
[existing CPU server]  --avatar img + TTS wav-->  [GPU box: Wan microservice]
   script, TTS,                                        returns talking-head mp4
   reel background,        <--talking-head mp4--
   compositing, output
```

The GPU box runs a small inference service (one endpoint: `POST /talk` → mp4). Our main app calls
it only for the avatar step. That means:
- The GPU only burns hours during the avatar render (seconds–minutes per job), not 24/7.
- We can **spin the GPU VM up per-job / autoscale to zero** to keep cost near-nothing when idle.
- Rest of the product is unchanged.

**Access:** same as now is fine — private VM + SSH, or an internal IP the main server can reach.
No public exposure needed.

---

## Cost sanity check vs HeyGen
- HeyGen: subscription + ~$0.30–2 per minute of avatar video.
- Self-hosted L4: ~$0.70/hr → at ~3 min/render that's **~$0.035 per clip** of GPU time
  (and $0 when the box is off). Break-even vs HeyGen is almost immediate.

---
*Model:* **InfiniteTalk** (primary, built on Wan — long-form talking avatars) with **Wan2.2-S2V-14B**
as the alternative. Both are open-source and free; we only pay for the GPU hours.
