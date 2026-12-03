#!/usr/bin/env bash
# Log in by hand on the box, so cookies stay tied to this IP and browser fingerprint.
#   laptop$ make login          (copies this over, runs it, and tunnels port 6080)
#   laptop: open http://localhost:6080/vnc.html, log in, then press Enter in the terminal.
# The browser runs as the `podcast` user, with the same profile the daily run uses, from
# the code the runner last checked out.
set -euo pipefail
SITE=${1:-economist}
export DISPLAY=:99
x11vnc -display :99 -localhost -nopw -forever -shared -quiet -rfbport 5900 >/dev/null 2>&1 &
VNC=$!
websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5900 >/dev/null 2>&1 &
WS=$!
trap 'kill $VNC $WS 2>/dev/null || true' EXIT
sleep 1
echo "Open http://localhost:6080/vnc.html (through the SSH tunnel)."
sudo -u podcast -H env DISPLAY=:99 PODCAST_HOME=/home/podcast/podcast bash -c \
  "cd ~/actions-runner/_work/podcast/podcast && ~/.local/bin/uv run --no-sync podcast login --site $SITE"
