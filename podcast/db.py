"""SQLite schema: articles and published episodes."""

from __future__ import annotations

import re
import shutil
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    title TEXT,
    dek TEXT,
    published_at TEXT,
    homepage_rank INTEGER,
    discovered_on TEXT NOT NULL,
    text TEXT,
    word_count INTEGER,
    content_hash TEXT,
    fetch_status TEXT NOT NULL DEFAULT 'pending',  -- pending|ok|paywalled|challenge|error
    fetched_at TEXT,
    fetch_error TEXT,
    used_in TEXT          -- episode slug that covered this article
);
CREATE INDEX IF NOT EXISTS idx_articles_day ON articles(discovered_on);

CREATE TABLE IF NOT EXISTS episodes (
    run_date TEXT PRIMARY KEY,   -- episode slug: YYYY-MM-DD, or YYYY-MM-DD-2 for extras, -wsj for WSJ
    title TEXT,
    notes TEXT,
    bytes INTEGER,
    published_at TEXT
);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    return conn


def purge_old_text(conn: sqlite3.Connection, keep_days: int = 14) -> int:
    """Delete article bodies older than keep_days; keep metadata for dedupe."""
    cur = conn.execute(
        "UPDATE articles SET text = NULL WHERE text IS NOT NULL AND discovered_on < date('now', ?)",
        (f"-{keep_days} days",),
    )
    conn.commit()
    return cur.rowcount


_DAY_DIR = re.compile(r"^(\d{4}-\d{2}-\d{2})(-wsj)?(-\d+)?$")


def purge_old_dirs(data_dir: Path, keep_days: int = 14, today: date | None = None) -> int:
    """Remove data/<YYYY-MM-DD[-wsj][-N]>/ folders older than keep_days.

    They hold saved logged-in pages (html/), scripts and MP3s; the published copies live in
    S3. Only folders named like a date are touched.
    """
    cutoff = (today or date.today()) - timedelta(days=keep_days)
    removed = 0
    for d in data_dir.iterdir() if data_dir.exists() else []:
        m = _DAY_DIR.match(d.name)
        if d.is_dir() and m and date.fromisoformat(m[1]) < cutoff:
            shutil.rmtree(d)
            removed += 1
    return removed
