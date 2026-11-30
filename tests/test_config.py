import pytest

from podcast import config, secrets


def test_bucket_comes_from_env_and_derives_the_public_url(monkeypatch):
    monkeypatch.setenv("PODCAST_BUCKET", "my-bucket")
    cfg = config.load()
    assert cfg.publish.bucket == "my-bucket"
    assert cfg.publish.base_url == "https://my-bucket.s3.ap-northeast-1.amazonaws.com"


def test_bucket_defaults_to_empty_without_env(monkeypatch):
    monkeypatch.delenv("PODCAST_BUCKET", raising=False)
    assert config.load().publish.bucket == ""


def test_config_local_yaml_overrides_nested_values(tmp_path):
    (tmp_path / "config.yaml").write_text(
        "sources: {a: {homepage: h}}\nelevenlabs: {voices: {}}\npublish: {title: x}\n"
    )
    (tmp_path / "config.local.yaml").write_text("publish: {bucket: b, keep_episodes: 3}\n")
    cfg = config.load(tmp_path / "config.yaml")
    assert (cfg.publish.title, cfg.publish.bucket, cfg.publish.keep_episodes) == ("x", "b", 3)


def test_secrets_prefer_env_over_ssm(monkeypatch):
    secrets.get.cache_clear()
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env")
    monkeypatch.setenv("FEED_TOKEN", "tok")
    assert secrets.get("/podcast/openrouter_key") == "from-env"
    assert secrets.get("/podcast/feed_token") == "tok"
    secrets.get.cache_clear()


def test_secrets_fall_back_to_ssm(monkeypatch):
    import sys
    import types

    secrets.get.cache_clear()
    monkeypatch.delenv("HEALTHCHECK_URL", raising=False)
    calls = []

    class _Ssm:
        def get_parameter(self, Name, WithDecryption):
            calls.append((Name, WithDecryption))
            return {"Parameter": {"Value": "from-ssm"}}

    fake = types.SimpleNamespace(client=lambda service, region_name: _Ssm())
    monkeypatch.setitem(sys.modules, "boto3", fake)
    assert secrets.get("/podcast/healthcheck_url", "eu-west-1") == "from-ssm"
    assert calls == [("/podcast/healthcheck_url", True)]
    secrets.get.cache_clear()


def test_publish_without_bucket_fails_clearly(monkeypatch):
    from podcast import publish

    monkeypatch.delenv("PODCAST_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="PODCAST_BUCKET"):
        publish.publish(config.load(), None, "2026-12-07", b"x", "t", "n", "tok")
