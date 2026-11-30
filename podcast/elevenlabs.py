"""One ElevenLabs text-to-dialogue request: [(speaker, text)] -> MP3 bytes."""

from __future__ import annotations

import httpx

API = "https://api.elevenlabs.io/v1"


def dialogue(
    api_key: str, lines: list[tuple[str, str]], voices: dict[str, str], model: str = "eleven_v4"
) -> bytes:
    payload = {
        "model_id": model,
        "inputs": [{"text": text, "voice_id": voices[speaker]} for speaker, text in lines],
    }
    r = httpx.post(
        f"{API}/text-to-dialogue",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": api_key},
        json=payload,
        timeout=600,
    )
    r.raise_for_status()
    return r.content


def list_voices(api_key: str) -> list[dict]:
    r = httpx.get(f"{API}/voices", headers={"xi-api-key": api_key}, timeout=60)
    r.raise_for_status()
    return r.json()["voices"]
