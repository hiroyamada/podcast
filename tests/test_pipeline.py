from datetime import date
from pathlib import Path

D = date(2026, 11, 30)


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
