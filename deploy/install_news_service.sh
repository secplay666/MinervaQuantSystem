#!/usr/bin/env bash
# Install or update the systemd user services of the 消息面 for this checkout, and (re)start them:
#   quant-news          the collector (scripts/news_collect.sh)
#   quant-news-analyze  the macro analysis (scripts/news_analyze.sh); needs the local model quant-llm
#                       (deploy/install_news_llm.sh), without it the events simply wait
# Production checkout only: the dev env runs the scripts by hand, so two checkouts never poll or judge at once.
# Remove with: systemctl --user disable --now quant-news.service quant-news-analyze.service
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNITS=(quant-news.service quant-news-analyze.service)

mkdir -p "$UNIT_DIR"
for unit in "${UNITS[@]}"; do
  sed "s|@REPO@|$REPO|g" "$REPO/deploy/systemd/$unit" > "$UNIT_DIR/$unit"
done
systemctl --user daemon-reload
systemctl --user enable "${UNITS[@]}"
systemctl --user restart "${UNITS[@]}"
for unit in "${UNITS[@]}"; do
  systemctl --user --no-pager status "$unit" | head -3
done
