#!/usr/bin/env bash
# One-time setup for the Dextora motion GPU box (Ubuntu 22.04 + NVIDIA driver 550+ + CUDA 12.4+).
# Run from the motion_service/ directory:   HF_TOKEN=hf_xxx bash setup.sh
# Installs LTX-2.5 (official Lightricks/LTX-2 pipelines) + this microservice.
# Accept the LTX-2.5 licence on huggingface.co/Lightricks/LTX-2.5 with the HF_TOKEN's account first.
set -euo pipefail

LTX_DIR="${LTX_DIR:-/opt/LTX-2}"
WEIGHTS="${LTX_WEIGHTS_DIR:-/opt/dextora-motion/weights/ltx-2.5}"
HERE="$(cd "$(dirname "$0")" && pwd)"

echo "==> sanity: GPU present?"
nvidia-smi || { echo "No GPU / driver. Install NVIDIA driver 550+ and CUDA 12.4+ first."; exit 1; }
df -h "$(dirname "$WEIGHTS")" 2>/dev/null || true
echo "   (needs ~150 GB free for weights)"

echo "==> system deps"
sudo apt-get update -y
sudo apt-get install -y git git-lfs ffmpeg build-essential curl
command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH="$HOME/.local/bin:$PATH"; }

echo "==> clone Lightricks/LTX-2 → $LTX_DIR"
[ -d "$LTX_DIR" ] || sudo git clone https://github.com/Lightricks/LTX-2 "$LTX_DIR"
sudo chown -R "$USER" "$LTX_DIR"

echo "==> uv sync (Python 3.12 + torch + ltx-core/ltx-pipelines) — official install path"
( cd "$LTX_DIR" && { [ -f uv.lock ] && uv sync --frozen || uv sync; } )
PY="$LTX_DIR/.venv/bin/python"

echo "==> service deps into the same venv"
uv pip install --python "$PY" -r "$HERE/requirements.txt" "huggingface_hub[cli]"

echo "==> download ONLY the weights our two modes use → $WEIGHTS (~130 GB, one-time)"
mkdir -p "$WEIGHTS"
"$LTX_DIR/.venv/bin/hf" download Lightricks/LTX-2.5 --local-dir "$WEIGHTS" \
  --include "*ltx-2.5-22b-dev-transformer-bf16.safetensors" \
  --include "*ltx-2.5-22b-distilled-transformer-bf16.safetensors" \
  --include "*ltx-2.5-22b-distilled-lora-450-bf16.safetensors" \
  --include "*gemma4-12b-with-proj-ltx-2.5-bf16.safetensors" \
  --include "*ltx-2.5-video-vae-bf16.safetensors" \
  --include "*ltx-2.5-audio-vae-bf16.safetensors" \
  --include "*ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors" \
  ${HF_TOKEN:+--token "$HF_TOKEN"}

cat <<EOF

==> DONE. Start the service with:
  export LTX_DIR="$LTX_DIR"
  export LTX_PYTHON="$PY"
  export LTX_WEIGHTS_DIR="$WEIGHTS"
  export LTX_QUANTIZATION=fp8-cast LTX_OFFLOAD=cpu      # 40GB A100 defaults
  cd "$HERE" && "$PY" -m uvicorn server:app --host 0.0.0.0 --port 8700

Then verify BEFORE benchmarking (checks every CLI flag + weight file):
  curl -s localhost:8700/selfcheck | python3 -m json.tool

And on the MAIN app (only when you want self-hosted motion — Veo stays default):
  MOTION_ENGINE=selfhost
  MOTION_SERVICE_URL=http://<this-box-ip>:8700
EOF
