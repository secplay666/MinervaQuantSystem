#!/usr/bin/env bash
# 消息面宏观多空 analyzer (systemd user service quant-news-analyze): merges new flashes into events and has the local
# model (quant-llm, configs/news/analysis.json) judge them; data/news/analysis.sqlite, log logs/news/analyzer.log.
# Safe to run by hand (Ctrl+C stops it).
set -euo pipefail
export TZ=Asia/Shanghai
export TQDM_DISABLE=1
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$REPO/.venv/bin/quant-app" --root "$REPO" news analyze
