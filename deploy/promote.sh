#!/usr/bin/env bash
# On the box as ubuntu, after `make sync`: copy new code to the podcast user's checkout.
# Leaves data/, browser-profile/ and .venv alone.
set -euo pipefail
U=podcast
sudo rsync -a --delete --exclude .venv --exclude data --exclude browser-profile \
  /home/ubuntu/podcast/ /home/$U/podcast/
sudo chown -R $U:$U /home/$U/podcast
sudo -u $U -H bash -c 'cd ~/podcast && ~/.local/bin/uv sync --locked --no-dev'
sudo cp /home/$U/podcast/deploy/podcast.service /home/$U/podcast/deploy/podcast.timer /etc/systemd/system/
sudo systemctl daemon-reload
