# Dextora Creator — Cost Model & Avatar Comparison (₹ INR)

_Prepared 2026-07-04. Prices verified against current published rates (sources at bottom)._
_Figures are **raw platform cost** (what we pay providers), not customer price._
_**FX:** providers bill in **USD**; converted at **₹85 / $1**. USD shown in (parens) so you can re-convert if the rate moves._

---

## Status of the two deprecation issues
1. ✅ **Veo 3.0 (shut down 2026-06-30) — FIXED today.** The main reel path now uses **Veo 3.1 Fast**
   (`veo-3.1-fast-generate-preview`), in both `.env` and the code default. Reels work again.
2. 🟡 **Imagen 4 sunsets 2026-08-17 (~6 weeks).** Code is now **migration-ready** — every image call
   routes through one helper that also supports **Gemini 2.5 Flash Image ("Nano Banana")**. Flip
   `GEMINI_IMAGE_MODEL=gemini-2.5-flash-image` before Aug 17 (verify with one live render first).

---

## 1. Cost building blocks (per unit)

| Component | Model we use | Unit cost (₹) | (USD) |
|---|---|---|---|
| Script | Gemini 2.5 Flash | **~₹1.7** / video | ($0.02) |
| Narration (TTS) | Gemini 2.5 Flash TTS | **~₹1.5** / min of audio | ($0.015–0.02) |
| Keyframe image | Imagen 4 Ultra | **₹5.1** / image | ($0.06) — Fast ₹1.7 · Std ₹3.4 |
| Motion (video) | **Veo 3.1 Fast** | **₹12.75** / sec | ($0.15) — Std ₹34/s · Lite ₹4.25/s |

**Assumptions** (so the numbers are defensible/adjustable):
- A **60-second** reel ≈ **10 scenes** → ~10 keyframes.
- Veo makes fixed ~8 s clips trimmed to ~6 s → **~80 Veo-seconds generated per 60 finished seconds** (~1.3× overhead). This is the biggest cost lever.

---

## 2. Cost per video — by production MODE

The **style** (Ghibli / cinematic / neon / editorial…) changes only the *prompt*, not the compute —
so **every style costs the same for a given mode.** What moves cost is **Veo on/off + which tier.**

| Production mode | Motion (Veo) | Imagen | TTS+script | **Cost / 60s (₹)** | (USD) |
|---|---|---|---|---|---|
| **Fast** (Imagen stills + Ken Burns, no Veo) | — | ₹51 | ₹3 | **≈ ₹55** | (~$0.64) |
| **Veo Fast** (default) | ₹1,020 | ₹51 | ₹3 | **≈ ₹1,075** | (~$12.6) |
| **Veo Standard** (premium) | ₹2,720 | ₹51 | ₹3 | **≈ ₹2,775** | (~$32.6) |

> **Headline:** a full-motion reel is **~₹1,075 per finished minute** on Veo Fast. The same reel with
> **no Veo** (stills + Ken Burns) is **~₹55/min** — a **~20× swing.** This is our biggest pricing dial.

### Per-style menu
| Style (UI name) | Engine | Mode | Cost / 60s (₹) |
|---|---|---|---|
| Educational, Realistic, Documentary, Dark Cinematic, Thriller, Ghibli | Veo 3.1 Fast + Imagen | full motion | **~₹1,075** |
| Motion Graphics, Neon Cyber, Vintage Print, Bold Minimal | Veo 3.1 Fast + Imagen | full motion | **~₹1,075** |
| _Any style in Fast mode_ | Imagen only | stills + Ken Burns | **~₹55** |
| **Presenter** (face-reference) | Veo 3.1 Fast reference | full motion | **~₹1,075** |
| **Property Walkthrough** | Veo 3.1 Fast i2v | per-room motion | **~₹100 / room** (11 rooms ≈ ₹1,105) |
| **Bilingual (EN+HI)** add-on | +1 TTS track, shared visuals | — | **+₹1.7** (negligible) |

---

## 3. Avatar (talking head) — the three options compared

Per **minute** of avatar video. Avatar is a small corner bubble → we render 480p (cheapest good tier).

