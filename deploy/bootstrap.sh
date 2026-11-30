#!/usr/bin/env bash
# Run once on a fresh Ubuntu 24.04 EC2 box, as ubuntu, after `make sync`.
set -euo pipefail
cd ~/podcast
sudo timedatectl set-timezone Asia/Tokyo
./deploy/install.sh

# Xvfb on :99 as a service, so Chromium is always headful
sudo tee /etc/systemd/system/xvfb.service >/dev/null <<'UNIT'
[Unit]
Description=Xvfb virtual display :99
[Service]
User=ubuntu
ExecStart=/usr/bin/Xvfb :99 -screen 0 1440x900x24 -nolisten tcp
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
sudo cp deploy/podcast.service deploy/podcast.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now xvfb
sudo systemctl enable --now podcast.timer
grep -q 'DISPLAY=:99' ~/.bashrc || echo 'export DISPLAY=:99' >> ~/.bashrc
echo "bootstrap done. Next: ./deploy/novnc-login.sh economist"
