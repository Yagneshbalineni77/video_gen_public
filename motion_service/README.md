# Dextora Motion Service (GPU box) — self-hosted Veo replacement, UNDER TEST

Replaces exactly one step of the pipeline: **Imagen keyframe + prompt → 8s clip**, the job Veo
does in `pipeline/phase3_assets.py::_fetch_veo_clip`. Script, TTS, Imagen and assembly are
unchanged. Model: **LTX-2.5** (Lightricks, open weights), chosen for the single A100 40GB.

```
main app (CPU)  ──POST /i2v (keyframe + prompt)──►  this service (GPU, LTX-2.5)  ──mp4──►  main app
```

**Veo stays the default.** Nothing changes until the main app sets `MOTION_ENGINE=selfhost`.

## Hardware
1× A100 40GB (GCP `a2-highgpu-1g`: 12 vCPU, 85 GB RAM), 500 GB SSD, Ubuntu 22.04,
driver 550+, CUDA 12.4+. Port 8700 open only to the main app's IP. Stop the VM when idle.

## Deploy
```bash
cd motion_service
HF_TOKEN=hf_xxx bash setup.sh      # clones Lightricks/LTX-2, uv sync, pulls ~130 GB of weights
# start it with the exports setup.sh prints, then — BEFORE benchmarking:
curl -s localhost:8700/selfcheck | python3 -m json.tool
```
`/selfcheck` runs the installed CLI's `--help` and lists any flag we pass that it doesn't accept,
plus any missing weight file. The LTX-2 CLI is new and changes; if a flag is reported missing,
fix it in `ltx.py::build_cmd` (one place).

## Modes
| mode | pipeline | negatives | notes |
|---|---|---|---|
| `quality` (default) | `ti2vid_two_stages` | **work** | our no-text negative list needs this |
| `fast` | `distilled` (8+4 steps, CFG=1) | ignored | much faster; the no-text *instruction* in the prompt still applies |

40GB defaults: `LTX_QUANTIZATION=fp8-cast` (A100 has no FP8 compute, so this saves memory, not
time) and `LTX_OFFLOAD=cpu`. On an H100 try `LTX_QUANTIZATION=fp8-scaled-mm LTX_OFFLOAD=none`.

Known cost: the CLI reloads weights for every clip, so each timing includes model load. If the
benchmark is promising, the next step is to keep the pipeline in memory between requests.

## Point the main app at it
```
MOTION_ENGINE=selfhost
MOTION_SERVICE_URL=http://<gpu-box-ip>:8700
MOTION_MODE=quality            # or fast
MOTION_CONCURRENCY=1           # = number of GPUs
```

## Benchmark (the proof)
See `tools/motion_benchmark.py`: harvest real Veo clips from past renders → re-render the same
start frame + prompt here → timing, ₹/minute vs Veo, and a blind A/B page.
