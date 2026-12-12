"""Read the WSJ "What's News" email issues from the box's Gmail account (read-only IMAP).

Each issue becomes one article row: the whole digest, to be boiled down by the script prompt.
Nothing is ever changed in the mailbox: the folder is opened read-only and bodies are fetched
with BODY.PEEK, so mails stay unread.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from podcast.config import NewsletterCfg

log = logging.getLogger(__name__)

TOKYO = ZoneInfo("Asia/Tokyo")
WINDOW = timedelta(hours=20)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
IGNORED_SUBJECTS = ("action required", "welcome")


@dataclass
class Issue:
    key: str  # url of the article row: "mail:<id>"
    subject: str
    received: datetime
    text: str


def _header(msg: Message, name: str) -> str:
    return str(make_header(decode_header(msg.get(name, "")))).strip()


def _norm(s: str) -> str:
    return s.replace("’", "'").casefold()


def wanted(msg: Message, ncfg: NewsletterCfg) -> bool:
    """A real issue: from the sender, display name has name_contains, not an account mail."""
    name, addr = parseaddr(_header(msg, "From"))
    if addr.lower() != ncfg.sender.lower() or _norm(ncfg.name_contains) not in _norm(name):
        return False
    return not _norm(_header(msg, "Subject")).startswith(IGNORED_SUBJECTS)


_BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in _BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


# From the first of these lines on, it is footer.
FOOTER = re.compile(
    r"unsubscribe|privacy (notice|policy)|this email was sent to|manage (your )?(email )?"
    r"(preferences|subscriptions)|cookie notice|copyright|all rights reserved|"
    r"dow jones & company|view (this email )?in (your )?browser",
    re.IGNORECASE,
)
AD = re.compile(r"^\W*(sponsored|advertisement|advertise with us|partner content)\b", re.IGNORECASE)
EMAIL_ADDR = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def html_to_text(html: str) -> str:
    """Plain text of an issue: paragraphs kept, ads and the footer dropped, no addresses."""
    p = _Text()
    p.feed(html)
    lines = [re.sub(r"[ \t\u00a0\u200b\u034f]+", " ", ln).strip() for ln in "".join(p.out).splitlines()]
    lines = [ln for ln in lines if ln]
    # The footer starts at the first footer-looking line in the second half. Ones near the top
    # ("Is this email difficult to read? View in browser") are only dropped themselves.
    half = len(lines) // 2
    end = next((i for i, ln in enumerate(lines) if i >= half and FOOTER.search(ln)), len(lines))
    out = [EMAIL_ADDR.sub("", ln) for ln in lines[:end]
           if not FOOTER.search(ln) and not AD.match(ln)]
    return "\n".join(out)


def _body(msg: Message) -> str:
    html = plain = ""
    for part in msg.walk():
        ctype = part.get_content_type()
        if ctype not in ("text/html", "text/plain") or part.get_filename():
            continue
        payload = part.get_payload(decode=True) or b""
        text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        if ctype == "text/html":
            html += text
        else:
            plain += text
    return html_to_text(html) if html else html_to_text(f"<pre>{plain}</pre>")


def _key(msg: Message) -> str:
    # Hashed: unique, no odd characters, and never the substring "newsletter" (which the
    # article filters skip) or anything address-like from the Message-ID.
    mid = msg.get("Message-ID") or f"{msg.get('Date')}|{msg.get('Subject')}"
    return "mail:" + hashlib.sha256(mid.strip().encode()).hexdigest()[:24]


def _search(ncfg: NewsletterCfg, user: str, password: str, now: datetime, factory) -> list[Issue]:
    since = (now - timedelta(days=1)).date()
    imap = factory("imap.gmail.com")
    try:
        imap.login(user, password.replace(" ", ""))
        imap.select('"[Gmail]/All Mail"', readonly=True)
        _, data = imap.search(
            None, "FROM", f'"{ncfg.sender}"', "SINCE", f"{since.day:02d}-{MONTHS[since.month - 1]}-{since.year}"
        )
        issues = []
        for num in (data[0] or b"").split():
            _, parts = imap.fetch(num, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            msg = email.message_from_bytes(raw)
            try:
                received = parsedate_to_datetime(msg["Date"]).astimezone(TOKYO)
            except (TypeError, ValueError):
                continue
            if not wanted(msg, ncfg) or not now - WINDOW <= received <= now:
                continue
            text = _body(msg)
            if text:
                issues.append(Issue(_key(msg), _header(msg, "Subject"), received, text))
        return sorted(issues, key=lambda i: i.received)
    finally:
        try:
            imap.logout()
        except Exception as e:  # noqa: BLE001
            log.debug("IMAP logout failed: %s", e)


def find_issues(
    ncfg: NewsletterCfg,
    user: str,
    password: str,
    *,
    wait_s: float = 30 * 60,
    poll_s: float = 120,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now(TOKYO),
    factory: Callable[[str], imaplib.IMAP4] = imaplib.IMAP4_SSL,
) -> list[Issue]:
    """Issues received in the last 20 hours; if none yet, check every poll_s for wait_s."""
    waited = 0.0
    while True:
        issues = _search(ncfg, user, password, now(), factory)
        if issues or waited >= wait_s:
            return issues
        log.info("no What's News issue yet; checking again in %d s", poll_s)
        sleep(poll_s)
        waited += poll_s


def import_issues(conn: sqlite3.Connection, source: str, issues: list[Issue], day: date) -> int:
    """One article row per issue, ranked by arrival. Issues imported before are left alone."""
    n = 0
    for rank, i in enumerate(issues, 1):
        cur = conn.execute(
            """INSERT OR IGNORE INTO articles
                 (source, url, title, dek, text, word_count, fetch_status, fetched_at,
                  homepage_rank, discovered_on)
               VALUES (?,?,?,?,?,?, 'ok', ?, ?, ?)""",
            (
                source,
                i.key,
                i.subject,
                "WSJ What's News",
                i.text,
                len(i.text.split()),
                i.received.isoformat(),
                rank,
                day.isoformat(),
            ),
        )
        n += cur.rowcount
    conn.commit()
    return n
