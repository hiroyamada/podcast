#!/usr/bin/env bash
# Set up the box, or repair it: safe to re-run. Runs on the box as its login user (with sudo).
#   laptop$ make setup-box     (copies this script over and passes REPO, PODCAST_BUCKET and a
#                               runner registration token)
#
# Installs system packages, Xvfb on :99 (Chromium always runs headful), the `podcast` user
# (no sudo) with uv, the AppArmor profile that lets Playwright's Chromium use its sandbox,
# and the GitHub Actions runner that runs .github/workflows/daily.yml as `podcast`, under
# systemd hardening (read-only OS, writes only to /home/podcast), plus the timers that
# start that workflow, one per source: Economist 04:30, WSJ 08:00 (deploy/trigger.py).
set -euo pipefail
TOKEN=${1:-}                    # runner registration token, needed the first time only
REPO=${REPO:?set REPO=owner/name of the GitHub repo (make setup-box does)}
PODCAST_BUCKET=${PODCAST_BUCKET:?set PODCAST_BUCKET=<S3 bucket for the feed>}
RUNNER_VERSION=2.338.2
RUNNER_SHA256=baebf204307bac6193480852732f0aba2ae97b6c5597c244f4d5558390147c40
UV_VERSION=0.11.32
PLAYWRIGHT_VERSION=1.65.2       # keep equal to playwright in uv.lock
BOTO3_VERSION=1.44.14           # keep equal to boto3 in uv.lock
U=podcast
H=/home/$U
R=$H/actions-runner

sudo timedatectl set-timezone Asia/Tokyo
sudo apt-get update -q
sudo env DEBIAN_FRONTEND=noninteractive apt-get install -yq --no-install-recommends \
  ca-certificates git curl xvfb x11vnc novnc websockify \
  fonts-noto-cjk fonts-noto-color-emoji sqlite3 tzdata libatomic1

sudo tee /etc/systemd/system/xvfb.service >/dev/null <<UNIT
[Unit]
Description=Xvfb virtual display :99
[Service]
User=$USER
ExecStart=/usr/bin/Xvfb :99 -screen 0 1440x900x24 -nolisten tcp
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now xvfb

# The pipeline user. $H/podcast holds data/ and browser-profile/ (PODCAST_HOME).
id $U >/dev/null 2>&1 || sudo useradd --create-home --shell /bin/bash $U
sudo chmod 750 $H
sudo -u $U -H mkdir -p $H/podcast
sudo -u $U -H bash -c "[ -x ~/.local/bin/uv ] || curl -LsSf https://astral.sh/uv/$UV_VERSION/install.sh | sh"
# Chromium's system libraries (the browser itself is installed by the workflow).
sudo $H/.local/bin/uvx --from playwright==$PLAYWRIGHT_VERSION playwright install-deps chromium

# Allow only Playwright's Chromium binary (for this user) to create user namespaces, so it
# can use its own sandbox under Ubuntu 24.04's AppArmor restriction.
sudo tee /etc/apparmor.d/podcast-chromium >/dev/null <<PROFILE
abi <abi/4.0>,
include <tunables/global>

profile podcast-chromium $H/.cache/ms-playwright/chromium-*/chrome-linux*/chrome flags=(unconfined) {
  userns,
  include if exists <local/podcast-chromium>
}
PROFILE
sudo apparmor_parser -r /etc/apparmor.d/podcast-chromium

# GitHub Actions runner, as the podcast user.
if ! sudo test -f $R/.runner; then
  [ -n "$TOKEN" ] || { echo "first run needs a runner registration token: make setup-box"; exit 1; }
  sudo -u $U -H bash -ec "mkdir -p $R && cd $R
    curl -fsSLo runner.tgz https://github.com/actions/runner/releases/download/v$RUNNER_VERSION/actions-runner-linux-x64-$RUNNER_VERSION.tar.gz
    echo '$RUNNER_SHA256  runner.tgz' | sha256sum -c -
    tar xzf runner.tgz && rm runner.tgz
    ./config.sh --unattended --url https://github.com/$REPO --token $TOKEN --name podcast-box --labels podcast --work _work"
fi
sudo test -f $R/.service || sudo bash -c "cd $R && ./svc.sh install $U"
# What jobs see: the Xvfb display, the S3 bucket, and uv on PATH.
printf 'DISPLAY=:99\nLANG=C.UTF-8\nPODCAST_BUCKET=%s\n' "$PODCAST_BUCKET" | sudo -u $U tee $R/.env >/dev/null
echo "$H/.local/bin:/usr/local/bin:/usr/bin:/bin" | sudo -u $U tee $R/.path >/dev/null

SVC=$(sudo cat $R/.service)
sudo mkdir -p /etc/systemd/system/$SVC.d
sudo tee /etc/systemd/system/$SVC.d/hardening.conf >/dev/null <<UNIT
[Unit]
After=network-online.target xvfb.service
Wants=network-online.target
[Service]
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$H
PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
# No RestrictSUIDSGID: it breaks tar (ENOSYS) on Ubuntu 26.04; NoNewPrivileges covers it.
UNIT
sudo systemctl daemon-reload
sudo systemctl enable $SVC
sudo systemctl restart $SVC
# Start the workflow from here: GitHub's own schedule trigger is late or skips days. One timer
# per source: the Economist at 04:30, the WSJ (its What's News email arrives ~07:30-07:50
# Tokyo, Tue-Sat mornings) at 08:00.
sudo install -D -m 644 "$(dirname "$0")/trigger.py" /usr/local/lib/podcast/trigger.py
sudo rm -f /etc/systemd/system/podcast-trigger.service /etc/systemd/system/podcast-trigger.timer
sudo systemctl disable --now podcast-trigger.timer 2>/dev/null || true   # the old unnamed pair
for spec in "economist|*-*-* 04:30:00" "wsj|Tue..Sat *-*-* 08:00:00"; do
  SRC=${spec%%|*}
  WHEN=${spec#*|}
sudo tee /etc/systemd/system/podcast-trigger-$SRC.service >/dev/null <<UNIT
[Unit]
Description=Start the $SRC podcast workflow on GitHub Actions
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=2h
StartLimitBurst=4
[Service]
Type=oneshot
User=$U
Environment=GITHUB_REPO=$REPO
Environment=TRIGGER_SOURCE=$SRC
ExecStart=$H/.local/bin/uv run --no-project --with boto3==$BOTO3_VERSION python /usr/local/lib/podcast/trigger.py
Restart=on-failure
RestartSec=10min
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=$H
PrivateTmp=yes
UNIT
sudo tee /etc/systemd/system/podcast-trigger-$SRC.timer >/dev/null <<UNIT
[Unit]
Description=Daily $SRC podcast ($WHEN Tokyo time)
[Timer]
OnCalendar=$WHEN Asia/Tokyo
Persistent=true
[Install]
WantedBy=timers.target
UNIT
done
sudo systemctl daemon-reload
sudo systemctl enable --now podcast-trigger-economist.timer podcast-trigger-wsj.timer
echo "box ready; runner service: $SVC; next triggers: $(systemctl list-timers 'podcast-trigger-*' --no-legend | awk '{print $1, $2, $NF}')"
