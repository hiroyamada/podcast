"""Pick the day's top articles."""

from __future__ import annotations

import sqlite3
from datetime import date


def top_articles(
    conn: sqlite3.Connection,
    day: date,
    n: int,
    episode: str | None = None,
    source: str | None = None,
) -> list[sqlite3.Row]:
    """The day's fetched homepage stories (of one source, if given) in homepage order
    (the paper's own ranking).

    Skips articles already covered by another episode (re-running the same episode reuses
    its own articles), and newsletter pieces ("Plot Twist newsletter: ...").
    """
    return conn.execute(
        """SELECT id, title, dek, url, text FROM articles
           WHERE fetch_status = 'ok' AND text IS NOT NULL AND discovered_on = ?
             AND (used_in IS NULL OR used_in = ?)
             AND (? IS NULL OR source = ?)
             AND url NOT LIKE '%newsletter%' AND lower(title) NOT LIKE '%newsletter%'
           ORDER BY homepage_rank
           LIMIT ?""",
        (day.isoformat(), episode or day.isoformat(), source, source, n),
    ).fetchall()


def mark_used(conn: sqlite3.Connection, episode: str, articles: list[sqlite3.Row]) -> None:
    conn.execute("UPDATE articles SET used_in = NULL WHERE used_in = ?", (episode,))
    conn.executemany(
        "UPDATE articles SET used_in = ? WHERE id = ?", [(episode, a["id"]) for a in articles]
    )
    conn.commit()
