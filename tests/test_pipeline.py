from datetime import date
from pathlib import Path

from podcast import db
from podcast.elevenlabs import chunks
from podcast.fetch.homepage import save_ranks
from podcast.publish import feed_xml
from podcast.script import (
    articles_of,
    build_prompt,
    check,
    mark_used,
    parse,
    top_articles,
)


def test_parse_script_lines():
    text = "男：おはようございます。\n\n女: 以下のニュースです。\n（BGM）\n男：では次です。"
    assert parse(text) == [
        ("男", "おはようございます。"),
        ("女", "以下のニュースです。"),
        ("男", "では次です。"),
    ]


D = date(2026, 11, 30)


def _fetched(conn, n, day=D):
    save_ranks(
        conn, "economist", [f"https://www.economist.com/x/2026/11/30/s{i}" for i in range(n)], day
    )
    conn.execute(
        "UPDATE articles SET fetch_status='ok', text='body', title='t' || "
        "(homepage_rank - 1) WHERE discovered_on = ?",
        (day.isoformat(),),
    )


def test_top_articles_in_homepage_order_for_that_day(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 3, date(2026, 11, 29))
    _fetched(conn, 7)
    arts = top_articles(conn, D, 5)
    assert [a["title"] for a in arts] == ["t0", "t1", "t2", "t3", "t4"]
    prompt = build_prompt(arts)
    assert "--- 記事1 ---" in prompt and "Title: t0" in prompt and "【出力形式】" in prompt


def test_feed_xml_is_private_and_lists_episodes(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    conn.execute(
        "INSERT INTO episodes VALUES ('2026-11-30','t','n & m',123,'2026-11-30T20:00:00+00:00')"
    )
    xml = feed_xml("朝", "https://x/tok", conn.execute("SELECT * FROM episodes").fetchall())
    assert "<itunes:block>yes</itunes:block>" in xml
    assert 'url="https://x/tok/episodes/2026-11-30.mp3" length="123"' in xml
    assert "n &amp; m" in xml


def test_top_articles_skips_ones_used_by_other_episodes(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 8)
    first = top_articles(conn, D, 5, "2026-11-30")
    mark_used(conn, "2026-11-30", first)
    second = top_articles(conn, D, 5, "2026-11-30-2")
    assert {a["title"] for a in second} == {"t5", "t6", "t7"}
    again = top_articles(conn, D, 5, "2026-11-30")  # re-running keeps its own articles
    assert [a["title"] for a in again] == [a["title"] for a in first]


def test_top_articles_skips_newsletters(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 2)
    conn.execute("UPDATE articles SET title='Plot Twist newsletter: Books' WHERE title='t0'")
    assert [a["title"] for a in top_articles(conn, D, 5)] == ["t1"]


class _Page:
    """Fake page: first load shows a bot check with no links, second load the real homepage."""

    def __init__(self, loads):
        self.loads, self.n = loads, 0

    def goto(self, *_a, **_k):
        self.n += 1

    def wait_for_timeout(self, _):
        pass

    def title(self):
        return self.loads[min(self.n, len(self.loads)) - 1][0]

    def evaluate(self, _):
        return self.loads[min(self.n, len(self.loads)) - 1][1]

    def content(self):
        return "<html>check</html>"

    def screenshot(self, path):
        Path(path).write_bytes(b"png")


def test_homepage_retries_then_saves_page(tmp_path):
    from podcast.fetch.homepage import homepage_ranks

    story = "https://www.economist.com/europe/2026/11/29/spain-votes"
    ok = homepage_ranks(
        _Page([("Just a moment...", []), ("The Economist", [story])]),
        "economist",
        "https://www.economist.com",
        15,
        tmp_path,
        today=D,
    )
    assert ok == [story]
    bad = homepage_ranks(
        _Page([("Access denied", []), ("Access denied", [])]),
        "economist",
        "https://www.economist.com",
        15,
        tmp_path,
    )
    assert bad == [] and (tmp_path / "homepage-economist.html").exists()


def test_purge_old_dirs_only_touches_old_date_folders(tmp_path):
    from podcast.db import purge_old_dirs

    for name in (
        "2026-11-01",
        "2026-11-01-2",
        "2026-11-01-wsj",
        "2026-11-01-wsj-2",
        "2026-11-25",
        "2026-11-25-wsj",
        "spike",
        "notes-2026-11-01",
        "2026-11-01-foo",
    ):
        (tmp_path / name).mkdir()
    (tmp_path / "podcast.db").write_text("x")
    assert purge_old_dirs(tmp_path, 14, today=date(2026, 11, 30)) == 4
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "2026-11-01-foo",
        "2026-11-25",
        "2026-11-25-wsj",
        "notes-2026-11-01",
        "podcast.db",
        "spike",
    ]


def test_check_rejects_broken_scripts():
    from podcast.script import check

    good = [("男", "あ" * 40), ("女", "い" * 40)] * 15
    assert check(good) is None
    assert "lines" in check(good[:4])
    assert "one speaker" in check([("男", "あ" * 40)] * 30)
    assert "characters" in check([("男", "あ" * 400), ("女", "い" * 400)] * 15)


