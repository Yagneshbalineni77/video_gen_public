# GPU Procurement Request

**Dextora AI Video Platform: Self-Hosted Video Generation (MiniMax H3)**

| | |
|---|---|
| **Document** | GPU Procurement Request and Options Analysis |
| **Requested by** | Dextora AI Video Engineering |
| **Date** | 14 October 2026 |
| **Request** | 1 × NVIDIA H100 80GB (`a3-highgpu-1g`), Google Cloud, region `asia-south1` (Mumbai), Spot, with automatic shutdown when idle |
| **Purpose** | Halve production time for UPSC and education video batches, at equal or lower cost per video |

---

## 1. Executive Summary

Dextora's video platform renders all video motion on its own GPU using the open-weights **MiniMax H3** model. This replaces Google Veo at a fraction of the cost. The motion step accounts for about 85% of the time needed to make each video.

The current server, **1 × A100 80GB**, produces one finished bilingual UPSC video (English and Hinglish, about 2 minutes) every **~80 minutes**. A batch of 20 videos therefore takes **~27 hours**, which is more than a full day.

We request **one NVIDIA H100 80GB GPU**. This is the fastest single GPU that runs our model without any change in quality.

| | Current: A100 80GB | **Proposed: H100 80GB (Mumbai)** |
|---|---|---|
| Time per video (batch pace) | ~80 min | **~38 min** |
| 20-video batch | ~27 hours | **~13 hours** |
| GPU cost per video (Spot) | ~₹410 | **~₹350** |
| Videos per day (24 h capacity) | ~18 | **~38** |
| Output quality | Reference | **Identical** (same model, same settings) |

**Recommendation:** approve 1 × H100 80GB, Spot, in Mumbai (`asia-south1`), with automatic shutdown when the job queue is empty. Production time halves, and the GPU cost per video falls by about 15%. Approval is subject to a one-day benchmark (Section 9) before the current server is retired.

---

## 2. Background

### 2.1 What the GPU does

Every video goes through these stages:

1. Script
2. Narration (English and Hinglish)
3. Illustrated keyframes and labelled diagrams
4. **Motion: each keyframe animated into a 5–8 second clip**
5. Automated quality review and repair
6. Editing, captions and branding

Stage 4 runs on our GPU using **MiniMax H3**, the open-weights image-to-video model. Everything else uses cloud APIs or the CPU.

### 2.2 Why we self-host instead of using Google Veo

| | Google Veo 3.1 Fast (API) | MiniMax H3 (self-hosted) |
|---|---|---|
| Motion cost per finished minute | ~₹1,075 | ~₹175–220 (GPU time) |
| Motion cost per 2-minute video | ~₹2,150 | ~₹350–440 |
| Data and model control | External | In-house |

Self-hosting already saves **~80% of motion cost**. This request is about **throughput**, not a change of model.

### 2.3 Hard technical requirements

| Requirement | Reason |
|---|---|
| **≥ 80 GB GPU memory (VRAM)** | The H3 video model needs ~40 GB to load, plus working memory while rendering. Its text encoder (~51.5 GB) is swapped in from system RAM. 40 GB cards cannot run it at full quality. |
| **≥ 160 GB system RAM** | Holds the model components that are swapped to and from the GPU. |
| **Region outside US / EU / UK / South Korea** | The MiniMax Community Licence excludes self-hosting in those regions without authorisation. Our current server is in Singapore. |
| **Single GPU** | A multi-GPU cluster is not available to us. |

---

## 3. Current Setup (verified on the server, 14 Oct 2026)

| Item | Value |
|---|---|
| Machine type | `a2-ultragpu-1g` (Google Cloud) |
| GPU | 1 × NVIDIA A100-SXM4-80GB (81,920 MiB VRAM) |
| CPU / RAM | 12 vCPU / 167 GB |
| Region / zone | `asia-southeast1-c` (Singapore) |
| Pricing model | Spot (preemptible) |
| Disk | 484 GB (335 GB free) |

### 3.1 Measured production figures

These figures come from three UPSC videos produced on 13–14 October 2026: El Niño & the Monsoon, the Revolt of 1857, and the Basic Structure Doctrine. Each is bilingual and about 2 minutes long.

| Measure | Measured value |
|---|---|
| Motion clips per video | 12–15 |
| GPU time per clip | ~4.8 min (average 274–292 s) |
| GPU time per video, first render | 58–70 min |
| GPU time for automatic repairs | 8–37 min per video |
| Non-GPU stages (script, voice, images, editing) | ~15 min, overlapped with the GPU work of the next video |
| **Effective pace in a batch** | **one video every ~80 min** |

---

## 4. Options Evaluated

All options are single-GPU Google Cloud machines in licence-permitted regions.

