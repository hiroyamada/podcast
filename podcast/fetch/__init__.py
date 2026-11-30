"""Fetch stage: full text for the day's top homepage stories, slowly, once each."""

from __future__ import annotations

import logging
import random
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from podcast.config import Config
from podcast.fetch.extract import extract
from podcast.fetch.homepage import wait_out_interstitial
from podcast.fetch.paywall import classify

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext

log = logging.getLogger(__name__)


def select_for_fetch(
    conn: sqlite3.Connection, day: date, max_articles: int, source: str | None = None
) -> list[sqlite3.Row]:
    """The day's top `max_articles` homepage stories (of one source, if given) not yet used in
    an episode, minus ones that already failed; returns the ones still to fetch. Newsletter
    pieces are never used, so they are never fetched.
    """
    rows = conn.execute(
        """SELECT * FROM articles WHERE discovered_on = ? AND used_in IS NULL
             AND (? IS NULL OR source = ?)
             AND fetch_status NOT IN ('paywalled', 'challenge', 'error')
             AND url NOT LIKE '%newsletter%'
           ORDER BY homepage_rank LIMIT ?""",
        (day.isoformat(), source, source, max_articles),
    ).fetchall()
    return [r for r in rows if r["fetch_status"] == "pending"]


def fetch_articles(
    cfg: Config,
    conn: sqlite3.Connection,
    ctx: BrowserContext,
    rows: list[sqlite3.Row],
    html_dir: Path,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, dict[str, int]]:
    """Fetch rows with the logged-in context. Stops a site on its first paywall/challenge.

    Returns per-source counters, e.g. {"wsj": {"ok": 18, "paywalled": 1}}.
    """
    html_dir.mkdir(parents=True, exist_ok=True)
    dead: set[str] = set()
    stats: dict[str, dict[str, int]] = {}
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    lo, hi = cfg.fetch.delay_seconds
    first = True
    for r in rows:
        src, url = r["source"], r["url"]
        s = stats.setdefault(src, {})
        if src in dead:  # left pending, so a run after re-login fetches it
            s["skipped"] = s.get("skipped", 0) + 1
            continue
        if not first:
            sleep(random.uniform(lo, hi))
        first = False
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            wait_out_interstitial(page)
            page.wait_for_timeout(random.randint(2500, 5000))
            page.mouse.wheel(0, random.randint(600, 1600))  # lazy-loaded body paragraphs
            page.wait_for_timeout(random.randint(800, 2000))
            html = page.content()
        except Exception as e:  # noqa: BLE001 - one bad page must not abort the run
            log.warning("fetch error %s: %s", url, e)
            conn.execute(
                "UPDATE articles SET fetch_status='error', fetch_error=?, fetched_at=? WHERE id=?",
                (str(e)[:500], datetime.now(UTC).isoformat(), r["id"]),
            )
            s["error"] = s.get("error", 0) + 1
            conn.commit()
            continue
        ex = extract(html, url)
        status = classify(src, html, ex.word_count, cfg.fetch.min_words, ex.text)
        s[status] = s.get(status, 0) + 1
        if status == "ok":
            conn.execute(
                """UPDATE articles SET title=?, dek=?, published_at=?, text=?, word_count=?,
                   content_hash=?, fetch_status='ok', fetched_at=? WHERE id=?""",
                (
                    ex.title,
                    ex.dek,
                    ex.published_at,
                    ex.text,
                    ex.word_count,
                    ex.content_hash,
                    datetime.now(UTC).isoformat(),
                    r["id"],
                ),
            )
        else:
            (html_dir / f"{src}-{r['id']}-{status}.html").write_text(html)
            conn.execute(
                "UPDATE articles SET fetch_status=?, word_count=?, fetched_at=? WHERE id=?",
                (status, ex.word_count, datetime.now(UTC).isoformat(), r["id"]),
            )
            log.error(
                "%s on %s (%d words) - stopping %s for today", status, url, ex.word_count, src
            )
            dead.add(src)
        conn.commit()
    return stats
