"""podcast fetch | script | audio | publish | cleanup | ping | login | voices"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from podcast import attempts, db, secrets
from podcast import config as config_mod
from podcast.config import Config

app = typer.Typer(no_args_is_help=True, add_completion=False)

ConfigOpt = Annotated[Path | None, typer.Option("--config", help="Path to config.yaml")]
DayOpt = Annotated[str | None, typer.Option("--day", help="YYYY-MM-DD (default: today)")]
EpOpt = Annotated[
    str | None,
    typer.Option(
        "--episode", help="Episode name (default: the day). Use e.g. 2026-11-30-2 for an extra one."
    ),
]
ArticlesOpt = Annotated[
    int | None,
    typer.Option("--articles", help="Number of articles (default: script.articles in config)"),
]
MinutesOpt = Annotated[
    int | None,
    typer.Option("--minutes", help="Episode length in minutes (default: script.minutes in config)"),
]
SourceOpt = Annotated[
    str, typer.Option("--source", help="economist | wsj (the WSJ episode is named YYYY-MM-DD-wsj)")
]
log = logging.getLogger("podcast")


def _setup(cfg_path: Path | None) -> Config:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return config_mod.load(cfg_path)


def _day(day: str | None) -> date:
    return date.fromisoformat(day) if day else date.today()


def _default_ep(day: date, source: str) -> str:
    """The Economist keeps the bare date (existing episodes); the others add their name."""
    return day.isoformat() + ("" if source == "economist" else f"-{source}")


def _ep(day: date, episode: str | None, source: str) -> str:
    return episode or _default_ep(day, source)


def _check_source(cfg: Config, source: str) -> None:
    if source not in cfg.enabled_sources:
        raise typer.BadParameter(f"unknown or disabled source: {source}", param_hint="--source")


def _folder(cfg: Config, episode: str) -> Path:
    d = cfg.data_path / episode
    d.mkdir(parents=True, exist_ok=True)
    return d


@app.command()
def login(
    site: Annotated[str, typer.Option(help="economist | wsj")] = "economist",
    config: ConfigOpt = None,
) -> None:
    """Open the site in the browser profile so you can log in by hand."""
    from podcast.fetch.login import interactive_login

    interactive_login(_setup(config), site)


@app.command()
def fetch(
    day: DayOpt = None,
    articles: ArticlesOpt = None,
    source: SourceOpt = "economist",
    config: ConfigOpt = None,
) -> None:
    """Homepage order -> full text for one source's top unused stories, slowly, once each."""
    from podcast import script as script_mod
    from podcast.fetch import fetch_articles, newsletter, select_for_fetch
    from podcast.fetch.browser import persistent_context
    from podcast.fetch.homepage import homepage_ranks, save_ranks

    cfg = _setup(config)
    _check_source(cfg, source)
    if articles and articles > cfg.script.articles:
        # More articles than usual (e.g. an extra, longer episode): read further down the
        # homepage and fetch a few spares beyond the ones wanted.
        cfg.fetch.homepage_top_n += articles
        cfg.fetch.max_articles = max(cfg.fetch.max_articles, articles + 3)
        cfg.script.articles = articles
    conn = db.connect(cfg.db_path)
    d = _day(day)
    html_dir = cfg.data_path / d.isoformat() / "html"
    scfg = cfg.sources[source]
    if scfg.fetcher == "newsletter":
        # No browser: the day's email digest(s) from the box's Gmail account.
        ncfg = scfg.newsletter
        assert ncfg, f"source {source} needs a newsletter: block"
        issues = newsletter.find_issues(
            ncfg,
            secrets.get(ncfg.user_param, cfg.aws.region),
            secrets.get(ncfg.password_param, cfg.aws.region),
        )
        if not issues:
            log.error(
                "no What's News issue for %s (none on Sun/Mon mornings); not retried", d.isoformat()
            )
            raise typer.Exit(3)  # not retried by deploy/retry.sh
        n = newsletter.import_issues(conn, source, issues, d)
        log.info("%s newsletter: %d issues found, %d new", source, len(issues), n)
        stats = {}
    else:
        with persistent_context(cfg) as ctx:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            urls = homepage_ranks(
                page, source, scfg.homepage, cfg.fetch.homepage_top_n, html_dir, today=d
            )
            save_ranks(conn, source, urls, d)
            log.info("%s homepage: %d story links", source, len(urls))
            stats = fetch_articles(
                cfg, conn, ctx, select_for_fetch(conn, d, cfg.fetch.max_articles, source), html_dir
            )
    usable = len(
        script_mod.top_articles(conn, d, cfg.script.articles, _default_ep(d, source), source)
    )
    log.info("fetch: %s; %d usable articles", stats, usable)
    if any(s.get("paywalled") or s.get("challenge") for s in stats.values()):
        # A paywall or bot check usually means the login expired. Still make today's episode
        # if enough articles are available; exit 3 (not retried) when there aren't.
        log.error(
            "fetch hit a paywall/bot check (see data/%s/html); the login may need renewing.",
            d.isoformat(),
        )
        if usable < cfg.script.articles:
            raise typer.Exit(3)
    if not usable:
        log.error("no usable articles: no story links on the homepage, or all %d were used "
                  "in earlier episodes; see data/%s/html", cfg.fetch.homepage_top_n, d.isoformat())
        raise typer.Exit(1)


