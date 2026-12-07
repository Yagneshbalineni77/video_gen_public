# syntax=docker/dockerfile:1
# ──────────────────────────────────────────────────────────────────────────────
# Dextora Creator — self-contained image.
# Bundles every system dependency the pipeline needs so it "just runs":
#   ffmpeg (assembly+mastering), Chromium (code_animator), Noto Devanagari +
#   Liberation fonts (subtitles), and a pre-cached Whisper model.
#
# Build:  docker build -t faceless-studio .
# Run:    docker run -p 8000:8000 -e GEMINI_API_KEY=YOUR_KEY \
#                 -v "$(pwd)/output:/app/output" faceless-studio
# Open:   http://localhost:8000
# ──────────────────────────────────────────────────────────────────────────────
# FROM python:3.11-slim-bookworm

# ENV PYTHONUNBUFFERED=1 \
#     PYTHONUTF8=1 \
#     PIP_NO_CACHE_DIR=1 \
#     PIP_DISABLE_PIP_VERSION_CHECK=1 \
#     HF_HOME=/app/.cache/huggingface \
#     PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium \
#     MAX_CONCURRENT_JOBS=10

# # ── system dependencies ───────────────────────────────────────────────────────
# #   ffmpeg            → all video/audio assembly, mastering, subtitle burn
# #   chromium          → code_animator (renders GSAP HTML → frames)
# #   fonts-noto-core   → Noto Sans Devanagari (Hindi subtitles) + wide coverage
# #   fonts-liberation  → Arial-metric substitute for Latin subtitles
# RUN apt-get update && apt-get install -y --no-install-recommends \
#         ffmpeg \
#         chromium \
#         fonts-noto-core \
#         fonts-liberation \
#         fonts-noto-cjk \
#         default-jre-headless \
#         ca-certificates \
#     && fc-cache -f \
#     && rm -rf /var/lib/apt/lists/*
# # Install Bun
# RUN curl -fsSL https://bun.sh/install | bash

# ENV BUN_INSTALL="/root/.bun"
# ENV PATH="$BUN_INSTALL/bin:$PATH"

# RUN bun --version    

# WORKDIR /app

# # ── python dependencies (own layer so code edits don't reinstall) ─────────────
# COPY requirements.txt .
# RUN pip install -r requirements.txt

# # ── pre-cache the Whisper "base" model so the first render never stalls ───────
# # Best-effort: HuggingFace throttles unauthenticated downloads and can hang for HOURS. Cap it at
# # 5 min and, if it stalls/fails, continue the build — the model then downloads lazily on first use.
# # (Set a HF_TOKEN build-arg/env for reliable, rate-limit-free downloads.)
# RUN timeout 300 python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')" \
#     || echo "WARN: Whisper 'base' preload timed out/failed — it will download on first render instead."

# # ── application source ────────────────────────────────────────────────────────
# COPY . .

# # ── DEPLOY MARKER ─────────────────────────────────────────────────────────────
# # Prints the current VERSION into the `docker compose build` output, which Jenkins
# # captures. VERSION changes every deploy → this layer cache-misses and re-echoes, so
# # a rerun's build log shows EXACTLY which build is live (confirms the pull actually
# # landed). If VERSION is unchanged, this layer is CACHED and stays silent — which is
# # itself the signal that nothing new was deployed.
# RUN echo "================= DEXTORA DEPLOY MARKER =================" \
#  && cat /app/VERSION \
#  && echo "========================================================"

# # Generated videos + the job registry live here — mount a volume to persist them.
# VOLUME ["/app/output"]

# EXPOSE 8000

# # Host 0.0.0.0 is correct inside a container; only the published port is exposed.
# # GEMINI_API_KEY must be supplied at runtime (never baked into the image).
# CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/.cache/huggingface \
    PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium \
    MAX_CONCURRENT_JOBS=10

# ── System dependencies ──────────────────────────────────────────────────────
# ffmpeg            → video/audio assembly
# chromium          → HTML/GSAP rendering
# fonts             → subtitles / multilingual text
# curl + unzip      → Bun installation
# ca-certificates   → HTTPS downloads
# default-jre       → Java-dependent tooling
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        chromium \
        fonts-noto-core \
        fonts-liberation \
        fonts-noto-cjk \
        default-jre-headless \
        ca-certificates \
        curl \
        unzip \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

# ── Bun ──────────────────────────────────────────────────────────────────────
# HyperFrame rendering is executed by:
#     bun run render
RUN curl -fsSL https://bun.sh/install | bash

ENV BUN_INSTALL=/root/.bun
ENV PATH="${BUN_INSTALL}/bin:${PATH}"

# Fail the Docker build if Bun was not installed correctly.
RUN bun --version

WORKDIR /app

# ── Python dependencies ──────────────────────────────────────────────────────
# Kept in a separate layer so normal source-code changes don't reinstall them.
COPY requirements.txt .

RUN pip install -r requirements.txt

# ── Pre-cache Whisper base model ─────────────────────────────────────────────
# Best effort only. If HuggingFace is slow/rate-limited, the build continues
# and the model will download when first required.
RUN timeout 300 python -c \
    "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')" \
    || echo "WARN: Whisper 'base' preload timed out/failed — it will download on first render instead."

# ── Application source ───────────────────────────────────────────────────────
COPY . .

# ── Deploy marker ────────────────────────────────────────────────────────────
RUN echo "================= DEXTORA DEPLOY MARKER =================" \
 && cat /app/VERSION \
 && echo "========================================================"

# Generated videos + job registry
VOLUME ["/app/output"]

EXPOSE 8000

# API container default
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000"]
