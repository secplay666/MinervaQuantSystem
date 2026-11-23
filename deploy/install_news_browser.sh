#!/usr/bin/env bash
# One-off setup of the separate browser environment the Jin10 news source runs in (Playwright + Chromium headless
# shell), by default ~/L1/tools/pwenv as configs/news/sources.json expects.  User space only: nothing system-wide is
# touched.  Re-run to update.
#
# Playwright is pinned: 1.62 is the last release with Chromium builds for Ubuntu 20.04 (the server); 1.63 and later
# refuse to install there.  Mirrors default to ones fast from the server (Aliyun PyPI, npmmirror for the browser);
# override with UV_INDEX_URL and PLAYWRIGHT_DOWNLOAD_HOST.
set -euo pipefail

ENV_DIR="${1:-$HOME/L1/tools/pwenv}"
UV="${UV:-$HOME/.local/bin/uv}"
PLAYWRIGHT_VERSION="${PLAYWRIGHT_VERSION:-1.62.0}"
export UV_INDEX_URL="${UV_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple}"
export PLAYWRIGHT_DOWNLOAD_HOST="${PLAYWRIGHT_DOWNLOAD_HOST:-https://npmmirror.com/mirrors/playwright}"

mkdir -p "$(dirname "$ENV_DIR")"
[[ -x "$ENV_DIR/bin/python" ]] || "$UV" venv --python 3.12 "$ENV_DIR"
VIRTUAL_ENV="$ENV_DIR" "$UV" pip install -q "playwright==$PLAYWRIGHT_VERSION"
"$ENV_DIR/bin/python" -m playwright install --only-shell chromium
"$ENV_DIR/bin/python" - <<'EOF'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    browser = p.chromium.launch(args=["--disable-gpu", "--no-sandbox"])
    print("chromium", browser.version, "ok")
    browser.close()
EOF
