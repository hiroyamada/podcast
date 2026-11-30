#!/usr/bin/env bash
# One-time, on the box as ubuntu: run the pipeline as a dedicated user without sudo, and let
# Playwright's Chromium use its sandbox under Ubuntu 24.04's AppArmor user-namespace restriction.
# Moves the code, the database and the logged-in browser profile from ~ubuntu/podcast.
set -euo pipefail
U=podcast
SRC=/home/ubuntu/podcast
DST=/home/$U/podcast

id $U >/dev/null 2>&1 || sudo useradd --create-home --shell /bin/bash $U
sudo chmod 750 /home/$U
sudo systemctl stop podcast.timer 2>/dev/null || true

# Code plus state (data/ and browser-profile/) on first run.
sudo mkdir -p $DST
sudo rsync -a --exclude .venv $SRC/ $DST/
sudo chown -R $U:$U $DST
sudo -u $U -H bash -c "cd $DST && SKIP_SYSTEM=1 ./deploy/install.sh"

# Allow only Playwright's Chromium binary (for this user) to create user namespaces.
sudo tee /etc/apparmor.d/podcast-chromium >/dev/null <<PROFILE
abi <abi/4.0>,
include <tunables/global>

profile podcast-chromium /home/$U/.cache/ms-playwright/chromium-*/chrome-linux*/chrome flags=(unconfined) {
  userns,
  include if exists <local/podcast-chromium>
}
PROFILE
sudo apparmor_parser -r /etc/apparmor.d/podcast-chromium

sudo cp $DST/deploy/podcast.service $DST/deploy/podcast.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now podcast.timer
echo "done. Once a test run works, remove the old copy: sudo rm -rf $SRC/data $SRC/browser-profile"
