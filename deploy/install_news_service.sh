#!/usr/bin/env bash
# Install or update the systemd user service of the 消息面 collector (quant-news) for this checkout, and (re)start it.
# Production checkout only: the dev env runs scripts/news_collect.sh by hand, so two checkouts never poll at once.
# Remove with: systemctl --user disable --now quant-news.service
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$UNIT_DIR"
sed "s|@REPO@|$REPO|g" "$REPO/deploy/systemd/quant-news.service" > "$UNIT_DIR/quant-news.service"
systemctl --user daemon-reload
systemctl --user enable quant-news.service
systemctl --user restart quant-news.service
systemctl --user --no-pager status quant-news.service | head -5