def test_dialogue_retries_server_errors_not_client_errors(monkeypatch):
    import httpx
    import pytest

    from podcast import elevenlabs

    codes = iter([503, 200])
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(next(codes), content=b"mp3"))
    assert elevenlabs.dialogue("k", [("男", "x")], {"男": "v"}, sleep=lambda _: None) == b"mp3"

    calls = []
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: calls.append(1) or httpx.Response(400, text="bad")
    )
    with pytest.raises(RuntimeError, match="400"):
        elevenlabs.dialogue("k", [("男", "x")], {"男": "v"}, sleep=lambda _: None)
    assert len(calls) == 1


def test_prompt_and_check_scale_with_length(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 10)
    prompt = build_prompt(top_articles(conn, D, 10), minutes=15)
    assert "15分間" in prompt and "今日の10本" in prompt and "{" not in prompt.split("---")[0]
    lines = [("男", "あ" * 100), ("女", "い" * 100)] * 50  # 100 lines, 10,000 chars
    assert check(lines, 15) is None
    assert "characters" in check(lines, 5)


def test_long_scripts_are_split_into_whole_lines():
    lines = [("男", "あ" * 1000), ("女", "い" * 1500), ("男", "う" * 800), ("女", "え" * 10)]
    assert [len(c) for c in chunks(lines, 3000)] == [2, 2]
    assert [x for c in chunks(lines, 3000) for x in c] == lines


def test_articles_of_an_episode_for_a_remake(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 8)
    mark_used(conn, "2026-11-30-2", top_articles(conn, D, 3, "2026-11-30-2"))
    assert [a["title"] for a in articles_of(conn, "2026-11-30-2")] == ["t0", "t1", "t2"]


def _wsj_fetched(conn, n, day=D):
    save_ranks(conn, "wsj", [f"https://www.wsj.com/world/w{i}-abc" for i in range(n)], day)
    conn.execute(
        "UPDATE articles SET fetch_status='ok', text='body', title='w' || "
        "(homepage_rank - 1) WHERE source = 'wsj' AND discovered_on = ?",
        (day.isoformat(),),
    )


def test_top_articles_filters_by_source(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 3)
    _wsj_fetched(conn, 2)
    assert [a["title"] for a in top_articles(conn, D, 5, source="wsj")] == ["w0", "w1"]
    assert [a["title"] for a in top_articles(conn, D, 5, source="economist")] == ["t0", "t1", "t2"]
    assert len(top_articles(conn, D, 10)) == 5  # no source: every source
    mark_used(conn, "2026-11-30-wsj", top_articles(conn, D, 5, "2026-11-30-wsj", "wsj"))
    assert len(top_articles(conn, D, 5, "2026-11-30", "economist")) == 3  # untouched
    assert top_articles(conn, D, 5, "2026-11-30-wsj-2", "wsj") == []


def test_prompt_names_the_source(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    _fetched(conn, 1)
    assert "以下のThe Economistの記事" in build_prompt(top_articles(conn, D, 1))
    prompt = build_prompt(top_articles(conn, D, 1), source="The Wall Street Journal")
    assert "以下のThe Wall Street Journalの記事" in prompt and "{source}" not in prompt


def test_default_episode_slug_depends_on_source():
    from podcast.cli import _ep

    assert _ep(D, None, "economist") == "2026-11-30"
    assert _ep(D, None, "wsj") == "2026-11-30-wsj"
    assert _ep(D, "2026-11-30-wsj-2", "wsj") == "2026-11-30-wsj-2"


def test_episode_title_with_label_and_extra_number():
    from podcast.publish import episode_title

    assert (
        episode_title("エコノミスト", D, "2026-11-30", "2026-11-30")
        == "2026年11月30日のエコノミスト"
    )
    assert (
        episode_title("エコノミスト", D, "2026-11-30-2", "2026-11-30")
        == "2026年11月30日のエコノミスト（2）"
    )
    assert episode_title("WSJ", D, "2026-11-30-wsj", "2026-11-30-wsj") == "2026年11月30日のWSJ"
    assert (
        episode_title("WSJ", D, "2026-11-30-wsj-2", "2026-11-30-wsj") == "2026年11月30日のWSJ（2）"
    )


def test_source_name_and_label_default_to_the_key():
    from podcast.config import Config

    cfg = Config.model_validate(
        {
            "sources": {
                "a": {"homepage": "h"},
                "b": {"homepage": "h", "name": "B Times", "label": "B"},
            },
            "elevenlabs": {"voices": {}},
            "publish": {"bucket": "b", "base_url": "u"},
        }
    )
    assert (cfg.sources["a"].name, cfg.sources["a"].label) == ("a", "a")
    assert (cfg.sources["b"].name, cfg.sources["b"].label) == ("B Times", "B")
    assert cfg.publish.keep_episodes == 28 and cfg.publish.title == "朝のニュース"
