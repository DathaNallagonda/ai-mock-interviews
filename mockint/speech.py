import asyncio
from functools import lru_cache
from typing import Any

import edge_tts
from groq import Groq

from mockint.config import Settings

FILLER_PROMPT = (
    "Umm, so, uh, basically I worked on the, uh, project. Like, you know, it was, umm, "
    "actually a web app. I mean, okay, so, right, we used, uh, Python."
)


async def _synthesize(text: str, voice: str, rate: str, pitch: str) -> bytes:
    communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    chunks = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            chunks.append(chunk["data"])
    return b"".join(chunks)


@lru_cache(maxsize=128)
def speak(text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> bytes:
    return asyncio.run(_synthesize(text, voice, rate, pitch))


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    for attr in ("to_dict", "model_dump"):
        method = getattr(value, attr, None)
        if callable(method):
            return method()
    return dict(value.__dict__)


def transcribe(audio: bytes, settings: Settings, filename: str = "answer.wav") -> dict[str, Any]:
    client = Groq(api_key=settings.groq_api_key)
    result = client.audio.transcriptions.create(
        file=(filename, audio),
        model=settings.stt_model,
        prompt=FILLER_PROMPT,
        response_format="verbose_json",
        timestamp_granularities=["word", "segment"],
        language="en",
        temperature=0.0,
    )
    data = _as_dict(result)
    words = [_as_dict(w) for w in data.get("words") or []]
    return {
        "text": (data.get("text") or "").strip(),
        "words": words,
        "duration": float(data.get("duration") or 0.0),
    }
