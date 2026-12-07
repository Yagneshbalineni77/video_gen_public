# ReDiverse and MAVE: what they mean for Dextora (analysed 2026-11-26)

Sources: rediverse-distillation.github.io (code github.com/H-furkan/rediverse, arXiv 2611.18550) and
yfchang-cv.github.io/MAVE (code github.com/yfChang-cv/MAVE, arXiv 2611.22464). Pages and READMEs were read in full;
the papers were not.

## 1. ReDiverse: usable for us, on the GPU box only
**What it is.** Few-step distilled video/image generators give near-identical results for different seeds. The paper finds
the student keeps the teacher's activation variance but squeezes it into fewer directions at one block in step 1.
Fix = a small LoRA adapter (FT, ~600 MB) and/or steering along teacher directions (TF, no weights).
Reported DINO diversity on MiniMax-H3 Turbo: 36.5 (student) -> 44.1 (FT) -> 50.9 (FT+TF); teacher 52.5.

**Why it matters here.** CLAUDE.md says we self-host MiniMax H3. A ready ReDiverse-FT adapter for it exists
(`ReDiverse/ReDiverse`, `minimax-h3/rediverse_ft.safetensors`, 612 MB, plus a ComfyUI version by kabachuha).
Bulk videos that reuse one prompt would otherwise repeat the same shot.

**Not usable / watch out**
- It needs open weights. It does nothing for Gemini Omni, Imagen or Veo (API only).
- TF on H3 costs about 1 GPU-hour per prompt (their README). Treat TF as impractical; use FT only.
- Their experiments used 80 GB H100s; we have not tested it on the A100.
- **Licence:** the adapter falls under the MiniMax H3 Community License, whose territory excludes the EU, UK, Korea and USA,
  and the adapter is released "for research purposes". Check commercial use before putting it in client work.

**Next step (needs the GPU box):** download the adapter, run `python -m h3.generate --arm rediverse` and `--arm student`
on 3 of our prompts, then compare with `tools/seed_diversity.py`. About 1-2 hours including setup.

## 2. MAVE: not usable yet
Film shot -> editable Blender blockout (cameras, people, props) by an agent, then used to condition video generation
(new camera orbit, re-blocked actors). **The pipeline code is "coming soon".** Only the benchmark evaluator and
annotations are public; the film clips are gated and copyrighted.
Possible later use: previs for ad hooks and camera moves we cannot shoot. Revisit when the code lands. Nothing to run now.

## 3. Outputs
1. **This analysis** (above).
2. **`tools/seed_diversity.py`**: computes the paper's metric (mean pairwise DINOv2 distance x100 between the samples of
   one prompt) for any set of clips or images, on CPU (torch + transformers in `output/dadi_cpu/.venv_cb`).
   Use it to compare ReDiverse vs plain student output once the GPU box has produced both. It is a general tool and is not
   tied to any one project. Tested on CPU only; I have not yet compared it with the paper's numbers.
3. **Live generation attempt: failed.** I tried the public demo Space (`ozgurkara/ReDiverse-MiniMax-H3`, API `/generate`,
   seed-matched student vs ReDiverse, 3 seeds, a generic storybook prompt). All 6 calls were refused because the free
   anonymous ZeroGPU quota was used up. To get real clips: run it with a Hugging Face token (a free account has more quota),
   or run it on our GPU box. No ReDiverse or MAVE output has been generated yet.
