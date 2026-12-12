"""Load config.yaml (optionally overlaid by config.local.yaml)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator

ROOT = Path(__file__).resolve().parent.parent


class NewsletterCfg(BaseModel):
    """An email digest read from the box's Gmail account (secrets in SSM, never in the repo)."""

    user_param: str = "/podcast/gmail_user"
    password_param: str = "/podcast/gmail_app_password"
    sender: str
    name_contains: str


class SourceCfg(BaseModel):
    enabled: bool = True
    homepage: str = ""  # playwright fetcher only
    name: str = ""  # shown to the script model; default: the source key
    label: str = ""  # short label in episode titles; default: the source key
    fetcher: str = "playwright"  # playwright | newsletter (a daily email digest)
    newsletter: NewsletterCfg | None = None
    prompt: str = "prompt_ja.md"  # file in podcast/


class FetchCfg(BaseModel):
    homepage_top_n: int = 40
    max_articles: int = 8
    delay_seconds: tuple[float, float] = (15, 40)
    proxy: str | None = None
    min_words: int = 300
    timezone: str = "Asia/Tokyo"
    locale: str = "en-US"
    viewport: dict[str, int] = Field(default_factory=lambda: {"width": 1440, "height": 900})


class OpenRouterCfg(BaseModel):
    base_url: str = "https://openrouter.ai/api/v1"
    api_key_param: str = "/podcast/openrouter_key"


class ScriptCfg(BaseModel):
    model: str = "anthropic/claude-opus-5.5"
    articles: int = 5
    minutes: int = 5  # target episode length


class ElevenLabsCfg(BaseModel):
    api_key_param: str = "/podcast/elevenlabs_key"
    model: str = "eleven_v4"
    voices: dict[str, str]


class PublishCfg(BaseModel):
    bucket: str = ""  # S3 bucket for the feed and MP3s; env PODCAST_BUCKET overrides
    base_url: str = (
        ""  # public URL of the bucket; default: https://<bucket>.s3.<region>.amazonaws.com
    )
    token_param: str = "/podcast/feed_token"
    title: str = "朝のニュース"
    keep_episodes: int = 28


class AwsCfg(BaseModel):
    region: str = "ap-northeast-1"


class Config(BaseModel):
    data_dir: Path = Path("data")
    profile_dir: Path = Path("browser-profile")
    sources: dict[str, SourceCfg]
    fetch: FetchCfg = FetchCfg()
    openrouter: OpenRouterCfg = OpenRouterCfg()
    script: ScriptCfg = ScriptCfg()
    elevenlabs: ElevenLabsCfg
    publish: PublishCfg
    aws: AwsCfg = AwsCfg()
    healthcheck_param: str = "/podcast/healthcheck_url"  # env HEALTHCHECK_URL overrides

    @model_validator(mode="after")
    def _fill_defaults(self) -> Config:
        for key, s in self.sources.items():
            s.name, s.label = s.name or key, s.label or key
        self.publish.bucket = os.environ.get("PODCAST_BUCKET") or self.publish.bucket
        if self.publish.bucket and not self.publish.base_url:
            self.publish.base_url = (
                f"https://{self.publish.bucket}.s3.{self.aws.region}.amazonaws.com"
            )
        return self

    @property
    def enabled_sources(self) -> dict[str, SourceCfg]:
        return {k: v for k, v in self.sources.items() if v.enabled}

    def path(self, p: Path) -> Path:
        """Relative paths are under $PODCAST_HOME (on the box: /home/podcast/podcast, outside
        the CI checkout so data and the logged-in profile survive), else the repo root."""
        return p if p.is_absolute() else Path(os.environ.get("PODCAST_HOME", ROOT)) / p

    @property
    def data_path(self) -> Path:
        return self.path(self.data_dir)

    @property
    def profile_path(self) -> Path:
        return self.path(self.profile_dir)

    @property
    def db_path(self) -> Path:
        return self.data_path / "podcast.db"


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = (
            _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
        )
    return out


def load(path: Path | None = None) -> Config:
    path = path or ROOT / "config.yaml"
    raw = yaml.safe_load(path.read_text())
    local = path.with_name("config.local.yaml")
    if local.exists():
        raw = _deep_merge(raw, yaml.safe_load(local.read_text()) or {})
    return Config.model_validate(raw)
