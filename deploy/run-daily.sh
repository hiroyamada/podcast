#!/usr/bin/env bash
# Run the whole pipeline for today (started by podcast.service).
set -euo pipefail
cd "$(dirname "$0")/.."
export PODCAST_HOME=${PODCAST_HOME:-$PWD}
for step in fetch script audio publish; do
  uv run podcast "$step"
done
