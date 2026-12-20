#!/usr/bin/env bash
# 实时首板提示 for today's session, started by the quant-firstboard systemd user
# timer (deploy/systemd/, Mon-Fri 09:24).  Polls the whole market every 30 s until
# just after the close and exits; a non-trading day exits at once.  Writes
# data/monitor/first_board/<date>/ and raises events in the notification centre.
# Takes no lock: it does not ingest.  Log: logs/monitor/<date>.log.
set -uo pipefail
export TZ=Asia/Shanghai
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$REPO/logs/monitor"
exec "$REPO/.venv/bin/quant-app" --root "$REPO" monitor first-board >> "$REPO/logs/monitor/$(date +%F).log" 2>&1
