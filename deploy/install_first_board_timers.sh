#!/usr/bin/env bash
# Install or update the systemd user timers of the 09:25 auction snapshot
# (quant-auction) and the real-time first-board monitor (quant-firstboard) for
# this checkout.  Remove with:
#   systemctl --user disable --now quant-auction.timer quant-firstboard.timer
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"

mkdir -p "$UNIT_DIR"
for unit in quant-auction.service quant-auction.timer quant-firstboard.service quant-firstboard.timer; do
  sed "s|@REPO@|$REPO|g" "$REPO/deploy/systemd/$unit" > "$UNIT_DIR/$unit"
done
systemctl --user daemon-reload
systemctl --user enable --now quant-auction.timer quant-firstboard.timer
systemctl --user list-timers quant-auction.timer quant-firstboard.timer --no-pager
