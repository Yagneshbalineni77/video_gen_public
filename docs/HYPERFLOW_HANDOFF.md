# HANDOFF: test HyperFlow H3 Flash on a cheap GPU (read this first on the GPU box)

**Status (6 Dec 2026, evening):** the test box is set up and the bench is rendering. Everything was done over SSH from the
laptop; nobody needs to log in to the box. The full research is in `docs/MOTION_MODEL_RND_2026-12.md`.

## The box we actually got

**Machine.** `test-gpu-cctv`, a GCP `g2-standard-4` in asia-southeast1-c.
- Hardware: 1× L4 24 GB, 4 vCPU, **16 GB RAM**, on-demand. SSH user `kotes`; the IP comes from the colleague.
- Smaller than the g2-standard-32 we asked for, but enough. Both vendors measured their **ComfyUI** path on 24 GB GPUs in
  16 GB-RAM PCs. Only the Flash *Python* package needs ≥ 69 GiB of RAM, and we don't use it.

**Driver fix (Secure Boot).** It was broken since 4 Dec:
- Someone had installed `nvidia-dkms-620-server-open`. DKMS signed its module with a local key that was never enrolled, so
  Secure Boot rejected it, and `nvidia-smi` failed with "Driver/library version mismatch".
- Fixes applied:
  - removed the DKMS module for the running kernel;
  - Canonical's **signed** `linux-modules-nvidia-620-server-open` module loads instead;
  - `/etc/depmod.d/dextora-nvidia-signed.conf` pins it.
- Every change is logged, with undo commands, in `~/dextora/CCTV_STOPPED.txt`.

**CCTV project.** Stopped per the owner: `ollama.service` is stopped and disabled. No other user's files were touched.

**Layout in `~/dextora`.**
- `venv/` (Python 3.12, torch 2.14.1+cu130), `comfy/` (ComfyUI v0.47.3).
- Custom nodes: ComfyUI-HyperFlow-Flash, ComfyUI-piFlow.
- `repo/` holds `motion_service/` (including the new `flash.py`), `tools/motion_bench.py` and `bench/motion_ab/`.
- Logs are in `logs/`.

**Scripts.**
- `setup_box.sh` and `download_models.sh`: idempotent; rerun to resume.
- `run_bench.sh`: starts ComfyUI (`--fast-disk`), then serves `MOTION_MODEL=pih3`, then `flash`, on 127.0.0.1:8700, and
  renders the bench into `repo/bench_runs/`.

**Not installed: Spark-Attn.** pi-H3's recommended sparse-attention kernel was skipped, so pi-H3 runs with dense attention
(slower, same quality). The built-in Sol-Attn node is skipped on purpose, because its README says it visibly degrades
pi-H3.

## The goal, in one line

Keep **MiniMax H3 quality** but run on a **smaller, cheaper GPU**, so the GPU cost per clip goes down. The owner's
words: "same MiniMax quality, something fast and less VRAM consuming, so GPU cost goes down."

## Where we are

**Production motion today:**
- **Model:** MiniMax H3 open weights, pruned bf16, through ComfyUI. Code is `motion_service/h3.py` and `server.py`. The endpoint is `POST /i2v`, which returns an mp4 plus `X-Render-Seconds`.
- **GPU:** 1× A100 80GB spot, Singapore.
- **Mode:** `MOTION_MODE=quality` means 20 steps. The `fast` mode is the 8-step LightX2V Turbo v1.0 LoRA, used only by `dextora_cut/persona.py`.
- **Speed and cost:** ~4.8 GPU-min per 8-s clip, ≈ ₹28 per clip, ≈ ₹175–220 per finished minute of motion.

**Why H3 at all:** the whole top of the open-weights image-to-video board is the H3 family. On the Artificial Analysis v2.1 board:
- with audio: H3 1135, HyperFlow H3 (8-step LoRA) 1121, Pika H3 Flex 1116
- silent: HyperFlow H3 **1123**, H3 1109
- for comparison: LTX-2.5 916, Veo 3.1 Fast 932 (closed)

**Ruled out:**
- MAGI-2 needs 8 GPUs.
- Wan 3.0 is not open weights.
- Cosmos3 needs 4–8 H100s.

