from podcast import attempts


def test_numbering_and_latest(tmp_path):
    assert attempts.latest(tmp_path, "script", "txt") is None
    p1 = attempts.next_path(tmp_path, "script", "txt")
    assert p1.name == "script.1.txt"
    p1.write_text("a")
    p1.with_suffix(".json").write_text("[1]")
    # A rejected attempt takes a number but is never "latest".
    p2 = attempts.next_path(tmp_path, "script", "txt")
    attempts.rejected_path(p2).write_text("bad")
    assert attempts.rejected_path(p2).name == "script.2.rejected.txt"
    assert attempts.latest(tmp_path, "script", "txt") == p1
    p3 = attempts.next_path(tmp_path, "script", "txt")
    assert p3.name == "script.3.txt"
    p3.write_text("c")
    assert attempts.latest(tmp_path, "script", "txt") == p3
    # The sidecar belongs to its own attempt; without one, fall back to sources.json.
    assert attempts.sources_for(p1) == p1.with_suffix(".json")
    assert attempts.sources_for(p3) == tmp_path / "sources.json"
    # Episodes are numbered separately from scripts.
    assert attempts.next_path(tmp_path, "episode", "mp3").name == "episode.1.mp3"


def test_legacy_unnumbered_files(tmp_path):
    (tmp_path / "script.txt").write_text("old")
    (tmp_path / "episode.mp3").write_bytes(b"x")
    assert attempts.latest(tmp_path, "script", "txt") == tmp_path / "script.txt"
    assert attempts.latest(tmp_path, "episode", "mp3") == tmp_path / "episode.mp3"
    assert attempts.sources_for(tmp_path / "episode.mp3") == tmp_path / "sources.json"
    new = attempts.next_path(tmp_path, "script", "txt")
    assert new.name == "script.1.txt"
    new.write_text("new")
    assert attempts.latest(tmp_path, "script", "txt") == new
