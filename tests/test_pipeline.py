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
