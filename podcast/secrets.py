"""Secrets are read at run time, never stored in the repo.

Each secret is an AWS SSM Parameter Store parameter (SecureString); an environment variable
overrides it for local development. The env var name is derived from the parameter name
(/podcast/feed_token -> FEED_TOKEN), with friendlier aliases for the two API keys
(OPENROUTER_API_KEY, ELEVENLABS_API_KEY).
"""

from __future__ import annotations

import functools
import os

_ALIASES = {
    "/podcast/openrouter_key": "OPENROUTER_API_KEY",
    "/podcast/elevenlabs_key": "ELEVENLABS_API_KEY",
}


def _env_name(param: str) -> str:
    return param.rsplit("/", 1)[-1].upper()


@functools.cache
def get(param: str, region: str = "ap-northeast-1") -> str:
    for name in (_ALIASES.get(param), _env_name(param)):
        if name and os.environ.get(name):
            return os.environ[name]
    import boto3

    ssm = boto3.client("ssm", region_name=region)
    return ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]