## The candidate: HyperFlow H3 Flash (Video Rebirth, 6 Nov 2026)

These facts come from its README (https://raw.githubusercontent.com/Video-Rebirth/hyperflow-h3-flash/main/README.md); **re-read it on the box**.

**Model**
- MiniMax H3 compressed to **13.7B** (fl2va / i2v) and 13.9B (ref2va). Method: structural pruning, low-rank factorisation, then INT8 "convrot" quantisation.
- Weights: `VideoRebirthAI/hyperflow-h3-flash`.
- **Steps:** 4, 6 (default) or 8, with no CFG and no negative prompt.
- **Output:** 5.2–15 s at 24 fps, default 1344×768, frames on the 17n+5 grid, sizes in multiples of 32. Joint 32 kHz stereo audio (we drop it).

**Memory**
- GPU: INT8 ≈ 16 GB per task. GGUF Q4_K_M 9.1 GB, Q8_0 14.9 GB.
- README: "runs on 24 GB and 32 GB GPUs in PCs with 16 GB of system RAM" (GGUF / ComfyUI path).
- The Python INT8 path needs **≥ 69 GiB system RAM** with an fp8 text encoder offloaded, or ≥ 91 GiB with bf16.
- The text encoder (Qwen3-VL-32B) also comes as nvfp4_awq (15.7 GB), **but NVFP4 needs a Blackwell GPU**. On an L4 (Ada), use fp8. On an A100 (Ampere), there is no fp8, so use bf16.

**Published speed (5.2-s clip, 6 steps, 1344×768)**

| GPU | Runtime | Time |
|---|---|---|
| RTX 4090 | ComfyUI INT8 | **152 s** |
| RTX 3090 | GGUF | 315 s |
| RTX 5090 | ComfyUI INT8 | 83 s |
| RTX PRO 6000 | ComfyUI INT8 | 53 s |
| 1× H200 | Python INT8 | 36 s |

There is **no L4 number**: that is what we measure. A third party (Kijai) found it only "~10%" faster than the full pruned H3 on big cards. Its real advantage is memory: it fits on cheap cards.

**Quality:** **no published numbers.** The "Hyperflow H3" entry on the leaderboard is the 8-step LoRA on the *full* H3 (Sep 2026), not Flash. So whether Flash keeps H3's quality is exactly what this test decides.

**Runtimes**
- ComfyUI ≥ 0.43, with 0.44 tested for INT8. Templates are `hyperflow_i2v`, `hyperflow_flf2v`, `hyperflow_t2v`, `hyperflow_ref2v` and their `*_int8` versions.
- GGUF needs `city96/ComfyUI-GGUF` plus the repo's `integrations/ComfyUI-HyperFlow-Flash` nodes.
- **ComfyUI INT8 needs PyTorch CUDA 13.0+**, or `--enable-triton-backend`.
- Python package `hyperflow-h3-flash` (diffusers ≥ 0.40, PyTorch 2.6+), with a CLI.
- LoRAs trained on the full H3 do **not** load on Flash.
- The first download is about 90 GB (about 68 GB with the fp8 text encoder).

**Licence:** the MiniMax H3 Community License, the same as today.
- No hosting in the US, EU, UK or South Korea. Singapore and Mumbai are fine.
- Over US$20M revenue needs MiniMax approval.
- The product UI must display "MiniMax H3".
- Do not train or distill another model on H3 outputs.

## Second candidate on the same box: pi-H3 1.5 (2-step H3 adapter), added 6 Dec 2026

**What it is**
- A **2-step** (or 4-step) distilled adapter for MiniMax H3, by Hansheng Chen (Stanford/Luma).
- Releases: 1.0 on 21 Nov, **1.5 on 2 Dec 2026**.
- Weights: `Lakonik/pi-H3`. Licence: the MiniMax H3 Community License, the same as ours (it is not non-commercial).

**ComfyUI**
- Code: `github.com/Lakonik/ComfyUI-piFlow` (`docs/piH3.md`, workflows in `workflows/`).
- Put the adapter in `models/loras` on top of `minimax_h3_fl2va_pruned_int8_convrot.safetensors` from Comfy-Org/MiniMax-H3, the **same pruned INT8 base family as Flash**.
- Adapter: `pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors` (2.19 GB).
- "DWD" decodes without the VAE decoder.

**Published speed (5-s clip, 768p, 2 steps)**

| GPU | Setup | Time |
|---|---|---|
| RTX 3090 | INT8 ComfyUI | **34.6 s** |
| H100 | per-stage sum | 6.2 s |
| B200 | — | 3.8 s |

Compare Flash: 152 s on an RTX 4090 at 6 steps.

**Our own check (6 Dec 2026, laptop → hosted demo `Lakonik/pi-H3`, image-to-video)**
- Rendered 2 of our bench keyframes at 2 steps, 9:16 768×1344, 5 s:
  - `duck_in_1`: 23.7 s GPU
  - `jasmine_1`: 16.2 s GPU
- Both are clean at full resolution:
  - the HOA sign text stays sharp in every frame;
  - the face holds through the laugh and walk;
  - no extra limbs or morphing.
- Clips and the Omni side-by-sides are in `D:\movies1\_repos\repo_test_outputs\pih3_1_5\`.
- The anonymous ZeroGPU quota stopped the run after 2 clips. A free HF token is needed for the other 8.

**On the L4**
- Render the bench a third time with pi-H3: `--tag pih3_l4`.
- Compare it with `h3_q20` exactly like Flash.
- If it passes the 80 % rule, it is likely the cheapest option. 2 steps against Flash's 6 should be about 2–3× less GPU time per clip.

## Steps on the L4 box (g2-standard-32: 1× L4 24 GB, 128 GB RAM, Singapore)

1. **Check the box.** Run `nvidia-smi` (expect L4, driver 580+, CUDA 13) and `free -g` (about 128 GB). Clone this repo.
2. **Install** ComfyUI (≥ 0.44) with PyTorch for CUDA 13. Add ComfyUI-GGUF and the HyperFlow nodes, following the Flash README exactly.
   Download the Flash **INT8** fl2va weights, the H3 VAEs and the **fp8** Qwen3-VL text encoder.
   Run the `hyperflow_i2v_int8` template once by hand to confirm it works. If INT8 fails on the L4, use the GGUF Q8_0 model, then Q4_K_M.
3. **Wire it into our service.** Add a `FlashAnimator` next to `H3Animator` in `motion_service/`, choosing between them with `MOTION_MODEL=flash`.
   Build its graph from the installed `hyperflow_i2v*` template; open the template JSON to get the exact node names.
   Use the same `/i2v` contract and return `X-Render-Seconds`. Keep `snap_length` / `snap32` (17n+5 frames, multiples of 32).
4. **Render the test set** on the L4:
   `python tools/motion_bench.py render --url http://127.0.0.1:8700 --mode quality --tag flash_l4`
5. **Render the baseline** on the existing A100 (switch it on for about an hour):
   `python tools/motion_bench.py render --url http://<a100>:8700 --mode quality --tag h3_q20`
   Optionally also `--mode fast --tag h3_fast8`.
6. **Compare:** `python tools/motion_bench.py compare h3_q20 flash_l4`. This writes blind side-by-side pairs.
   **A human watches them** and fills in `votes.json`, then runs `python tools/motion_bench.py score h3_q20 flash_l4 votes.json`.
7. **Report:**
   - seconds per clip on the L4 against the A100
   - cost per clip: L4 hourly price × seconds, against ₹28 on the A100 today
   - the win/tie rate
   - any clip where Flash breaks (faces, hands, the duck's sign text, birds)

## Decision rule

**Adopt Flash on L4s** if it wins or ties ≥ 80% of the blind pairs **and** costs less per clip. Throughput is fixed by
running several L4s in parallel. Otherwise, keep H3 on the A100 and switch production from 20 steps to an 8-step
distilled LoRA instead: HyperFlow 8-step on the full H3, about 2× cheaper with leaderboard-tied quality.

## Rules that carry over (from the owner)

- **Report outcomes honestly.** If a test fails, say so with the numbers.
- **AI judges are unreliable** for quality calls on this project. Use the blind human A/B, plus measured facts.
- **Never commit `.env`, tokens or raw footage.**
- **No Claude/Anthropic attribution** in commits.
- **Push only when the owner says so.**
