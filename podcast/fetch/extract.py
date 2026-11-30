"""Rendered HTML -> clean article text plus title, subtitle and date from the page."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import trafilatura


@dataclass
class Extracted:
    text: str
    word_count: int
    content_hash: str
    title: str = ""
    dek: str = ""
    published_at: str | None = None


def extract(html: str, url: str | None = None) -> Extracted:
    text = (
        trafilatura.extract(
            html, url=url, include_comments=False, include_tables=False, favor_precision=True
        )
        or ""
    )
    meta = trafilatura.extract_metadata(html, default_url=url)
    words = len(text.split())
    return Extracted(
        text,
        words,
        hashlib.sha256(text.encode()).hexdigest()[:16],
        title=(meta and meta.title) or "",
        dek=(meta and meta.description) or "",
        published_at=meta and meta.date,
    )
