import json
import re
import time
from typing import Any, Protocol

from groq import BadRequestError, Groq, NotFoundError, RateLimitError

from mockint.config import Settings


class ChatModel(Protocol):
    def json(self, system: str, user: str, max_tokens: int = 800) -> dict[str, Any]: ...


class TextModel(Protocol):
    def text(self, system: str, user: str, max_tokens: int = 300) -> str: ...


def parse_json(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


FALLBACK_MODEL = "openai/gpt-oss-120b"


def _model_gone(exc: Exception) -> bool:
    text = str(exc)
    return isinstance(exc, NotFoundError) or "model_not_found" in text or "decommissioned" in text


class GroqChat:
    def __init__(self, settings: Settings, model: str | None = None, retries: int = 3):
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is missing. Add it to your .env file.")
        self.client = Groq(api_key=settings.groq_api_key)
        self.model = model or settings.llm_model
        self.retries = retries

    def _complete(self, system: str, user: str, max_tokens: int, json_mode: bool, temperature: float) -> str:
        extra: dict[str, Any] = {}
        if self.model.startswith("openai/gpt-oss"):
            extra["reasoning_effort"] = "low"
            extra["include_reasoning"] = False
            max_tokens += 400
        if json_mode:
            extra["response_format"] = {"type": "json_object"}
        delay = 2.0
        for attempt in range(self.retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **extra,
                )
                return response.choices[0].message.content or ""
            except RateLimitError:
                if attempt == self.retries:
                    raise
                time.sleep(delay)
                delay *= 2
            except (NotFoundError, BadRequestError) as exc:
                if not _model_gone(exc) or self.model == FALLBACK_MODEL:
                    raise
                self.model = FALLBACK_MODEL
                return self._complete(system, user, max_tokens, json_mode, temperature)
        return ""

    def json(self, system: str, user: str, max_tokens: int = 800) -> dict[str, Any]:
        return parse_json(self._complete(system, user, max_tokens, True, 0.4) or "{}")

    def text(self, system: str, user: str, max_tokens: int = 300) -> str:
        return self._complete(system, user, max_tokens, False, 0.8).strip()
