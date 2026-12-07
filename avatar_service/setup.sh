#!/usr/bin/env bash
# One-time setup for the Dextora avatar GPU box (Ubuntu 22.04 + NVIDIA driver 535+ + CUDA 12.x).
# Run from the avatar_service/ directory:  bash setup.sh
# Provisions InfiniteTalk (Wan-based talking avatar) + this microservice.
set -euo pipefail

ROOT="${AVATAR_ROOT:-/opt/dextora-avatar}"
INFT_DIR="${INFINITETALK_DIR:-/opt/InfiniteTalk}"
WEIGHTS="${WEIGHTS_DIR:-$ROOT/weights}"
PY="${PYTHON:-python3}"

echo "==> sanity: GPU present?"
nvidia-smi || { echo "No GPU / driver. Install NVIDIA driver 535+ and CUDA 12.x first."; exit 1; }

echo "==> system deps"
sudo apt-get update -y
sudo apt-get install -y git git-lfs ffmpeg python3-venv python3-pip
git lfs install

echo "==> clone InfiniteTalk (Wan-based talking avatar) → $INFT_DIR"
[ -d "$INFT_DIR" ] || sudo git clone https://github.com/MeiGen-AI/InfiniteTalk "$INFT_DIR"
sudo chown -R "$USER" "$INFT_DIR"

echo "==> python venv + torch (cu121) + InfiniteTalk requirements"
$PY -m venv "$ROOT/venv"
# shellcheck disable=SC1091
source "$ROOT/venv/bin/activate"
pip install --upgrade pip
pip install torch==2.4.1 torchvision torchaudio --index-url https://download.pytorch.org/whl/cu121
pip install -r "$INFT_DIR/requirements.txt" || true       # model deps
pip install "huggingface_hub[cli]" fastapi "uvicorn[standard]" python-multipart

echo "==> download weights → $WEIGHTS  (~60 GB, one-time)"
mkdir -p "$WEIGHTS"
huggingface-cli download Wan-AI/Wan2.1-I2V-14B-480P      --local-dir "$WEIGHTS/Wan2.1-I2V-14B-480P"
huggingface-cli download TencentGameMate/chinese-wav2vec2-base --local-dir "$WEIGHTS/chinese-wav2vec2-base"
huggingface-cli download MeiGen-AI/InfiniteTalk          --local-dir "$WEIGHTS/InfiniteTalk"

cat <<EOF

==> DONE. Start the service with:

  source "$ROOT/venv/bin/activate"
  export INFINITETALK_DIR="$INFT_DIR"
  export WAN_CKPT_DIR="$WEIGHTS/Wan2.1-I2V-14B-480P"
  export WAV2VEC_DIR="$WEIGHTS/chinese-wav2vec2-base"
  export INFT_WEIGHTS_DIR="$WEIGHTS/InfiniteTalk/single/infinitetalk.safetensors"
  export INFT_PYTHON="$ROOT/venv/bin/python"
  cd "$(pwd)" && uvicorn server:app --host 0.0.0.0 --port 8600

Then on the MAIN app set:
  AVATAR_ENGINE=remote
  AVATAR_SERVICE_URL=http://<this-box-ip-or-tunnel>:8600
EOF
