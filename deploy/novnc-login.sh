#!/usr/bin/env bash
# Log in by hand on the box, so cookies stay tied to this IP and browser fingerprint.
#   laptop$ make tunnel                      (ssh -L 6080:localhost:6080 to the box)
#   box$    ~/podcast/deploy/novnc-login.sh economist
#   laptop: open http://localhost:6080/vnc.html, log in, then press Enter in this terminal.
# The browser runs as the `podcast` user, with the same profile the daily run uses.
set -euo pipefail
SITE=${1:?usage: novnc-login.sh economist}
export DISPLAY=:99
x11vnc -display :99 -localhost -nopw -forever -shared -quiet -rfbport 5900 >/dev/null 2>&1 &
VNC=$!
websockify --web /usr/share/novnc 127.0.0.1:6080 127.0.0.1:5900 >/dev/null 2>&1 &
WS=$!
trap 'kill $VNC $WS 2>/dev/null || true' EXIT
sleep 1
echo "Open http://localhost:6080/vnc.html (through the SSH tunnel)."
sudo -u podcast -H env DISPLAY=:99 bash -c "cd ~/podcast && ~/.local/bin/uv run podcast login --site $SITE"
