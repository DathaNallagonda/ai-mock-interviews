import json
import re
import time
from typing import Any, Protocol

from groq import Groq, RateLimitError

from mockint.config import Settings


class ChatModel(Protocol):
    def json(self, system: str, user: str, max_tokens: int = 800) -> dict[str, Any]: ...


def parse_json(text: str) -> dict[str, Any]:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


class GroqChat:
    def __init__(self, settings: Settings, retries: int = 3):
        if not settings.groq_api_key:
            raise RuntimeError("GROQ_API_KEY is missing. Add it to your .env file.")
        self.client = Groq(api_key=settings.groq_api_key)
        self.model = settings.llm_model
        self.retries = retries

    def json(self, system: str, user: str, max_tokens: int = 800) -> dict[str, Any]:
        delay = 2.0
        for attempt in range(self.retries + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=0.4,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                )
                return parse_json(response.choices[0].message.content or "{}")
            except RateLimitError:
                if attempt == self.retries:
                    raise
                time.sleep(delay)
                delay *= 2
        return {}
