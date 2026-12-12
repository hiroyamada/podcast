# Daily News Podcast

A pipeline that turns the morning's front-page stories into a short, two-host podcast episode and
publishes it to a private RSS feed. Every day it picks the top stories from a news site's
homepage, reads them with a logged-in headless browser, has an LLM write a conversational Japanese
script, renders it to MP3 with a text-to-dialogue model, and uploads the result to S3 for any
podcast app. It runs unattended on a small Linux box, with retries, resumable runs and a
dead-man's-switch alert.

It is a personal tool: I use it with my own subscriptions to The Economist and The Wall Street
Journal, one episode per source per morning, in a single feed. It is meant for personal use with
your own subscriptions: it reads only pages your logged-in account can already open, and nothing
fetched, generated or recorded is stored in this repository (`data/`, audio and scripts are
git-ignored).

## How it works

```mermaid
flowchart LR
    H[Homepage order] --> F[fetch<br/>Chromium + trafilatura]
    F --> DB[(SQLite)]
    DB --> S[script<br/>one LLM prompt]
    S --> A[audio<br/>text-to-dialogue]
    A --> P[publish<br/>S3 + RSS]
    P --> R[cleanup + healthcheck ping]
```

Each stage is a `podcast` CLI command and a separate job in the GitHub Actions workflow:

1. **fetch** loads the source's homepage once in a persistent, logged-in Chromium profile
   (Playwright) and keeps the article links in page order, which is the paper's own editorial
   ranking. Only `https` article URLs on the publication's own host, not older than a week, are
   kept. The top few stories (8 by default, to leave spares for the 5 an episode uses) are then
   opened once each, slowly (random 15-40 s pauses), and the body is extracted with trafilatura.
   A page is classified as `ok`, `paywalled` (the login expired) or `challenge` (a bot check); on
   the first non-`ok` page the site is abandoned for the day and the HTML is saved for
   diagnosis. Everything lands in SQLite (`articles` table).
2. **script** takes the day's top unused articles in homepage order (skipping newsletters and
   stories an earlier episode already covered) and sends them in one prompt
   (`podcast/prompt_ja.md`) to a model on OpenRouter. The reply must parse as alternating
   `男：` / `女：` lines and pass sanity bounds (line count, length, two speakers), or it is
   rejected and saved aside.
3. **audio** sends the script to the ElevenLabs text-to-dialogue endpoint with one voice per
   speaker and writes an MP3. Long scripts are split into whole-line chunks and the MP3 parts
   are concatenated. Server errors and rate limits are retried with backoff.
4. **publish** uploads the MP3 to S3 and rewrites `feed.xml` with the latest episodes (28 by
   default), deleting older MP3s.
5. **cleanup** and **ping** run after a publish: purge article bodies, saved pages and local
   episode folders older than 14 days, then ping healthchecks.io.

## Key decisions and tradeoffs

- **Homepage order decides the episode.** No scoring or LLM ranking step: the publication's own
  editorial ordering is a free, good signal. An earlier version of this project used a
  multi-pass script pipeline (rank, write, punch up, critique, fact-check); I replaced it with
  one prompt because it was simpler to run and to debug.
- **Keep every attempt.** Re-running `script` or `audio` never overwrites anything:
  `data/<episode>/` holds `script.1.txt`, `script.2.txt`, ... (rejected ones as
  `script.N.rejected.txt`) and `episode.1.mp3`, ..., each with a JSON sidecar of its source
  articles so the show notes always match the audio. The next step uses the latest good
  attempt, so a bad take can be compared with an earlier one.
