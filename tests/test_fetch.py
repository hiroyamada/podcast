from datetime import date
from pathlib import Path

from podcast import config, db
from podcast.fetch import fetch_articles, select_for_fetch
from podcast.fetch.extract import extract
from podcast.fetch.homepage import is_article_url, normalize_url, rank_links, save_ranks
from podcast.fetch.paywall import classify

FX = Path(__file__).parent / "fixtures"


def test_extract_full_article():
    ex = extract((FX / "article_full.html").read_text())
    assert ex.word_count > 300
    assert "footer" not in ex.text


def test_classify():
    full = (FX / "article_full.html").read_text()
    assert classify("economist", full, extract(full).word_count) == "ok"
    wall = (FX / "article_paywalled.html").read_text()
    assert classify("economist", wall, extract(wall).word_count) == "paywalled"
    chal = (FX / "challenge.html").read_text()
    assert classify("wsj", chal, 0) == "challenge"


D = date(2026, 11, 30)


def _econ(n):
    return [f"https://www.economist.com/a/2026/11/30/s-{i}" for i in range(n)]


def test_select_takes_top_unused_and_skips_failed(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    save_ranks(conn, "economist", _econ(6), D)
    conn.execute("UPDATE articles SET fetch_status='error' WHERE url LIKE '%s-0'")
    conn.execute("UPDATE articles SET fetch_status='ok' WHERE url LIKE '%s-1'")
    conn.execute("UPDATE articles SET used_in='2026-11-29' WHERE url LIKE '%s-2'")
    rows = select_for_fetch(conn, D, 3)  # top 3 still usable: s-1 (fetched), s-3, s-4
    assert [r["url"][-3:] for r in rows] == ["s-3", "s-4"]


def test_save_ranks_moves_story_to_todays_rank(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    save_ranks(conn, "economist", _econ(3), date(2026, 11, 29))
    conn.execute("UPDATE articles SET fetch_status='ok', text='body'")
    save_ranks(conn, "economist", _econ(3)[::-1], D)
    rows = conn.execute(
        "SELECT url, homepage_rank, discovered_on, text FROM articles ORDER BY homepage_rank"
    ).fetchall()
    assert [r["url"][-3:] for r in rows] == ["s-2", "s-1", "s-0"]
    assert {r["discovered_on"] for r in rows} == {"2026-11-30"} and rows[0]["text"] == "body"


class FakePage:
    def __init__(self, pages):
        self.pages, self.url = pages, None
        self.mouse = self

    def goto(self, url, **_):
        self.url = url

    def wait_for_timeout(self, _):
        pass

    def wheel(self, *_):
        pass

    def title(self):
        return "Article"

    def content(self):
        return self.pages[self.url]


class FakeCtx:
    def __init__(self, page):
        self.pages = [page]


def test_fetch_stops_site_on_paywall(tmp_path):
    cfg = config.load()
    conn = db.connect(tmp_path / "t.db")
    save_ranks(conn, "economist", _econ(5), D)
    rows = select_for_fetch(conn, D, 10)
    full = (FX / "article_full.html").read_text()
    pages = {r["url"]: full for r in rows}
    pages[rows[1]["url"]] = (FX / "article_paywalled.html").read_text()
    stats = fetch_articles(
        cfg, conn, FakeCtx(FakePage(pages)), rows, tmp_path / "html", sleep=lambda _: None
    )
    assert stats["economist"] == {"ok": 1, "paywalled": 1, "skipped": 3}
    assert list((tmp_path / "html").glob("economist-*-paywalled.html"))
    status = dict(conn.execute("SELECT fetch_status, count(*) FROM articles GROUP BY 1"))
    assert status == {"ok": 1, "paywalled": 1, "pending": 3}  # skipped ones stay pending
    title = conn.execute("SELECT title FROM articles WHERE fetch_status='ok'").fetchone()[0]
    assert title == "Rates on hold"  # taken from the page


def test_paywall_word_in_scripts_is_not_a_paywall():
    # Real case: a complete 500-word Economist article whose JS/CSS mention "paywall".
    body = "".join(
        f"<p>Commoners graze pigs in the forest, sentence {i} of the piece.</p>" for i in range(50)
    )
    html = (
        f"<html><head><style>.advert--regwall{{margin:0}}</style></head><body><main>"
        f"<article>{body}<p>Connoisseurs find it delicious. \u25a0</p></article></main>"
        "<script>// apple_pay_express_paywalls</script></body></html>"
    )
    ex = extract(html)
    assert 300 < ex.word_count < 600
    assert classify("economist", html, ex.word_count, 300, ex.text) == "ok"
    assert classify("economist", html, ex.word_count, 300) == "ok"  # even without end mark


def test_hidden_recaptcha_iframe_is_not_a_bot_check():
    # Real case 2026-12-01: short newsletter teaser with a hidden Google reCAPTCHA iframe.
    html = (
        "<html><head><title>My account</title></head><body><main><p>"
        + "word " * 290
        + '</p></main><iframe src="https://www.google.com/recaptcha/api2/aframe" '
        'style="display: none;"></iframe></body></html>'
    )
    assert classify("economist", html, 290) != "challenge"
    datadome = (
        '<html><body><iframe src="https://geo.captcha-delivery.com/captcha/?x=1">'
        "</iframe></body></html>"
    )
    assert classify("economist", datadome, 0) == "challenge"


def test_select_for_fetch_skips_newsletters(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    save_ranks(
        conn,
        "economist",
        [
            "https://www.economist.com/business/2026/11/30/bartleby-newsletter-your-best-manager",
            "https://www.economist.com/europe/2026/11/30/spain-votes",
        ],
        D,
    )
    assert [r["url"][-11:] for r in select_for_fetch(conn, D, 10)] == ["spain-votes"]


def test_normalize_url():
    assert (
        normalize_url("https://WWW.wsj.com/world/x-abc?mod=rss#top")
        == "https://www.wsj.com/world/x-abc"
    )


def test_article_url_heuristics():
    assert is_article_url(
        "economist", "https://www.economist.com/asia/2026/11/29/taiwans-ruling-party"
    )
    assert not is_article_url("economist", "https://www.economist.com/asia")
    assert not is_article_url("economist", "http://www.economist.com/asia/2026/11/29/a-story")
    assert not is_article_url("economist", "https://evil.example/asia/2026/11/29/x")
    assert is_article_url("wsj", "https://www.wsj.com/world/china/xi-jinping-purges-c6c7bd6d")
    assert not is_article_url("wsj", "https://www.wsj.com/video/series/foo-bar")
    assert not is_article_url("wsj", "https://www.barrons.com/articles/foo-bar")


def test_rank_links():
    hrefs = [
        "https://www.wsj.com/",
        "https://www.wsj.com/world/china/xi-jinping-purges-china-government-c6c7bd6d?mod=hp_lead_pos1",
        "https://www.wsj.com/world/china/xi-jinping-purges-china-government-c6c7bd6d",
        "file:///home/podcast/podcast/config.yaml",
        "https://www.wsj.com/finance/other-story-abc123",
    ]
    assert rank_links("wsj", hrefs, 15, D) == [
        "https://www.wsj.com/world/china/xi-jinping-purges-china-government-c6c7bd6d",
        "https://www.wsj.com/finance/other-story-abc123",
    ]


def test_rank_links_skips_podcasts_briefs_and_old_pieces():
    e = "https://www.economist.com"
    hrefs = [
        f"{e}/podcasts/2026/11/30/reign-in-spain",
        f"{e}/the-world-in-brief/2026/11/30/ac2d38c6-b0cc",
        f"{e}/finance-and-economics/2026/11/10/for-boomers-boom-times-are-over",
        f"{e}/international/2026/11/25/the-rich-worlds-sexual-recession",
        f"{e}/europe/2026/11/30/spain-votes",
    ]
    assert rank_links("economist", hrefs, 15, D) == hrefs[3:]


def test_select_for_fetch_filters_by_source(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    save_ranks(conn, "economist", _econ(3), D)
    save_ranks(conn, "wsj", [f"https://www.wsj.com/world/w{i}-abc" for i in range(2)], D)
    assert [r["source"] for r in select_for_fetch(conn, D, 10, "wsj")] == ["wsj", "wsj"]
    assert {r["source"] for r in select_for_fetch(conn, D, 10, "economist")} == {"economist"}
    assert len(select_for_fetch(conn, D, 10)) == 5