| Option | Machine | GPU (VRAM) | vCPU / RAM | Runs H3 at full quality | Speed vs current |
|---|---|---|---|---|---|
| A | `a2-highgpu-1g` | A100 40GB | 12 / 85 GB | **No:** the model does not fit | — |
| B (current) | `a2-ultragpu-1g` | A100 80GB | 12 / 170 GB | Yes | 1.0× |
| **C** | `a3-highgpu-1g` | **H100 80GB HBM3** | 26 / 234 GB | **Yes** | **~2.0–2.5×** (estimate; see Section 9) |

**Option A is not viable.** To fit the model into 40 GB it would have to be compressed to 8-bit, which reduces visual quality, or partly run from system RAM, which makes it several times slower than today.

**Option C** uses the same model, settings and output. The H100 completes the dense matrix computation that dominates video generation roughly twice as fast. Its larger RAM (234 GB) also speeds up the model swaps.

**Provisioning note:** Google Cloud offers the single-GPU H100 machine (`a3-highgpu-1g`) only as **Spot** or **Flex-start** (Dynamic Workload Scheduler), not as a standard on-demand machine.

---

## 5. Pricing

Public Google Cloud list prices, per hour. FX rate: ₹85 / US$.

| Option | Region | Spot (US$/h) | Spot (₹/h) | On-demand (US$/h) |
|---|---|---|---|---|
| B: A100 80GB (current) | Singapore | $3.62 | ₹308 | $6.25 |
| C: H100 80GB | Singapore | $8.14 | ₹692 | $14.28 (Spot/Flex-start only for 1 GPU) |
| **C: H100 80GB** | **Mumbai** | **$6.52** | **₹554** | $11.52 (Spot/Flex-start only for 1 GPU) |

**Spot prices are not fixed.** Google can change a Spot price up to **once per day**, and the bill uses the
price in effect while the machine runs. The figures in this document are a snapshot taken on 14 October 2026. We
recommend that Finance:

- confirm the current rates in the Google Cloud Billing SKU list before approval;
- budget with a **+20% buffer** on all GPU figures;
- set a monthly **budget alert** in Cloud Billing.

The cost actually spent on each video is also recorded automatically by the platform (`cost.json` per video),
so real spend can be tracked against this estimate.

---

## 6. Time and Cost per Video

"Standard" is the current video format. "Diagram-rich" is the planned UPSC format, in which about half the scenes are exact maps, timelines and flowcharts drawn on the CPU (no GPU). It halves GPU time and improves factual precision.

### 6.1 Per video (GPU only, Spot)

| Option | Format | GPU time / video | Batch pace | GPU cost / video |
|---|---|---|---|---|
| B: A100 80GB, Singapore | Standard | 80 min | 1 per 80 min | **₹410** |
| B: A100 80GB, Singapore | Diagram-rich | 40 min | 1 per 40 min | ₹205 |
| C: H100 80GB, Singapore | Standard | ~38 min | 1 per ~38 min | ₹438 |
| C: H100 80GB, Singapore | Diagram-rich | ~19 min | 1 per ~19 min | ₹219 |
| **C: H100 80GB, Mumbai** | **Standard** | **~38 min** | **1 per ~38 min** | **₹351** |
| **C: H100 80GB, Mumbai** | **Diagram-rich** | **~19 min** | **1 per ~19 min** | **₹175** |

### 6.2 Other costs per video (the same for every option)

| Item | Estimated cost / video |
|---|---|
| Gemini image generation (keyframes, diagrams, redraws: ~18–22 images) | ₹200–240 |
| Gemini text-to-speech (English + Hinglish, ~4 min of audio) | ~₹10 |
| Gemini script, prompts and automated quality checks | ₹20–30 |
| **Subtotal** | **~₹230–280** |

### 6.3 Total cost per finished video (standard format, Spot)

| Option | GPU | APIs | **Total** |
|---|---|---|---|
| B: A100 80GB, Singapore (current) | ₹410 | ~₹255 | **~₹665** |
| C: H100 80GB, Singapore | ₹438 | ~₹255 | ~₹693 |
| **C: H100 80GB, Mumbai** | **₹351** | **~₹255** | **~₹606** |
| *Reference: Google Veo 3.1 Fast* | *~₹2,150 (API)* | *~₹255* | *~₹2,405* |

### 6.4 Cost formula (recalculate when the Spot rate changes)

Spot rates can change daily, but the work needed for each video does not. Cost per video therefore splits into fixed
quantities and one variable rate:

> **Cost per video (₹) = GPU hours per video × hourly GPU rate (₹/h) + API cost per video (₹)**

