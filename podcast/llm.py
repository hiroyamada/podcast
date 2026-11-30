"""One OpenRouter chat call (OpenAI-compatible API)."""

from __future__ import annotations

from openai import OpenAI

from podcast import secrets
from podcast.config import Config


def complete(cfg: Config, prompt: str) -> tuple[str, dict]:
    key = secrets.get(cfg.openrouter.api_key_param, cfg.aws.region)
    client = OpenAI(
        base_url=cfg.openrouter.base_url, api_key=key, max_retries=4
    )  # backs off on 429/5xx/connection errors
    resp = client.chat.completions.create(
        model=cfg.script.model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=20000,
    )
    usage = resp.usage.model_dump() if resp.usage else {}
    return resp.choices[0].message.content or "", usage
