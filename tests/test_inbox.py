import json
from datetime import date

from podcast import db
from podcast.fetch.inbox import import_articles, wait_for_file
from podcast.script import top_articles

D = date(2026, 12, 7)


def _item(rank, slug="a-1", **kw):
    return {
        "rank": rank,
        "url": f"https://www.wsj.com/world/{slug}?mod=hp",
        "title": f"T{rank}",
        "dek": "d",
        "text": "word " * 5,
        **kw,
    }


def _write(tmp_path, items):
    p = tmp_path / "2026-12-07.json"
    p.write_text(json.dumps(items))
    return p


def test_import_makes_articles_usable_in_rank_order(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    p = _write(
        tmp_path,
        [
            _item(2, "b-2"),
            _item(1, "a-1"),
            {"rank": 3, "url": "https://www.wsj.com/video/x-y", "title": "v", "text": "t"},
            {"rank": 4, "url": "https://evil.example/world/a-b", "title": "e", "text": "t"},
        ],
    )
    assert import_articles(conn, "wsj", p, D) == 2
    arts = top_articles(conn, D, 5, source="wsj")
    assert [a["title"] for a in arts] == ["T1", "T2"]
    assert arts[0]["url"] == "https://www.wsj.com/world/a-1"  # query string dropped
    row = conn.execute("SELECT * FROM articles WHERE title='T1'").fetchone()
    assert row["fetch_status"] == "ok" and row["word_count"] == 5 and row["source"] == "wsj"


def test_import_keeps_text_and_used_in_of_used_articles(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    p = _write(tmp_path, [_item(1)])
    import_articles(conn, "wsj", p, D)
    conn.execute("UPDATE articles SET used_in='2026-12-07-wsj', text='old', title='old'")
    p.write_text(json.dumps([_item(5, text="new body")]))
    import_articles(conn, "wsj", p, D)
    row = conn.execute("SELECT * FROM articles").fetchone()
    assert (row["text"], row["title"], row["used_in"], row["homepage_rank"]) == (
        "old",
        "old",
        "2026-12-07-wsj",
        5,
    )


def test_wait_for_file_polls_then_gives_up(tmp_path):
    p = tmp_path / "f.json"
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        if len(sleeps) == 2:
            p.write_text("[]")

    assert wait_for_file(p, 100, 30, sleep) and sleeps == [30, 30]
    q = tmp_path / "none.json"
    sleeps.clear()
    assert not wait_for_file(q, 90, 30, lambda s: sleeps.append(s)) and sleeps == [30, 30, 30]
