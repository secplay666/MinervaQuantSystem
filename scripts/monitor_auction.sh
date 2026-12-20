#!/usr/bin/env bash
# 09:25 全市场集合竞价快照, started by the quant-auction systemd user timer
# (deploy/systemd/, Mon-Fri 09:25).  Waits for the auction quotes, writes
# data/monitor/auction/<date>/ and exits; a non-trading day exits at once.
# Takes no lock: it does not ingest.  Log: logs/monitor/<date>.log.
set -uo pipefail
export TZ=Asia/Shanghai
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$REPO/logs/monitor"
exec "$REPO/.venv/bin/quant-app" --root "$REPO" monitor auction >> "$REPO/logs/monitor/$(date +%F).log" 2>&1