| GPU | Format | GPU hours per video (fixed) | API cost per video (fixed) |
|---|---|---|---|
| A100 80GB | Standard | **1.33 h** | **₹255** |
| A100 80GB | Diagram-rich | **0.67 h** | **₹255** |
| H100 80GB | Standard | **0.63 h** (estimate; confirmed by the Section 9 test) | **₹255** |
| H100 80GB | Diagram-rich | **0.32 h** (estimate) | **₹255** |

**Worked examples at the 14 October 2026 rates:**

| GPU | Rate | Calculation | Cost per video |
|---|---|---|---|
| A100 80GB, Singapore | ₹308/h | 1.33 × 308 + 255 | **₹665** |
| H100 80GB, Singapore | ₹692/h | 0.63 × 692 + 255 | **₹691** |
| H100 80GB, Mumbai | ₹554/h | 0.63 × 554 + 255 | **₹604** |

**Single cost constants (multiply and done).** Each constant folds the Gemini API cost into the hourly rate, so
total cost is one multiplication:

> **Cost constant (₹ per run-hour) = GPU price (₹/h) + API cost per video ÷ GPU hours per video**

| GPU (standard format) | Constant per run-hour | Constant per finished minute of video (UPSC average ≈ 1.8 min per video) |
|---|---|---|
| **A100 80GB, Singapore (current)** | **≈ ₹500 / hour** (308 + 255 ÷ 1.33) | **≈ ₹370 / min** |
| H100 80GB, Mumbai | ≈ ₹960 / hour (554 + 255 ÷ 0.63) | ≈ ₹336 / min |
| H100 80GB, Singapore | ≈ ₹1,100 / hour (692 + 255 ÷ 0.63) | ≈ ₹384 / min |

Examples:

- **20 videos on the A100:** 27 run-hours × ₹500 ≈ **₹13,500**.
- **20 videos on the H100 (Mumbai):** 13 run-hours × ₹960 ≈ **₹12,500**.
- **One hour of finished UPSC content on the A100:** 60 min × ₹370 ≈ **₹22,200**.

When the Spot rate changes, only the GPU term changes. For example, an A100 at ₹340/h gives 340 + 192 = ₹532 per run-hour.

**Batch cost = number of videos × cost per video.** For example, 20 standard videos on the A100 at ₹308/h cost
20 × ₹665 = ₹13,300.

The GPU hours per video are an average. Automatic repairs add 0.1–0.6 h to some videos. Each video's actual GPU
hours and API spend are recorded in its `cost.json`, so these figures can be refined from production data.

---

## 7. Batch and Monthly Scenarios

### 7.1 A 20-video batch

| Option | Format | Wall-clock time | GPU cost (Spot) |
|---|---|---|---|
| B: A100 80GB (current) | Standard | **~27 h** | ₹8,200 |
| B: A100 80GB (current) | Diagram-rich | ~13 h | ₹4,100 |
| C: H100 80GB, Singapore | Standard | ~13 h | ₹8,760 |
| **C: H100 80GB, Mumbai** | **Standard** | **~13 h** | **₹7,020** |
| **C: H100 80GB, Mumbai** | **Diagram-rich** | **~6.5 h** | **₹3,510** |

### 7.2 Daily capacity (one GPU running 24 hours)

| Option | Standard | Diagram-rich |
|---|---|---|
| B: A100 80GB | ~18 videos / day | ~36 videos / day |
| **C: H100 80GB** | **~38 videos / day** | **~75 videos / day** |

At the planned volume of **20 videos per day**:

- **The current A100 cannot keep up in the standard format:** it needs ~27 hours per day.
- **The H100 completes the day's batch in ~13 hours,** or ~6.5 hours in the diagram-rich format.

### 7.3 Monthly GPU cost (Spot, billed only while working)

| Monthly volume | B: A100, Singapore | C: H100, Singapore | **C: H100, Mumbai** |
|---|---|---|---|
| 100 videos (standard) | ₹41,000 | ₹43,800 | **₹35,100** |
| 600 videos, 20/day (standard) | not feasible (time) | ₹2,62,800 | **₹2,10,600** |
| 600 videos, 20/day (diagram-rich) | ₹1,23,000 | ₹1,31,400 | **₹1,05,300** |

### 7.4 Always-on alternative (for comparison only, not recommended)

If the server runs 24 × 7 regardless of workload:

| Option | Per day | Per month (720 h) |
|---|---|---|
| B: A100 80GB, Singapore | ₹7,385 | ₹2,21,400 |
| C: H100 80GB, Singapore | ₹16,600 | ₹4,98,300 |
| C: H100 80GB, Mumbai | ₹13,300 | ₹3,98,800 |

The H100 costs more per hour. It is cost-effective only if billed for working hours. We will therefore add **automatic shutdown when the job queue has been empty for 15 minutes**, and a start-up script that brings the server online when a batch is submitted.

---

