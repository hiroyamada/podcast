# Daily News Podcast

A personal pipeline that turns a news site's front page into a short two-host Japanese podcast
episode, for use with your own subscription.

    fetch (homepage order, logged-in Chromium) -> script (one prompt)
      -> audio (one ElevenLabs dialogue request) -> publish (S3 + private RSS)

## Running it

The schedule, run buttons, retries and logs are GitHub Actions: **Actions -> Daily episode**.

- A systemd timer on the box starts the workflow at 04:30 Tokyo time (`deploy/trigger.py`);
  GitHub's own `schedule:` ran hours late or skipped days. Each step retries up to 3 times, 10
  minutes apart; an expired login (exit 3) fails at once.
- **Run workflow** runs every step or only one (`step`), for today or any `day`, and an extra
  episode with `episode` (e.g. `2026-12-01-2`).
- A failed run: fix the cause, then **Re-run failed jobs** to resume from the failed step.
- healthchecks.io is pinged after each published episode.

The jobs run on a self-hosted runner (label `podcast`) on the box, because fetching needs the
box's IP and its logged-in browser profile. Each run checks out the latest `main`, so pushing is
deploying. Data and the profile live in `/home/podcast/podcast` (`PODCAST_HOME`).
- Every attempt is kept: `data/<episode>/script.N.txt` and `episode.N.mp3`, each with a JSON
  sidecar of its source articles. Each step reads the latest good attempt.
- `episode`, `articles`, `minutes`, `model` and `articles_from` are run options: a longer or
  extra episode, another script model, or a remake of an earlier episode's articles.

Locally, each step is a command:

```bash
uv run podcast fetch                    # or script / audio / publish
uv run podcast script --day 2026-11-30
uv run podcast voices                   # list ElevenLabs voice ids for config.yaml
```

- The prompt is `podcast/prompt_ja.md`. Edit it to change the show.
- Secrets live in SSM (`/podcast/openrouter_key`, `/podcast/elevenlabs_key`,
  `/podcast/feed_token`, `/podcast/healthcheck_url`). Locally, env vars `OPENROUTER_API_KEY`
  and `ELEVENLABS_API_KEY` override.
- Set the S3 bucket with `PODCAST_BUCKET`.

## The box

- Renew the login: `make login`, open http://localhost:6080/vnc.html, log in, press Enter in
  the terminal.
- New box: `deploy/provision.sh`, `deploy/s3-setup.sh`, then
  `make setup-box PODCAST_HOST=<address> PODCAST_BUCKET=<bucket>` (packages, the no-sudo
  `podcast` user, Chromium's AppArmor profile, the Actions runner under systemd hardening, the
  04:30 timer). `make setup-box` is safe to re-run.
- Runner log: `make logs`. Shell: `make ssh`.

## The WSJ reader

WSJ blocks Playwright, so its stories are read by `deploy/wsj-reader.sh`: a headless
`claude -p --chrome` run (prompt: `deploy/wsj-reader.prompt.md`) that drives a logged-in Chrome
through the Claude in Chrome extension, opens the top 8 homepage stories one at a time, and
writes them to `/srv/podcast-inbox/wsj/<day>.json`. `podcast fetch --source wsj`
(`fetcher: inbox` in config.yaml) waits up to 20 minutes for that file and imports it; no
browser is started. Set `READER_BROWSER_ID` to the extension's device id (see
`wsj-reader.service`, which reads it from `~/podcast-reader/env`).

- If WSJ shows a verification check, or the login is gone, the reader stops without interacting
  and writes nothing: no WSJ episode that day (fetch exits 3, not retried). The Economist
  episode is unaffected.
- Each source runs its own chain (`episode.yml`, called once per source by `daily.yml`).
