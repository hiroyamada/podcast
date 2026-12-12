#!/usr/bin/env bash
# Run one pipeline step, retrying up to 3 times, RETRY_WAIT seconds apart (default 10 min).
# Exit code 3 means a login expired or no What's News issue arrived: retrying can't fix that.
set -u
wait=${RETRY_WAIT:-600}
for attempt in 1 2 3; do
  "$@"
  code=$?
  [ "$code" -eq 0 ] && exit 0
  if [ "$code" -eq 3 ]; then
    echo "::error::Not retried: the Economist login expired (make login) or no WSJ What's News issue arrived (none on Sun/Mon mornings)"
    exit 3
  fi
  if [ "$attempt" -lt 3 ]; then
    echo "::warning::attempt $attempt failed (exit $code); retrying in ${wait}s"
    sleep "$wait"
  fi
done
echo "::error::failed 3 times (last exit $code)"
exit "$code"
