#!/usr/bin/env bash
# Packages + Python env + Chromium for the box (called by bootstrap.sh).
# Run from the repo root as a user with sudo.
set -euo pipefail
SUDO=$([ "$(id -u)" = 0 ] && echo "" || echo sudo)
# SKIP_SYSTEM=1: only the per-user parts (uv, Python env, Chromium) - for the no-sudo user.
if [ -z "${SKIP_SYSTEM:-}" ]; then
$SUDO apt-get update
$SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  ca-certificates git curl ffmpeg xvfb x11vnc novnc websockify \
  fonts-noto-cjk fonts-noto-color-emoji sqlite3 unzip tzdata libatomic1
fi

if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
  curl -LsSf https://astral.sh/uv/0.11.32/install.sh | sh   # pinned version
fi
export PATH="$HOME/.local/bin:$PATH"

uv sync --locked --no-dev
VENV=$(uv run --no-sync python -c 'import sys; print(sys.prefix)')
"$VENV/bin/playwright" install chromium
[ -n "${SKIP_SYSTEM:-}" ] || $SUDO "$VENV/bin/playwright" install-deps chromium
