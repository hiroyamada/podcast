#!/usr/bin/env bash
# Packages + Python env + Chromium for the box (called by bootstrap.sh).
# Run from the repo root as a user with sudo.
set -euo pipefail
SUDO=$([ "$(id -u)" = 0 ] && echo "" || echo sudo)

$SUDO apt-get update
$SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates git curl ffmpeg xvfb x11vnc novnc websockify \
  fonts-noto-cjk fonts-noto-color-emoji sqlite3 unzip tzdata libatomic1

if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

uv sync --no-dev ${UV_SYNC_EXTRA:-}
VENV=$(uv run --no-sync python -c 'import sys; print(sys.prefix)')
"$VENV/bin/playwright" install chromium
$SUDO "$VENV/bin/playwright" install-deps chromium