| Option | Cost / min (₹) | 100 min/mo | 1,000 min/mo | Trade-offs |
|---|---|---|---|---|
| **Self-host Wan/InfiniteTalk** (our GPU, on-demand) | **~₹9–17** (~$0.10–0.20) | **~₹1,300** | **~₹13,000** | 🥇 cheapest at volume · own the data · custom faces from any photo · **needs the GPU box + ops** |
| **HeyGen API — Avatar III** | **₹85** ($1.00) | ₹8,500 | ₹85,000 | zero infra, ship today, top quality · but per-min **forever** · their avatars only · data leaves our stack |
| **HeyGen API — Avatar IV** (max realism) | ₹340 ($4.00) | ₹34,000 | ₹3,40,000 | highest realism, priciest |
| **fal.ai — InfiniteTalk 480p** | **~₹1,020** ($0.20/s) | ₹1,02,000 | ₹10,20,000 | managed Wan, no ops · **~12× HeyGen's price** — not cost-competitive |

### The break-even that matters
- A **24/7 L4 box** = **~₹43,400/month** fixed (₹60/hr × 730 hr) — but we don't need 24/7.
- **On-demand** (spin the GPU up per batch, stop when idle) → pay **only render time**, ~₹9–17 per avatar-minute, at **any volume**.
- vs **HeyGen ₹85/min:** a *24/7* L4 breaks even at **~510 avatar-minutes/month**; an **on-demand** L4 wins immediately.
- **fal.ai loses on price** (₹1,020/min > HeyGen's ₹85/min). Keep it only as an emergency no-ops fallback.

### Recommendation
- **Launch / low volume:** HeyGen Avatar III API (**₹85/min**) — zero setup, validate demand.
- **At scale (the plan):** self-hosted **Wan/InfiniteTalk on an on-demand L4** — **~₹10–17/min**, own the data, custom avatars. This is why we spec'd the L4.
- **Skip fal.ai** for avatars on cost grounds.

---

## 4. Full "Avatar Reel" total (reel + avatar)

| Build | Reel (₹) | Avatar /min (₹) | **Total / 60s (₹)** |
|---|---|---|---|
| Fast reel + self-host avatar | 55 | ~13 | **≈ ₹68** |
| Veo Fast reel + self-host avatar | 1,075 | ~13 | **≈ ₹1,090** |
| Veo Fast reel + HeyGen Avatar III | 1,075 | 85 | **≈ ₹1,160** |

---

## 5. Suggested customer pricing (illustrative — for margin planning)

| Tier | Our cost / min (₹) | Suggested price / min (₹) | Gross margin |
|---|---|---|---|
| Fast (stills) reel | ~₹55 | ₹400–700 | ~90% |
| Full-motion (Veo) reel | ~₹1,075 | ₹2,500–3,400 | ~60–70% |
| Talking-avatar reel (self-host) | ~₹1,090 | ₹3,400–4,250 | ~70% |
| Property Walkthrough | ~₹1,105 flat | ₹4,000–6,700 | ~75–85% |

_Position **Fast mode** as the volume/entry tier and **Veo / avatar** as premium. Watch the ₹/$ rate — a weaker rupee raises our raw cost since providers bill in USD._

---

## Sources
- Veo 3.1 per-second pricing — [Google AI pricing](https://ai.google.dev/gemini-api/docs/pricing), [MindStudio Veo 3.1 breakdown](https://www.mindstudio.ai/blog/veo-3-1-vs-veo-3-1-fast-vs-veo-3-1-light-comparison)
- Imagen 4 Ultra $0.06/image + Aug 17 2026 sunset — [Google Developers Blog](https://developers.googleblog.com/imagen-4-now-available-in-the-gemini-api-and-google-ai-studio/)
- Gemini 2.5 Flash TTS ($10/1M output tokens ≈ 25 tok/s audio) — [Google AI pricing](https://ai.google.dev/gemini-api/docs/pricing)
- HeyGen API ($1/min Avatar III, $4/min Avatar IV) — [HeyGen API pricing](https://help.heygen.com/en/articles/10060327-heygen-api-pricing-explained)
- fal.ai InfiniteTalk ($0.20/s) — [fal.ai InfiniteTalk](https://fal.ai/models/fal-ai/infinitalk), [fal pricing](https://fal.ai/pricing)
- GCP L4 (~$0.70/GPU-hr), A100 40GB (~$3.67/hr) — [GCP accelerator pricing](https://cloud.google.com/products/compute/pricing/accelerator-optimized)
