"""One ElevenLabs text-to-dialogue request: [(speaker, text)] -> MP3 bytes."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import httpx

API = "https://api.elevenlabs.io/v1"
MIN_MP3_BYTES = 1_000_000  # ~1 minute at 128 kbps; a 5-minute episode is ~5 MB
MAX_CHARS_PER_REQUEST = 3000  # a 5-minute script fits in one request; longer ones are split
log = logging.getLogger(__name__)


def chunks(
    lines: list[tuple[str, str]], max_chars: int = MAX_CHARS_PER_REQUEST
) -> list[list[tuple[str, str]]]:
    """Split the script into runs of whole lines of at most max_chars characters each."""
    out: list[list[tuple[str, str]]] = [[]]
    size = 0
    for line in lines:
        if out[-1] and size + len(line[1]) > max_chars:
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(line[1])
    return out


def dialogue(
    api_key: str,
    lines: list[tuple[str, str]],
    voices: dict[str, str],
    model: str = "eleven_v4",
    *,
    attempts: int = 3,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """MP3 for the whole script. Long scripts go as several requests; MP3 frames from the same
    encoder settings concatenate into one playable file."""
    parts = chunks(lines)
    if len(parts) > 1:
        log.info("audio in %d requests", len(parts))
    return b"".join(
        _dialogue(api_key, p, voices, model, attempts=attempts, sleep=sleep) for p in parts
    )


def _dialogue(
    api_key: str,
    lines: list[tuple[str, str]],
    voices: dict[str, str],
    model: str,
    *,
    attempts: int,
    sleep: Callable[[float], None],
) -> bytes:
    payload = {
        "model_id": model,
        "inputs": [{"text": text, "voice_id": voices[speaker]} for speaker, text in lines],
    }
    for attempt in range(1, attempts + 1):
        try:
            r = httpx.post(
                f"{API}/text-to-dialogue",
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": api_key},
                json=payload,
                timeout=600,
            )
            if r.status_code < 400:
                return r.content
            err = f"ElevenLabs {r.status_code}: {r.text[:500]}"
            if r.status_code != 429 and r.status_code < 500:
                raise RuntimeError(err)  # our request is wrong; retrying won't help
        except httpx.TransportError as e:
            err = f"ElevenLabs request failed: {e!r}"
        if attempt == attempts:
            raise RuntimeError(err)
        log.warning("%s; retrying in %ds", err, 30 * attempt)
        sleep(30 * attempt)
    raise AssertionError("unreachable")


def list_voices(api_key: str) -> list[dict]:
    r = httpx.get(f"{API}/voices", headers={"xi-api-key": api_key}, timeout=60)
    r.raise_for_status()
    return r.json()["voices"]
