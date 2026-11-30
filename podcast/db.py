"""SQLite schema: articles and published episodes."""

from __future__ import annotations

import sqlite3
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