@app.command()
def script(
    day: DayOpt = None,
    episode: EpOpt = None,
    articles: ArticlesOpt = None,
    minutes: MinutesOpt = None,
    source: SourceOpt = "economist",
    model: Annotated[
        str | None, typer.Option(help="OpenRouter model id (default: script.model in config)")
    ] = None,
    articles_from: Annotated[
        str | None, typer.Option(help="Use the articles of this earlier episode (a remake)")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """One prompt -> script.N.txt, a new attempt (skips articles covered by earlier episodes)."""
    from podcast import llm
    from podcast import script as script_mod

    cfg = _setup(config)
    _check_source(cfg, source)
    cfg.script.articles = articles or cfg.script.articles
    minutes = minutes or cfg.script.minutes
    cfg.script.model = model or cfg.script.model
    conn = db.connect(cfg.db_path)
    d = _day(day)
    ep = _ep(d, episode, source)
    if articles_from:
        arts = script_mod.articles_of(conn, articles_from)
        cfg.script.articles = len(arts) or cfg.script.articles
    else:
        arts = script_mod.top_articles(conn, d, cfg.script.articles, ep, source)
    if not arts:
        log.error("no fetched %s articles for %s; run fetch first", source, d.isoformat())
        raise typer.Exit(1)
    digest = cfg.sources[source].fetcher == "newsletter"  # one row holds many stories
    if len(arts) < cfg.script.articles and not digest:
        log.warning("only %d unused articles available", len(arts))
    log.info("model %s; articles: %s", cfg.script.model, [a["title"] for a in arts])
    text, usage = llm.complete(
        cfg,
        script_mod.build_prompt(
            arts,
            minutes,
            cfg.sources[source].name,
            cfg.sources[source].prompt,
            cfg.script.articles if digest else None,
        ),
    )
    path = attempts.next_path(_folder(cfg, ep), "script", "txt")
    if problem := script_mod.check(script_mod.parse(text), minutes):
        rejected = attempts.rejected_path(path)
        rejected.write_text(text)
        log.error("script rejected (%s); saved as %s", problem, rejected.name)
        raise typer.Exit(4)
    if not articles_from:  # a remake leaves the articles marked as the original's
        script_mod.mark_used(conn, ep, arts)
    path.write_text(text)
    path.with_suffix(".json").write_text(
        json.dumps(
            [{"id": a["id"], "title": a["title"], "url": a["url"]} for a in arts],
            ensure_ascii=False,
            indent=1,
        )
    )
    lines = script_mod.parse(text)
    log.info(
        "script: %d lines, %d chars, usage %s -> %s",
        len(lines),
        sum(len(t) for _, t in lines),
        usage,
        path,
    )


@app.command()
def audio(
    day: DayOpt = None,
    episode: EpOpt = None,
    source: SourceOpt = "economist",
    config: ConfigOpt = None,
) -> None:
    """One ElevenLabs dialogue request: the latest script -> episode.N.mp3, a new attempt."""
    from podcast import elevenlabs
    from podcast import script as script_mod

    cfg = _setup(config)
    _check_source(cfg, source)
    folder = _folder(cfg, _ep(_day(day), episode, source))
    script_path = attempts.latest(folder, "script", "txt")
    if not script_path:
        log.error("no script in %s; run script first", folder)
        raise typer.Exit(1)
    log.info("using %s", script_path.name)
    lines = script_mod.parse(script_path.read_text())
    key = secrets.get(cfg.elevenlabs.api_key_param, cfg.aws.region)
    mp3 = elevenlabs.dialogue(key, lines, cfg.elevenlabs.voices, cfg.elevenlabs.model)
    if len(mp3) < elevenlabs.MIN_MP3_BYTES:
        log.error("audio rejected: only %d bytes", len(mp3))
        raise typer.Exit(5)
    mp3_path = attempts.next_path(folder, "episode", "mp3")
    mp3_path.write_bytes(mp3)
    # The show notes travel with the audio, so a later script attempt can't mismatch them.
    mp3_path.with_suffix(".json").write_text(attempts.sources_for(script_path).read_text())
    log.info("audio: %s (%d bytes)", mp3_path, mp3_path.stat().st_size)


@app.command()
def publish(
    day: DayOpt = None,
    episode: EpOpt = None,
    source: SourceOpt = "economist",
    config: ConfigOpt = None,
) -> None:
    """Upload the latest episode.N.mp3 and rewrite the feed."""
    from podcast import publish as publish_mod

    cfg = _setup(config)
    _check_source(cfg, source)
    conn = db.connect(cfg.db_path)
    d = _day(day)
    ep = _ep(d, episode, source)
    folder = _folder(cfg, ep)
    mp3_path = attempts.latest(folder, "episode", "mp3")
    if not mp3_path:
        log.error("no audio in %s; run audio first", folder)
        raise typer.Exit(1)
    log.info("using %s", mp3_path.name)
    sources = json.loads(attempts.sources_for(mp3_path).read_text())
    notes = publish_mod.show_notes(sources)
    token = secrets.get(cfg.publish.token_param, cfg.aws.region)
    title = publish_mod.episode_title(cfg.sources[source].label, d, ep, _default_ep(d, source))
    publish_mod.publish(cfg, conn, ep, mp3_path.read_bytes(), title, notes, token)
    log.info("published episode %s and updated the feed", ep)  # feed URL is secret: not logged


@app.command()
def cleanup(keep_days: int = 14, config: ConfigOpt = None) -> None:
    """Delete article text, saved pages (logged-in HTML/screenshots) and audio older than N days."""
    cfg = _setup(config)
    conn = db.connect(cfg.db_path)
    n_text = db.purge_old_text(conn, keep_days)
    n_dirs = db.purge_old_dirs(cfg.data_path, keep_days)
    log.info("cleanup: cleared %d article bodies, removed %d old day folders", n_text, n_dirs)


@app.command()
def ping(config: ConfigOpt = None) -> None:
    """Tell healthchecks.io the episode is out; it alerts when no ping arrives on schedule."""
    import httpx

    cfg = _setup(config)
    url = secrets.get(cfg.healthcheck_param, cfg.aws.region)
    for attempt in range(3):
        try:
            httpx.get(url, timeout=10).raise_for_status()
            log.info("healthcheck pinged")
            return
        except httpx.HTTPError as e:
            log.warning("healthcheck ping attempt %d failed: %s", attempt + 1, e)
    raise typer.Exit(1)


@app.command()
def voices(config: ConfigOpt = None) -> None:
    """List ElevenLabs voices (to pick ids for config)."""
    from podcast import elevenlabs

    cfg = _setup(config)
    key = secrets.get(cfg.elevenlabs.api_key_param, cfg.aws.region)
    for v in elevenlabs.list_voices(key):
        labels = v.get("labels") or {}
        typer.echo(
            f"{v['voice_id']}  {v['name']:25s} {labels.get('gender', '')} "
            f"{labels.get('accent', '')} {labels.get('language', '')}"
        )


if __name__ == "__main__":
    app()
