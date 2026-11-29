#!/usr/bin/env bash
# One-off setup of the local model the 消息面 analysis uses (docs/guides/news-feed.md), then the systemd user service
# quant-llm.  User space only: llama.cpp is built in ~/L1/tools, the model downloaded to ~/L1/models.
#
#   deploy/install_news_llm.sh            # GPUs 6,7 (default), port 18480
#   LLM_GPUS=4,5 deploy/install_news_llm.sh
#
# The V100s of this host are shared: the script refuses cards that already have processes on them.
# Remove with: systemctl --user disable --now quant-llm.service
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GPUS="${LLM_GPUS:-6,7}"
PORT="${LLM_PORT:-18480}"
LLAMA_VERSION="${LLAMA_VERSION:-1.1.0}"
TOOLS="$HOME/L1/tools"
SRC="$TOOLS/src/llama.cpp-$LLAMA_VERSION"
BIN="$SRC/build/bin"
MODEL_DIR="$HOME/L1/models/qwen3-32b"
MODEL="$MODEL_DIR/Qwen3-32B-Q4_K_M.gguf"
ALIAS="qwen3-32b-q4km"          # configs/news/analysis.json llm.model
MODEL_URL="https://www.modelscope.cn/models/Qwen/Qwen3-32B-GGUF/resolve/master/Qwen3-32B-Q4_K_M.gguf"
MODEL_SHA256="efd971561896866f0e910cce52761ca77b1b138090c7f15fe284676d57d1f689"   # from the ModelScope listing
UV="${UV:-$HOME/.local/bin/uv}"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

# 1. the cards must be idle unless this service already runs on them
if ! systemctl --user is-active --quiet quant-llm.service; then
  for gpu in ${GPUS//,/ }; do
    used=$(nvidia-smi --query-compute-apps=gpu_uuid --format=csv,noheader | grep -c "$(nvidia-smi --query-gpu=uuid --format=csv,noheader -i "$gpu")" || true)
    if [[ "$used" != "0" ]]; then echo "GPU $gpu is in use by another process; choose others with LLM_GPUS" >&2; exit 1; fi
  done
fi

# 2. llama.cpp with CUDA for the V100 (sm_70); cmake from a user venv (the system one is too old)
if [[ ! -x "$BIN/llama-server" ]]; then
  mkdir -p "$TOOLS/src"
  [[ -x "$TOOLS/llmenv/bin/cmake" ]] || { "$UV" venv -q --python 3.12 "$TOOLS/llmenv";
    VIRTUAL_ENV="$TOOLS/llmenv" UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple "$UV" pip install -q cmake ninja; }
  curl -sSL -o "$TOOLS/src/llama.cpp-$LLAMA_VERSION.tar.gz" \
    "https://codeload.github.com/ggml-org/llama.cpp/tar.gz/refs/tags/v$LLAMA_VERSION"
  tar -xzf "$TOOLS/src/llama.cpp-$LLAMA_VERSION.tar.gz" -C "$TOOLS/src"
  ( cd "$SRC" && export PATH="$TOOLS/llmenv/bin:/usr/local/cuda/bin:$PATH" &&
    nice -n 10 cmake -S . -B build -G Ninja -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=70 -DLLAMA_CURL=OFF \
      -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF &&
    nice -n 10 cmake --build build -j 16 --target llama-server )
fi

# 3. the model (about 20 GB from ModelScope)
mkdir -p "$MODEL_DIR"
if [[ ! -f "$MODEL.ok" ]]; then
  nice -n 10 wget -q -c -O "$MODEL" "$MODEL_URL"
  echo "$MODEL_SHA256  $MODEL" | sha256sum -c - || { echo "checksum mismatch for $MODEL" >&2; exit 1; }
  touch "$MODEL.ok"   # verified once; hashing 20 GB again on every run is not needed
fi

# 4. the service
mkdir -p "$UNIT_DIR"
sed -e "s|@REPO@|$REPO|g" -e "s|@GPUS@|$GPUS|g" -e "s|@PORT@|$PORT|g" -e "s|@BIN@|$BIN|g" \
    -e "s|@MODEL@|$MODEL|g" -e "s|@ALIAS@|$ALIAS|g" "$REPO/deploy/systemd/quant-llm.service" > "$UNIT_DIR/quant-llm.service"
systemctl --user daemon-reload
systemctl --user enable quant-llm.service
systemctl --user restart quant-llm.service
for _ in $(seq 1 90); do curl -s -m 2 "http://127.0.0.1:$PORT/health" | grep -q ok && break; sleep 2; done
curl -s "http://127.0.0.1:$PORT/health"; echo
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader -i "$GPUS"
