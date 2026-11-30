# Daily News Podcast

A personal pipeline that turns a news site's front page into a short two-host Japanese podcast
episode, for use with your own subscription.

    fetch (homepage order, logged-in Chromium) -> script (one prompt)
      -> audio (one ElevenLabs dialogue request) -> publish (S3 + private RSS)

```bash
uv run playwright install chromium
uv run podcast login --site economist   # log in once by hand; the profile keeps the cookies
uv run podcast fetch                    # --day YYYY-MM-DD, --source economist
uv run podcast script
uv run podcast audio
uv run podcast publish
uv run podcast voices                   # list ElevenLabs voice ids for config.yaml
```

- The prompt is `podcast/prompt_ja.md`. Edit it to change the show.
- Secrets live in AWS SSM (`/podcast/openrouter_key`, `/podcast/elevenlabs_key`,
  `/podcast/feed_token`). Locally, env vars `OPENROUTER_API_KEY`, `ELEVENLABS_API_KEY` and
  `FEED_TOKEN` override them.
- Set the S3 bucket with `PODCAST_BUCKET` (or `publish.bucket` in `config.local.yaml`).

## Deployment

- Box setup: `deploy/provision.sh` (EC2), `deploy/s3-setup.sh` (bucket), `make sync`, then
  `deploy/bootstrap.sh` on the box. Set `PODCAST_HOST` and `PODCAST_BUCKET`.
- `podcast.timer` runs `deploy/run-daily.sh` at 04:30 Asia/Tokyo.
- Re-login on the box: `make tunnel`, then `~/podcast/deploy/novnc-login.sh economist`, open
  http://localhost:6080/vnc.html, log in, press Enter.
- `deploy/harden.sh` (once) moves the pipeline to a dedicated `podcast` user without sudo, with
  Chromium's sandbox on (AppArmor profile) and systemd hardening. `make deploy` updates its code.
- `podcast cleanup` deletes article bodies, saved pages and old episode folders after 14 days.
- A failed run is retried up to 3 times, 15 minutes apart, and resumes at the failed step.
  Exit code 3 (login expired) is not retried. Scripts and MP3s are sanity-checked, and
  healthchecks.io is pinged after a successful run (`/podcast/healthcheck_url`).
