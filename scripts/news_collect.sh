#!/usr/bin/env bash
# 消息面 collector (systemd user service quant-news): polls every source in configs/news/sources.json at its interval,
# stores the items in data/news/news.sqlite and logs to logs/news/collector.log.  Safe to run by hand (Ctrl+C stops it).
set -euo pipefail
export TZ=Asia/Shanghai
export TQDM_DISABLE=1   # AKShare's progress bars would fill the journal
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$REPO/.venv/bin/quant-app" --root "$REPO" news collect
