import importlib.util
from datetime import date, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from typing import ClassVar

from podcast import db
from podcast.config import NewsletterCfg
from podcast.fetch import newsletter
from podcast.fetch.newsletter import TOKYO, find_issues, html_to_text, import_issues, wanted
from podcast.publish import show_notes
from podcast.script import build_prompt, top_articles

NCFG = NewsletterCfg(sender="access@interactive.wsj.com", name_contains="What's News")
NOW = datetime(2026, 12, 8, 8, 0, tzinfo=TOKYO)
D = date(2026, 12, 8)
HTML = (
    "<html><head><style>p{}</style></head><body><p>Stocks rose &amp; bonds fell.</p>"
    "<div>Sponsored</div><p>Fed holds rates.</p>"
    "<p>This email was sent to me@example.com</p><p>Fed ignored.</p></body></html>"
)


def _mail(subject="What's News: Tuesday", at=NOW - timedelta(minutes=20), name="WSJ What’s News",
          addr="access@interactive.wsj.com", mid="<abc@x>", html=HTML) -> bytes:
    m = EmailMessage()
    m["From"] = f'"{name}" <{addr}>'
    m["Subject"] = subject
    m["Date"] = at.strftime("%a, %d %b %Y %H:%M:%S %z")
    m["Message-ID"] = mid
    m.set_content("x")
    m.clear_content()
    m.set_content(html, subtype="html")
    return m.as_bytes()


class FakeIMAP:
    """Stands in for imaplib.IMAP4_SSL; `boxes` is a list of mail-lists, one per connection."""

    calls: ClassVar[list] = []

    def __init__(self, boxes):
        self.boxes = boxes

    def __call__(self, host):
        self.host = host
        self.mails = self.boxes.pop(0) if len(self.boxes) > 1 else self.boxes[0]
        return self

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def select(self, folder, readonly=False):
        self.calls.append(("select", folder, readonly))

    def search(self, *args):
        self.calls.append(("search", args))
        return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.mails)))]

    def fetch(self, num, what):
        self.calls.append(("fetch", what))
        return "OK", [(b"1 (BODY[] {1}", self.mails[int(num) - 1]), b")"]

    def logout(self):
        self.calls.append(("logout",))


def _find(boxes, sleeps=None, **kw):
    FakeIMAP.calls = []
    sleeps = sleeps if sleeps is not None else []
    return find_issues(NCFG, "u@example.com", "ab cd ef", sleep=sleeps.append, now=lambda: NOW,
                       factory=FakeIMAP(boxes), **kw)


def test_selects_only_real_recent_issues_read_only():
    mails = [
        _mail(mid="<1>"),
        _mail(subject="Action Required: confirm", mid="<2>"),
        _mail(subject="Welcome to What's News", mid="<3>"),
        _mail(name="WSJ Alerts", mid="<4>"),
        _mail(addr="other@example.com", mid="<5>"),
        _mail(at=NOW - timedelta(hours=21), mid="<6>"),
        _mail(at=NOW - timedelta(hours=19), subject="What's News: earlier", mid="<7>"),
    ]
    issues = _find([mails])
    assert [i.subject for i in issues] == ["What's News: earlier", "What's News: Tuesday"]
    calls = FakeIMAP.calls
    assert ("login", "u@example.com", "abcdef") in calls
    assert ("select", '"[Gmail]/All Mail"', True) in calls
    assert all(c[1] == "(BODY.PEEK[])" for c in calls if c[0] == "fetch")
    assert ("search", (None, "FROM", '"access@interactive.wsj.com"', "SINCE", "07-Dec-2026")) in calls
    assert calls[-1] == ("logout",)


def test_waits_for_the_issue_then_gives_up():
    sleeps = []
    assert len(_find([[], [], [_mail()]], sleeps)) == 1 and sleeps == [120, 120]
    sleeps.clear()
    assert _find([[]], sleeps) == [] and len(sleeps) == 15 and set(sleeps) == {120}


def test_html_to_text_drops_ads_footer_and_addresses():
    text = html_to_text(HTML)
    assert text == "Stocks rose & bonds fell.\nFed holds rates."
    assert "@" not in html_to_text("<p>Write to me@example.com today</p>")


def test_wanted_matches_curly_apostrophe_and_subject_prefixes():
    def m(**kw):
        return message_from_bytes(_mail(**kw))

    assert wanted(m(), NCFG)
    assert not wanted(m(subject="ACTION REQUIRED: x"), NCFG)


def test_import_is_idempotent_and_url_is_safe(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    issues = _find([[_mail(mid="<newsletter-1@x>")]])
    assert import_issues(conn, "wsj", issues, D) == 1
    assert import_issues(conn, "wsj", issues, D) == 0
    row = conn.execute("SELECT * FROM articles").fetchone()
    assert row["url"].startswith("mail:") and "newsletter" not in row["url"]
    assert (row["source"], row["fetch_status"], row["homepage_rank"], row["dek"]) == (
        "wsj", "ok", 1, "WSJ What's News")
    assert "@" not in row["text"]
    assert [a["title"] for a in top_articles(conn, D, 5, source="wsj")] == ["What's News: Tuesday"]


def test_digest_prompt_fills_placeholders(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    import_issues(conn, "wsj", _find([[_mail()]]), D)
    arts = top_articles(conn, D, 5, source="wsj")
    p = build_prompt(arts, 7, "The Wall Street Journal", "prompt_ja_digest.md", 5)
    head = p.split("--- 記事1 ---")[0]
    assert "7分間" in head and "5本" in head and "The Wall Street Journal" in head
    assert "{" not in head and "Fed holds rates." in p
    assert "1本" not in head


def test_show_notes_for_mail_urls():
    notes = show_notes([{"title": "A", "url": "https://x/y"}, {"title": "What's News", "url": "mail:abc"}])
    assert notes == "A — https://x/y\nWhat's News"


def test_trigger_body_with_and_without_source():
    spec = importlib.util.spec_from_file_location(
        "trigger", Path(__file__).parent.parent / "deploy" / "trigger.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.dispatch_body({}) == {"ref": "main"}
    assert mod.dispatch_body({"TRIGGER_SOURCE": "wsj"}) == {
        "ref": "main", "inputs": {"source": "wsj"}}


def test_module_exports():
    assert newsletter.WINDOW == timedelta(hours=20)


def test_view_in_browser_header_does_not_cut_the_issue():
    from podcast.fetch.newsletter import html_to_text

    body = "".join(f"<p>Story {i} has some words in it.</p>" for i in range(10))
    html = ("<p>Is this email difficult to read? View in browser</p>" + body
            + "<p>Unsubscribe</p><p>Privacy Policy</p><p>Copyright 2026 Dow Jones</p>")
    text = html_to_text(html)
    assert "Story 0" in text and "Story 9" in text
    assert "View in browser" not in text and "Unsubscribe" not in text and "Copyright" not in text