## 8. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Spot VM is preempted (stopped by Google) | A batch pauses | Already handled. The persistent job queue resumes every job after a restart. Every cached asset is bound to its exact content, so a resumed job never mixes old and new material. The model is pre-loaded on boot. |
| H100 Spot capacity is unavailable in Mumbai | Cannot start | Fall back to Singapore (same licence status), or to **Flex-start** (runs up to 7 days without preemption). Keep the A100 image as a fallback. |
| Real speed-up is below the 2× estimate | Smaller time saving | One-day benchmark acceptance gate (Section 9) before the A100 is released. |
| Licence region | Compliance | Mumbai and Singapore are both outside the excluded regions (US, EU, UK, South Korea). |
| Gemini API quota at higher throughput | Slower image and voice steps | Add a second Gemini API key from a separate Google Cloud project. |

---

## 9. Acceptance Test (one day)

Before the queue is moved to the H100:

1. Render the same 3 reference clips used in production (same prompts, images and seeds) on both GPUs.
2. **Speed:** the H100 must render ≥ 1.8× as many clips per hour as the A100.
3. **Quality:** H100 clips must pass the same automated review, and a side-by-side visual check, with no visible difference in quality.
4. **Stability:** one full bilingual UPSC video must complete end-to-end through the production queue.

If the test fails, we keep the A100 and release the H100. The cost of the test is about 2–3 GPU-hours (~₹1,500).

---

## 10. Implementation Plan

| Day | Activity |
|---|---|
| 0 | Request quota: **1 × NVIDIA H100 (preemptible) in `asia-south1`** |
| 1 | Create `a3-highgpu-1g` (Spot) from a snapshot of the current server. Copy model weights (~95 GB). Start the motion service. Run the acceptance test. |
| 2 | Move the production queue to the H100. Enable automatic shutdown when idle. Keep the A100 stopped as a fallback. |
| 9 | If stable for one week, release the A100. |

No application changes are required. The platform already routes motion clips to whichever GPU server is configured, and can use more than one.

---

## 11. Request for Approval

| Item | Specification |
|---|---|
| Cloud provider | Google Cloud Platform (existing project) |
| Machine type | `a3-highgpu-1g`: 1 × NVIDIA H100 80GB HBM3, 26 vCPU, 234 GB RAM, 750 GiB local SSD |
| Region | `asia-south1` (Mumbai). Alternative: `asia-southeast1` (Singapore) |
| Provisioning | Spot. Alternative: Flex-start |
| Boot disk | 500 GB balanced persistent disk |
| Quota | 1 × preemptible H100 GPU in the chosen region |
| Expected GPU spend | ~₹350 per standard video; ~₹1.05–2.1 lakh per month at 20 videos/day, depending on format |
| Benefit | 2× production throughput (20 videos in ~13 h instead of ~27 h), equal or lower cost per video, no change in output quality |

**Approved by:** ______________________ **Date:** ____________

---

## Appendix A: Assumptions

- **Exchange rate:** ₹85 per US$.
- **Prices:** public Google Cloud list prices for Spot and on-demand, as tracked on 14 October 2026. Spot prices are variable: Google can change them up to once per day, and the price in effect while the machine runs is billed. Confirm them in Cloud Billing before approval, and budget with a +20% buffer.
- **A100 figures:** measured on the production server, from 3 bilingual UPSC videos with 12–15 motion clips each.
- **H100 speed-up:** an estimate of ~2.0–2.5×, based on the H100's dense BF16 compute relative to the A100, for a workload dominated by transformer matrix and attention operations. It is confirmed by the acceptance test in Section 9 before any switch.
- **API costs:** estimated from per-video call and image counts at current Gemini pricing. They are the same for every GPU option.
- **Veo reference:** Veo 3.1 Fast at ~US$0.15 per generated second, from the internal cost model (`docs/COSTING.md`).

## Appendix B: Sources

- Google Cloud documentation, *Accelerator-optimized machine family* (A3 High and A2 Ultra specifications; `a3-highgpu-1g` limited to Spot or Flex-start): https://docs.cloud.google.com/compute/docs/accelerator-optimized-machines
- `a2-ultragpu-1g` regional pricing: https://gcloud-compute.com/a2-ultragpu-1g.html
- `a3-highgpu-1g` regional pricing: https://gcloud-compute.com/a3-highgpu-1g.html
- `a3-highgpu-1g` pricing cross-check: https://www.devzero.io/instances/gcp/a3-highgpu-1g
- Google Cloud, *Spot VMs pricing* (Spot prices can change up to once per day): https://cloud.google.com/spot-vms/pricing
- Google Cloud documentation, *Spot VMs*: https://docs.cloud.google.com/compute/docs/instances/spot
- Production measurements: Dextora motion-service and job-queue logs, 13–14 October 2026.
