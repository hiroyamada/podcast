"""Pick the day's articles: load each homepage once (logged in) and keep top story URLs in order.

The homepage order is the paper's own editorial ranking, so it decides which articles make
the episode. Only https article URLs on the paper's own host are kept; nothing else ever
reaches the logged-in browser.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit, urlunsplit

if TYPE_CHECKING:
    from playwright.sync_api import Page

log = logging.getLogger(__name__)

ARTICLE_HOSTS = {
    "economist": ("www.economist.com",),
    "wsj": ("www.wsj.com",),
}

# Collect hrefs in DOM order, which approximates visual priority on both sites.
_JS_LINKS = "() => Array.from(document.querySelectorAll('main a[href], a[href]')).map(a => a.href)"


def normalize_url(url: str) -> str:
    """Strip query/fragment (e.g. WSJ's ?mod=hp_lead_pos1) so each story has one URL."""
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/"), "", ""))


def is_article_url(source: str, url: str) -> bool:
    """An https article URL on the publication's own host with a dated/slugged path."""
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc not in ARTICLE_HOSTS[source]:
        return False
    parts = [x for x in p.path.split("/") if x]
    if source == "economist":
        # /<section>/<yyyy>/<mm>/<dd>/<slug>; not podcast pages or "The world in brief" items
        return (
            len(parts) >= 5
            and parts[1].isdigit()
            and parts[0] not in ("podcasts", "the-world-in-brief")
        )
    if source == "wsj":
        # /<section>/.../<slug-with-hash>  e.g. /world/china/xi-...-c6c7bd6d
        return (
            len(parts) >= 2
            and "-" in parts[-1]
            and parts[0] not in ("video", "podcasts", "livecoverage")
        )
    return False


def _url_date(url: str) -> date | None:
    """The /yyyy/mm/dd/ date in an article URL, if there is one."""
    m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", url)
    try:
        return date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None


def rank_links(
    source: str, hrefs: list[str], top_n: int, today: date | None = None, max_age_days: int = 7
) -> list[str]:
    """Article links in page order. Skips ones dated more than max_age_days before today
    (homepages also link "most read" pieces from weeks ago)."""
    oldest = (today or date.today()) - timedelta(days=max_age_days)
    out: list[str] = []
    for h in hrefs:
        u = normalize_url(h)
        d = _url_date(u)
        if is_article_url(source, u) and u not in out and (d is None or d >= oldest):
            out.append(u)
        if len(out) >= top_n:
            break
    return out


def homepage_ranks(
    page: Page,
    source: str,
    url: str,
    top_n: int,
    debug_dir: Path | None = None,
    retry_wait_ms: int = 20_000,
    today: date | None = None,
) -> list[str]:
    """`page` is a Playwright page from the persistent context.

    A bot check on the first visit of the day can outlast the wait, so if no story links
    are found we wait and load once more. If it still fails, log what the page was and
    save it (HTML + screenshot) to `debug_dir` for diagnosis.
    """
    for attempt in (1, 2):
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        cleared = wait_out_interstitial(page)
        page.wait_for_timeout(3000)
        links = rank_links(source, page.evaluate(_JS_LINKS), top_n, today)
        if links:
            if attempt == 2:
                log.info("%s homepage: found %d links on retry", source, len(links))
            return links
        log.warning(
            "%s homepage attempt %d: 0 story links (title %r, bot check cleared: %s)",
            source,
            attempt,
            page.title()[:80],
            cleared,
        )
        if attempt == 1:
            page.wait_for_timeout(retry_wait_ms)
    if debug_dir is not None:
        debug_dir.mkdir(parents=True, exist_ok=True)
        (debug_dir / f"homepage-{source}.html").write_text(page.content())
        page.screenshot(path=str(debug_dir / f"homepage-{source}.png"))
        log.warning("%s homepage: saved page to %s", source, debug_dir)
    return []


def save_ranks(conn: sqlite3.Connection, source: str, urls: list[str], day: date) -> None:
    """Record today's homepage order. A story seen on an earlier day moves to today's rank
    (keeping its fetched text, if any)."""
    conn.executemany(
        """INSERT INTO articles (source, url, homepage_rank, discovered_on) VALUES (?,?,?,?)
           ON CONFLICT(url) DO UPDATE SET homepage_rank = excluded.homepage_rank,
             discovered_on = excluded.discovered_on""",
        [(source, u, i, day.isoformat()) for i, u in enumerate(urls, 1)],
    )
    conn.commit()


INTERSTITIAL_TITLES = ("just a moment", "attention required", "please wait")


def wait_out_interstitial(page: Page, timeout_s: int = 60) -> bool:
    """Cloudflare-style "Just a moment..." pages clear by themselves after a few seconds.

    Only waits; never interacts with a challenge. Returns False if still on one.
    """
    for _ in range(timeout_s):
        if not page.title().lower().startswith(INTERSTITIAL_TITLES):
            return True
        page.wait_for_timeout(1000)
    return False
