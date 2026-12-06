"""Import articles read by an outside reader (the WSJ reader on the box) from an inbox folder.

The reader writes <inbox>/<day>.json: [{"rank", "url", "title", "dek", "text"}, ...].
"""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

from podcast.fetch.homepage import is_article_url, normalize_url

log = logging.getLogger(__name__)


def wait_for_file(
    path: Path,
    timeout_s: float = 20 * 60,
    poll_s: float = 30,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Poll until `path` exists; False if it still doesn't after timeout_s."""
    waited = 0.0
    while not path.exists():
        if waited >= timeout_s:
            return False
        sleep(poll_s)
        waited += poll_s
    return True


def import_articles(conn: sqlite3.Connection, source: str, path: Path, day: date) -> int:
    """Upsert the file's articles as fetched. Returns how many were imported.

    An article already used in an episode keeps its text and used_in (only its rank moves).
    """
    items = json.loads(path.read_text())
    now = datetime.now(UTC).isoformat()
    n = 0
    for i, a in enumerate(items, 1):
        url = normalize_url(str(a.get("url", "")))
        text = a.get("text")
        if not is_article_url(source, url) or not isinstance(text, str) or not text.strip():
            log.warning("inbox: skipping %r", a.get("url"))
            continue
        rank = a.get("rank") if isinstance(a.get("rank"), int) else i
        conn.execute(
            """INSERT INTO articles (source, url, homepage_rank, discovered_on) VALUES (?,?,?,?)
               ON CONFLICT(url) DO UPDATE SET homepage_rank = excluded.homepage_rank,
                 discovered_on = excluded.discovered_on""",
            (source, url, rank, day.isoformat()),
        )
        conn.execute(
            """UPDATE articles SET title=?, dek=?, text=?, word_count=?, fetch_status='ok',
                 fetched_at=? WHERE url=? AND used_in IS NULL""",
            (a.get("title"), a.get("dek") or "", text.strip(), len(text.split()), now, url),
        )
        n += 1
    conn.commit()
    return n