- **Retry and resume.** Each stage is its own workflow job, wrapped in `deploy/retry.sh`
  (3 attempts, 10 minutes apart). Because stages persist their output, **Re-run failed jobs**
  on GitHub resumes at the failed stage instead of starting over. Exit codes carry meaning: `3`
  (expired login, or no What's News issue arrived) is never retried because retrying cannot help;
  `4` is a rejected script, `5` a rejected MP3 (under about a minute of audio).
- **One independent chain per source.** `daily.yml` calls `episode.yml` once per source, so a bot
  check on one site does not stop the other episode.
- **Self-hosted runner, started by a timer on the box.** Fetching needs the box's fixed IP and
  its logged-in browser profile, so the Actions jobs run on a self-hosted runner. GitHub's
  `schedule:` trigger ran hours late or skipped days, so a systemd timer on the box dispatches
  the workflow instead (one timer per source: Economist 04:30, WSJ 08:00 Tue-Sat) (`deploy/trigger.py`, using a fine-grained token that can only
  start workflows in this repo). Actions still provides run buttons, per-step logs and the
  re-run UI.
- **Hardening.** The runner is a dedicated `podcast` user without sudo, under systemd sandboxing
  (`NoNewPrivileges`, `ProtectSystem=strict`, read-only home except the data directory,
  `PrivateTmp`). Chromium runs with its own sandbox on, enabled by a narrow AppArmor profile for
  Playwright's binary rather than by disabling the sandbox. Passwords are typed by hand into the
  site's own login page over noVNC and never pass through this code. The browser only ever opens
  vetted article URLs, a bot check is waited out but never interacted with, and the GitHub
  Action and runner versions are pinned (with a checksum for the runner download).
- **Private feed without auth.** The feed and MP3s live under an unguessable token prefix
  in S3. The bucket policy allows public reads only under that prefix and does not allow
  listing, and the feed carries `<itunes:block>` so directories ignore it. The feed URL is never
  logged.
- **Secrets are never in the repo.** API keys and the feed token come from AWS SSM Parameter
  Store (the box's IAM role may read only `/podcast/*`); environment variables override them for
  local runs (`podcast/secrets.py`).
- **Alerts on silence, not noise.** healthchecks.io is pinged after each published episode, so it
  alerts only if neither source has published by the expected time. GitHub emails on failed runs.

## Configuration

`config.yaml` holds the defaults; an optional git-ignored `config.local.yaml` next to it is
deep-merged on top. The main sections:

| Section | What it controls |
| --- | --- |
| `sources` | One entry per news source: `homepage`, display `name`/`label`, and the `fetcher` (`playwright`, or `newsletter`: an email digest, with a `newsletter:` block and optional `prompt` file) |
| `fetch` | How many homepage stories to read, how many articles to fetch, pause range, minimum word count |
| `script` | LLM model id on OpenRouter, number of articles, episode length in minutes |
| `elevenlabs` | Model and the voice id for each speaker (`podcast voices` lists yours) |
| `publish` | Feed title, token SSM parameter, number of episodes kept |
| `openrouter`, `aws` | API base URL and AWS region |

Environment variables:

| Variable | Purpose |
| --- | --- |
| `PODCAST_BUCKET` | S3 bucket for the feed and MP3s (or `publish.bucket` in `config.local.yaml`) |
| `PODCAST_HOME` | Directory for `data/` and the browser profile instead of the repo root |
| `OPENROUTER_API_KEY`, `ELEVENLABS_API_KEY` | Override the SSM parameters `/podcast/openrouter_key`, `/podcast/elevenlabs_key` |
| `FEED_TOKEN`, `HEALTHCHECK_URL` | Override `/podcast/feed_token`, `/podcast/healthcheck_url` |

`/podcast/github_dispatch_token` (SSM only) is used by the timer on the box. The show itself is
the prompt in `podcast/prompt_ja.md`; edit it to change the tone or structure.

## Setup, run and test

Requirements: Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run playwright install chromium

uv run pytest                          # tests (fakes for the browser and HTTP, no network)
uv run ruff check && uv run ruff format --check
```

Run the stages by hand (a display or macOS is needed for the headful browser):

```bash
uv run podcast login --site economist   # log in once by hand; the profile keeps the cookies
uv run podcast fetch                    # --source economist (default) | wsj, --day YYYY-MM-DD
uv run podcast script                   # --minutes, --articles, --model, --episode, --articles-from
uv run podcast audio
uv run podcast publish
uv run podcast voices                   # list ElevenLabs voice ids for config.yaml
```

Extra episodes are named `YYYY-MM-DD-2`, `-3`, ... (`YYYY-MM-DD-wsj[-N]` for the WSJ); an extra
episode takes the next unused stories. `--articles-from <episode>` remakes an earlier episode's
articles, for example with a different model or length.

## Deployment

The pipeline runs on a single Ubuntu 24.04 box (`deploy/provision.sh` creates one on EC2).

- `deploy/provision.sh` creates the instance, a key pair, an SSH-restricted security group and an
  IAM role that can read only the `/podcast/*` SSM parameters.
- `deploy/s3-setup.sh` creates the bucket, with public read only under the secret token prefix,
  and lets the role upload there.
- `make setup-box PODCAST_HOST=<address> PODCAST_BUCKET=<bucket>` installs packages and Xvfb, the
  `podcast` user, the Chromium AppArmor profile, the GitHub Actions runner (label `podcast`) with
  systemd hardening, and the two Asia/Tokyo trigger timers. It is safe to re-run.
- `make login` tunnels noVNC to the box so you can renew a site login by hand; `make logs` shows
  the runner's log.

In **Actions → Daily episodes**, *Run workflow* takes `source` (all / economist / wsj), `step`
(all or one stage), `day`, and the same options as the CLI: `episode`, `articles`, `minutes`,
`model`, `articles_from`. The timers start the same workflow with `source` set.

**WSJ.** The WSJ site blocks Playwright, so its episode is built from the "What's News" email
digest instead. The box has its own Gmail account subscribed to it; `podcast fetch --source wsj`
(`fetcher: newsletter`) reads that mailbox over IMAP, read-only (`BODY.PEEK`, nothing is marked
read or changed), takes the What's News issues received in the last 20 hours (not the "Action
Required" or "Welcome" mails), turns each into plain text without the footer, and stores it as one
article. If none has arrived yet it checks every 2 minutes for up to 30. The script step then uses
`prompt_ja_digest.md`, which picks the ~5 most important stories from the digest.

- Schedule: the Economist at 04:30 Tokyo, the WSJ at 08:00 Tue-Sat (the issue arrives about
  07:30-07:50 for the previous US evening). There is no issue on Sunday and Monday mornings, so no
  WSJ episode then; with no issue the fetch exits 3 (not retried) and the Economist is unaffected.
- Credentials are SSM parameters, never in the repo: `/podcast/gmail_user` (the address) and
  `/podcast/gmail_app_password` (a Google app password, SecureString). Add them without echoing
  the password:

  ```bash
  aws ssm put-parameter --region ap-northeast-1 --name /podcast/gmail_user --type String \
    --value 'address@example.com' --overwrite
  read -rs P && aws ssm put-parameter --region ap-northeast-1 --name /podcast/gmail_app_password \
    --type SecureString --value "$P" --overwrite; unset P
  ```

  Spaces in the app password are ignored.

## Project layout

```text
podcast/
  cli.py          Typer commands: fetch, script, audio, publish, cleanup, ping, login, voices
  config.py       Pydantic config model, config.local.yaml overlay
  secrets.py      SSM / environment secret lookup
  db.py           SQLite schema and retention purge
  attempts.py     Numbered script.N / episode.N attempts
  script.py       Article selection, prompt building, script parsing and checks
  llm.py          OpenRouter chat call
  elevenlabs.py   Text-to-dialogue request with retries and chunking
  publish.py      S3 upload and RSS feed
  prompt_ja.md    The show prompt (prompt_ja_digest.md: the variant for an email digest)
  fetch/          browser, homepage ranking, extraction, paywall classifier, login, newsletter (IMAP) import
tests/            pytest suite and small HTML fixtures
deploy/           Box provisioning, runner and timer setup, retry wrapper
.github/workflows/ daily.yml (entry point) and episode.yml (one source's chain)
```

## Status and limitations

- It works for me day to day, but it is a personal project, not a general product: the prompt,
  the `男`/`女` speaker format and the episode titles are Japanese, and the homepage and
  paywall heuristics are tuned to The Economist and The Wall Street Journal.
- Extraction and paywall detection are heuristics that can break when a site changes its markup;
  non-`ok` pages are saved so the markers can be retuned.
- Tests cover the logic with fakes (selection, parsing, feed XML, retry behavior, URL vetting,
  attempt numbering); the live browser, OpenRouter, ElevenLabs and AWS calls are not exercised
  by the suite, and there is no CI workflow for tests yet.
- The WSJ episode covers only what the "What's News" email digest mentions, and there is none on
  Sunday and Monday mornings (Tokyo).
- The deploy scripts target Ubuntu 24.04 and AWS, and assume a single runner (jobs run one after
  another).

## License

MIT, see [LICENSE](LICENSE).
