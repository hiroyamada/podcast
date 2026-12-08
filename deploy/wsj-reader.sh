#!/usr/bin/env bash
# Read the WSJ homepage stories with a headless Claude Code run that drives the box's own
# logged-in Chrome (Claude in Chrome extension), and drop the result in the inbox as
# <inbox>/<day>.json for `podcast fetch --source wsj`. Runs as the desktop user from
# ~/podcast-reader/ (the prompt sits next to this script); see wsj-reader.service/.timer.
#
# READER_BROWSER_ID: the Claude in Chrome deviceId of this machine's own browser (required; the
# systemd unit reads it from ~/podcast-reader/env).
set -euo pipefail

READER_BROWSER_ID=${READER_BROWSER_ID:?set READER_BROWSER_ID to the Claude in Chrome deviceId of this machine}

DAY=$(TZ=Asia/Tokyo date +%F)
INBOX=${INBOX:-/srv/podcast-inbox/wsj}
PROMPT_FILE="$(dirname "$0")/wsj-reader.prompt.md"

# Claude's reply goes to a file: eight articles can be too long for an environment variable.
tmp=$(mktemp "$INBOX/.$DAY.XXXXXX")
raw=$(mktemp)
trap 'rm -f "$tmp" "$raw"' EXIT
code=0
timeout 40m ~/.local/bin/claude -p --chrome --model sonnet \
  --allowedTools "mcp__claude-in-chrome__*" -- "$(sed "s/{DEVICE_ID}/$READER_BROWSER_ID/g" "$PROMPT_FILE")" > "$raw" || code=$?
if [ "$code" -ne 0 ]; then
  echo "wsj-reader: claude exited with $code" >&2
  exit 1
fi

python3 - "$raw" > "$tmp" <<'PY'
import json, re, sys

raw = open(sys.argv[1], encoding="utf-8").read()
text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw.strip())


def fail(why):
    print(f"wsj-reader: {why}; output starts: {raw[:500]!r}", file=sys.stderr)
    sys.exit(1)


try:
    data = json.loads(text)
except ValueError as e:
    # The reply sometimes opens with a sentence of chat before the JSON: decode from the
    # first "[" or "{" that starts a valid JSON value.
    data = None
    for m in re.finditer(r"[\[{]", text):
        try:
            data, _ = json.JSONDecoder().raw_decode(text, m.start())
            break
        except ValueError:
            continue
    if data is None:
        fail(f"output is not JSON ({e})")
if isinstance(data, dict):
    fail(f"reader reported {data.get('error', data)!r}")
if not isinstance(data, list) or not data:
    fail("output is not a non-empty list")
for i, a in enumerate(data, 1):
    if not (isinstance(a, dict) and isinstance(a.get("url"), str)
            and a["url"].startswith("https://www.wsj.com/")
            and isinstance(a.get("title"), str) and a["title"].strip()
            and isinstance(a.get("text"), str) and a["text"].strip()):
        fail(f"item {i} lacks a wsj.com url, title or text")
print(f"wsj-reader: {len(data)} articles", file=sys.stderr)
for a in data:
    print(f"wsj-reader:   {a['title']}", file=sys.stderr)
json.dump(data, sys.stdout, ensure_ascii=False)
PY
chmod 640 "$tmp"
mv "$tmp" "$INBOX/$DAY.json"
trap - EXIT
echo "wsj-reader: wrote $INBOX/$DAY.json" >&2
