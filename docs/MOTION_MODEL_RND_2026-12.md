# Motion model R&D (Dec 2026): best open image-to-video that is cheaper than our MiniMax H3

**Question.** Is there an open image-to-video model that runs on our GPU (1× A100 80GB, spot, Singapore) at the same
or better quality than our current MiniMax H3 setup, and costs less per clip?

**Answer.** Yes. The best option is not a different model. It is **MiniMax H3 with a step-distilled adapter**. The
distilled H3 is statistically tied with full H3 on the public leaderboard. On the silent board, which is our use case
because we discard H3's audio, it is ranked **#1 of all open-weights models**. It needs 8 sampling steps instead of
our 20.

## 1. Where we are today

| Item | Today |
|---|---|
| Model | MiniMax H3 (open weights), pruned bf16, ComfyUI template graph (`motion_service/h3.py`) |
| Mode in production | `MOTION_MODE=quality` = **20 sampling steps** (the 8-step `fast` mode exists, but only `dextora_cut/persona.py` uses it) |
| GPU | 1× A100 80GB spot (`a2-ultragpu-1g`), text encoder (51.5 GB) swapped through RAM |
| Time | ~4.8 GPU-min per 8-s clip (274–292 s) |
| Cost | ~₹28 per clip, ~₹175–220 per finished minute of motion, ~₹410 per 2-min video (`docs/GPU_PROCUREMENT_REQUEST.md`) |

## 2. The landscape (Artificial Analysis image-to-video arena, open weights, read 6 Dec 2026)

| Model | Elo with audio (v2.1) | Elo silent (v2.1) | Released | Runs on 1× A100 80GB? |
|---|---|---|---|---|
| MiniMax H3 (768p), our model | **1135** ±13 | 1109 | Jul 2026 | Yes (today) |
| **HyperFlow H3** (8-step distilled H3, Video Rebirth) | 1121 ±13 | **1123** (#1) | Sep 2026 | Yes (same base, LoRA) |
| Pika H3 Flex (6-step LCM adapters on H3) | 1116 ±14 | 1097 | Oct 2026 | Yes (same base, adapter) |
| LTX-2.5 Fast / Pro | 916 / 912 | n/a | Aug 2026 | Yes, but ~200 Elo worse |
| LTX-2.3 Pro / Fast | 836 / 828 | n/a | Mar 2026 | Yes, but far worse |
| *Reference, closed:* Veo 3.1 Fast | 932 | n/a | Jan 2026 | API only |

**Ruled out:**
- **MAGI-2** is #1 overall (Elo 1163, Nov 2026), but it is a 114B MoE that needs 8 Hopper GPUs.
- **Wan 3.0** (Elo 1112) is not open weights.
- **Cosmos3-Super** (64B) needs 4–8 H100s or a B200 and is no longer on the current board.
- **HunyuanVideo / Wan 2.2 / Kandinsky** are not on the current open-weights board and sit below the H3 family.

**Conclusion:** the whole top of the open board is the H3 family, about 190 Elo above Veo 3.1 Fast. The way to get
cheaper is to run H3 with fewer steps.

## 3. Ways to make H3 cheaper on our A100

| Option | What it is | Steps | Quality evidence | Expected cost on our A100* | Risk |
|---|---|---|---|---|---|
| **A. HyperFlow 8-step LoRA** (recommended) | Video Rebirth LoRA on the full H3 (rank 256, 2.8 GB) | 8 (vs our 20) | Arena: silent #1 (1123 vs H3 1109), with audio tied (1121 vs 1135, CIs overlap). Vendor notes better camera control and consistency. | **~₹14/clip, ~₹90–110 per finished min (≈2× cheaper)** | Loads with their diffusers loader (`load_hyperflow_lora`); ComfyUI support is not confirmed. Peak ~80 GB; "80 GB card untested", and we already fit H3 by swapping the encoder. |
| B. LightX2V H3-Turbo 8-step v1.2 768p | ModelTC LoRA (we already run v1.0 as `fast`) | 8 | No arena data | ≈ same as A | Low: a ComfyUI file swap |
| C. 4-step LoRA (LightX2V Turbo 4-step v1.0 768p, or FastVideo FastH3 dense) | Distilled to 4 steps | 4 | FastH3 authors: "4-step targets minimum latency; 8 steps may be a better quality setting." No numbers. | **~₹9/clip, ~₹60–75 per min (≈3× cheaper)** | Quality drop likely. FastH3's sparse VSA kernel is built for Blackwell, so on the A100 only the dense variant applies. |
| D. Pika H3 Flex | Pika's 6-step LCM adapters | 6 | Arena 1116 audio / 1097 silent | between A and C | Medium |
| E. HyperFlow H3 Flash | Pruned 14B + INT8 H3, 6 steps, about 16 GB | 6 | No published quality numbers. Kijai measured "~10%" faster than full pruned H3 in ComfyUI. | On the A100 ≈ A. Its value is running on **24–48 GB GPUs** (RTX 4090: 152 s per 5.2-s clip). | Pruned and quantised. Needs ≥69 GB system RAM with an fp8 text encoder. Fp8 needs an Ada or Hopper GPU (L4, L40S, H100), not the A100. |

| **F. pi-H3 1.5** (added 6 Dec) | 2/4-step distilled H3 adapter (`Lakonik/pi-H3`); ComfyUI-piFlow, on the pruned INT8 FL2VA base | **2** | Our hosted-demo check: 2 bench keyframes clean at 2 steps (sign text, face, walk). No arena entry yet. | Likely the cheapest of all: RTX 3090 34.6 s per 5-s clip (INT8) | 2-step may lose detail on harder shots; a ghost head appeared in 1 of 3 text-to-video clips (Nov, v1.0) |

\*Estimates, to be confirmed by the benchmark. They assume about 0.8 of today's 4.8 GPU-min is fixed (text-encoder swap,
VAE decode) and the rest scales with the number of steps. Measured vendor speed-ups: HyperFlow LoRA 3.0× vs 49 steps on
1× H200. FastH3 4-step 8–14× on B200, 7.2–7.5× dense. Against our 20-step baseline, expect roughly 2× for 8 steps and
3× for 4 steps.

