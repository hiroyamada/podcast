"""podcast fetch | script | login"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from podcast import config as config_mod
from podcast import db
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
    source: SourceOpt = "economist",
    config: ConfigOpt = None,
) -> None:
    """Homepage order -> full text for one source's top unused stories, slowly, once each."""
    from podcast import script as script_mod
    from podcast.fetch import fetch_articles, select_for_fetch
    from podcast.fetch.browser import persistent_context
    from podcast.fetch.homepage import homepage_ranks, save_ranks

    cfg = _setup(config)
    _check_source(cfg, source)
    conn = db.connect(cfg.db_path)
    d = _day(day)
    html_dir = cfg.data_path / d.isoformat() / "html"
    scfg = cfg.sources[source]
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
        # A paywall or bot check usually means the login expired.
        log.error(
            "fetch hit a paywall/bot check (see data/%s/html); the login may need renewing.",
            d.isoformat(),
        )
    if not usable:
        log.error("no usable articles (homepage blocked?); see data/%s/html", d.isoformat())
        raise typer.Exit(1)


@app.command()
def script(
    day: DayOpt = None,
    episode: EpOpt = None,
    source: SourceOpt = "economist",
    config: ConfigOpt = None,
) -> None:
    """One prompt -> script.txt (skips articles covered by earlier episodes)."""
    from podcast import llm
    from podcast import script as script_mod

    cfg = _setup(config)
    _check_source(cfg, source)
    minutes = cfg.script.minutes
    conn = db.connect(cfg.db_path)
    d = _day(day)
    ep = _ep(d, episode, source)
    arts = script_mod.top_articles(conn, d, cfg.script.articles, ep, source)
    if not arts:
        log.error("no fetched %s articles for %s; run fetch first", source, d.isoformat())
        raise typer.Exit(1)
    if len(arts) < cfg.script.articles:
        log.warning("only %d unused articles available", len(arts))
    log.info("model %s; articles: %s", cfg.script.model, [a["title"] for a in arts])
    text, usage = llm.complete(
        cfg, script_mod.build_prompt(arts, minutes, cfg.sources[source].name)
    )
    folder = _folder(cfg, ep)
    path = folder / "script.txt"
    script_mod.mark_used(conn, ep, arts)
    path.write_text(text)
    (folder / "sources.json").write_text(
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


if __name__ == "__main__":
    app()
