#!/usr/bin/env bash
# Run the whole pipeline for today, resuming where an earlier attempt stopped.
# Each finished step leaves a marker file, so a retry skips it instead of redoing it.
# The exit code of a failing step is passed on (3 = login expired; systemd does not retry it).
set -euo pipefail
cd "$(dirname "$0")/.."
export PODCAST_HOME=${PODCAST_HOME:-$PWD}
day=$(TZ=Asia/Tokyo date +%F)
done_dir="$PODCAST_HOME/data/$day"
mkdir -p "$done_dir"
for step in fetch script audio publish; do
  [ -e "$done_dir/.done-$step" ] && continue
  uv run podcast "$step" --day "$day"
  touch "$done_dir/.done-$step"
done
uv run podcast ping
