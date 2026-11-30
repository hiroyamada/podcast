"""Classify a fetched page: ok, paywalled (session dead), or bot challenge.

Markers are heuristics; the fetch stage saves the HTML of every non-ok page under
data/<date>/html/ so they can be tuned against reality.
"""

from __future__ import annotations

import re
from typing import Literal

Status = Literal["ok", "paywalled", "challenge"]

PAYWALL_MARKERS = {
    "wsj": [
        "continue reading your article with a wsj subscription",
        "subscribe now",
        "wsj-snippet",
        "already a subscriber? sign in",
    ],
    "economist": [
        "subscribe to unlock",
        "this article is for subscribers only",
        "to continue reading this article",
    ],
}

# Specific to real bot-check pages. Not plain "captcha": normal pages embed hidden Google
# reCAPTCHA iframes for sign-up/login widgets (2026-12-01 false alarm on a newsletter page).
CHALLENGE_MARKERS = [
    "captcha-delivery.com",  # DataDome challenge iframe
    "px-captcha",  # PerimeterX
    "are you a robot",
    "verify you are human",
    "access is temporarily restricted",
    "unusual activity from your device",
]


_NON_VISIBLE = re.compile(r"<(script|style|noscript)\b.*?</\1>", re.DOTALL | re.IGNORECASE)

# The Economist ends every complete article with a black square.
END_MARKS = {"economist": "\u25a0"}


def visible_html(html: str) -> str:
    """Drop script/style blocks: their code mentions 'paywall' on every page."""
    return _NON_VISIBLE.sub(" ", html)


def classify(
    source: str, html: str, word_count: int, min_words: int = 300, text: str = ""
) -> Status:
    low = visible_html(html).lower()
    if word_count < min_words and any(m in low for m in CHALLENGE_MARKERS):
        return "challenge"
    if word_count < min_words:
        return "paywalled"
    # A long body can still be a teaser + wall; only trust markers near the visible end.
    end = END_MARKS.get(source)
    if end and text.rstrip().endswith(end):
        return "ok"
    tail = low[-60_000:]
    if word_count < min_words * 2 and any(m in tail for m in PAYWALL_MARKERS.get(source, [])):
        return "paywalled"
    return "ok"
