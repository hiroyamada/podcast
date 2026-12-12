"""Pick the day's top articles and write the script with one prompt."""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from pathlib import Path

PROMPT = Path(__file__).parent / "prompt_ja.md"  # default; others sit beside it
LINE = re.compile(r"^\s*(男|女)\s*[:：]\s*(.+?)\s*$")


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


def articles_of(conn: sqlite3.Connection, episode: str) -> list[sqlite3.Row]:
    """The articles another episode covered, in homepage order (to remake it differently)."""
    return conn.execute(
        """SELECT id, title, dek, url, text FROM articles
           WHERE used_in = ? AND text IS NOT NULL ORDER BY homepage_rank""",
        (episode,),
    ).fetchall()


def mark_used(conn: sqlite3.Connection, episode: str, articles: list[sqlite3.Row]) -> None:
    conn.execute("UPDATE articles SET used_in = NULL WHERE used_in = ?", (episode,))
    conn.executemany(
        "UPDATE articles SET used_in = ? WHERE id = ?", [(episode, a["id"]) for a in articles]
    )
    conn.commit()


def build_prompt(
    articles: list[sqlite3.Row],
    minutes: int = 5,
    source: str = "The Economist",
    prompt: str = "prompt_ja.md",
    stories: int | None = None,
) -> str:
    """`stories` is {articles} when a row holds many stories (a digest); default: the rows."""
    head = (
        (PROMPT.parent / prompt)
        .read_text()
        .strip()
        .replace("{minutes}", str(minutes))
        .replace("{articles}", str(stories or len(articles)))
        .replace("{source}", source)
    )
    parts = [head, ""]
    for i, a in enumerate(articles, 1):
        parts += [
            f"--- 記事{i} ---",
            f"Title: {a['title']}",
            f"Subtitle: {a['dek']}",
            "",
            a["text"].strip(),
            "",
        ]
    return "\n".join(parts)


def parse(script: str) -> list[tuple[str, str]]:
    """'男：...' / '女：...' lines -> [(speaker, text)]. Other lines are ignored."""
    return [(m[1], m[2]) for line in script.splitlines() if (m := LINE.match(line))]


# A 5-minute two-host episode is roughly 60-100 lines and ~2,000 characters. These bounds (for
# 5 minutes; they scale with the length) only catch broken output (wrong format, truncated,
# runaway), not style.
MIN_LINES, MIN_CHARS, MAX_CHARS = 20, 800, 8000


def check(lines: list[tuple[str, str]], minutes: int = 5) -> str | None:
    """None if the parsed script looks usable, else what's wrong with it."""
    chars = sum(len(t) for _, t in lines)
    k = minutes / 5
    min_lines, min_chars, max_chars = (
        round(MIN_LINES * k),
        round(MIN_CHARS * k),
        round(MAX_CHARS * k),
    )
    if len(lines) < min_lines:
        return f"{len(lines)} 男/女 lines (want >= {min_lines})"
    if not min_chars <= chars <= max_chars:
        return f"{chars} characters (want {min_chars}-{max_chars})"
    if len({s for s, _ in lines}) < 2:
        return "only one speaker"
    return None
