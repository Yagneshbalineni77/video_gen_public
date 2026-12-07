# GPU test server request: HyperFlow H3 Flash (cheap-GPU video test)

**Purpose:** a 1–2 day test of **HyperFlow H3 Flash**, a compressed version of the MiniMax H3 video model that fits on
a 24 GB GPU. If its quality matches our current H3 on the A100 80GB, we move video rendering to these cheaper L4
machines. Background: `docs/MOTION_MODEL_RND_2026-12.md`.

## Machine

| Item | Requirement |
|---|---|
| **Cloud / machine type** | Google Cloud **`g2-standard-32`** |
| **GPU** | **1× NVIDIA L4 (24 GB)** |
| **vCPU** | 32 (comes with the machine type) |
| **System RAM** | **128 GB** (comes with the machine type). The text encoder waits in RAM and needs **at least 70 GB**, so the smaller g2 types (64 GB) are not enough. |
| **Disk** | **300 GB SSD** (pd-balanced or pd-ssd). About 90 GB of model files plus ComfyUI, caches and output videos. |
| **Region** | **asia-southeast1 (Singapore)**, the same as the current A100. The MiniMax H3 licence does **not** allow hosting in the US, EU, UK or South Korea. asia-south1 (Mumbai) is also fine. |
| **Pricing** | **Spot** is fine for this test, with **auto-shutdown when idle**. Needed for 1–2 days only. |

## Software

| Item | Version |
|---|---|
| OS | Ubuntu 22.04 or 24.04 LTS |
| NVIDIA driver | **580 or newer** (needed for CUDA 13) |
| CUDA | **13.0** |
| Python | 3.10–3.12 |
| System packages | git, git-lfs, ffmpeg, python3-venv, build-essential |

PyTorch, ComfyUI and the model are installed by the developer.

## Network and access

- **Outbound internet** to huggingface.co, github.com and pypi.org, for a one-time download of about 90 GB.
- **SSH (port 22)** for the developer, with **sudo** access.
- **Port 8700** open **only to the main app server's IP**, for the video service. No public exposure.

## Also needed

The **existing A100 80GB H3 server switched on for about 1 hour**, to make the comparison clips for the blind
side-by-side test.

## Why these numbers (for reference)

From the HyperFlow H3 Flash README:
- **GPU memory:** about 16 GB for the INT8 model, or 9.1 GB for GGUF Q4_K_M.
- **System RAM:** the INT8 path needs at least 69 GiB with an fp8 text encoder offloaded to RAM.
- **Tested cards:** RTX 3090, 4090 and 5090, RTX PRO 6000, H200 and B200. Ampere or newer is supported.
- **Speed:** a 5.2-s clip takes 152 s on an RTX 4090 and 36 s on an H200.
- **First download:** about 90 GB.

The L4 is the cheapest Google Cloud GPU the model fits on. If it proves too slow, plan B is an L40S, or a G4 machine with an RTX PRO 6000.