**With the H100 from the procurement request:** about 2–2.5× faster again. 8-step on H100 would turn a 2-min video
from ~80 min into about 15–20 min of GPU time.

## 4. Licence (unchanged, but note one obligation)

Everything in the H3 family is under the **MiniMax H3 Community License**:
- Self-hosting is not allowed in the US, EU, UK or South Korea without authorisation. Singapore is fine.
- Above US$20M revenue, MiniMax's written approval is needed.
- AI content must be disclosed.
- Products built on it **must display "MiniMax H3" in their user interface**. Check that the Dextora UI does this.
- Distilling another model from H3's outputs is not allowed. We don't do that.

## 5. Benchmark plan (one GPU-day on the existing A100)

1. **Clips:** 10 real keyframes and prompts from past renders, a fair mix (faces, hands, products, landscapes, text-free).
2. **Configurations, same seed, 1280×704, 8 s:**
   - baseline H3 20-step
   - A: HyperFlow 8-step
   - B: LightX2V 8-step v1.2
   - C: LightX2V 4-step 768p
   - D: Pika H3 Flex 6-step
3. **Speed:** GPU seconds per clip, read from the `X-Render-Seconds` the service already returns.
4. **Quality:**
   - our existing automatic gates (keyframe fidelity, no invented text, no morphing)
   - a **blind A/B** against the 20-step baseline, counting wins and ties.
5. **Adoption rule:** pick the cheapest configuration that wins or ties in at least 80% of the A/B pairs and passes the gates. Set it as the production `MOTION_MODE`.

## 6. What to build

- `motion_service/h3.py`: make the LoRA file and step count configurable per mode (`H3_TURBO_LORA`, steps 4/6/8).
  If HyperFlow has no ComfyUI loader, add a small diffusers runner behind the same `/animate` endpoint.
- `tools/motion_bench.py`: runs the configurations above on a keyframe set, records seconds, builds the A/B sheet.

## Sources

- Artificial Analysis open-weights image-to-video board (v2.1): https://artificialanalysis.ai/video/leaderboard/image-to-video/open-weights
- HyperFlow 8-step LoRA model card: https://huggingface.co/videorebirthai/hyperflow
- HyperFlow H3 Flash README: https://raw.githubusercontent.com/Video-Rebirth/hyperflow-h3-flash/main/README.md
- HyperFlow H3 Flash news (6 Nov 2026): https://comfyui-wiki.com/en/news/2026-11-06-hyperflow-h3-flash
- FastVideo FastH3 preview (27 Aug 2026): https://haoailab.com/blogs/fasth3-preview/
- LightX2V Minimax-H3-Turbo: https://github.com/ModelTC/Minimax-H3-Turbo/blob/main/DIFFUSERS_SETUP_AND_INFERENCE.md
- LightX2V H3 scripts: https://github.com/ModelTC/LightX2V/blob/main/scripts/minimax_h3/README.md
- Our numbers: `docs/GPU_PROCUREMENT_REQUEST.md`, `motion_service/h3.py`, `config/settings.py`
