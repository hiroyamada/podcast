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
