import httpx
from groq import NotFoundError

from mockint.config import Settings
from mockint.llm import FALLBACK_MODEL, GroqChat


class FakeCompletions:
    def __init__(self):
        self.models = []

    def create(self, model, **kwargs):
        self.models.append(model)
        if model == "llama-3.3-70b-versatile":
            request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
            raise NotFoundError("model_not_found", response=httpx.Response(404, request=request), body=None)
        message = type("M", (), {"content": '{"ok": true}'})()
        return type("R", (), {"choices": [type("C", (), {"message": message})()]})()


def test_retired_model_falls_back_to_gpt_oss():
    settings = Settings(groq_api_key="dummy")
    chat = GroqChat(settings, model="llama-3.3-70b-versatile")
    fake = FakeCompletions()
    chat.client = type("Client", (), {"chat": type("Chat", (), {"completions": fake})()})()
    assert chat.json("system", "user") == {"ok": True}
    assert fake.models == ["llama-3.3-70b-versatile", FALLBACK_MODEL]
    assert chat.model == FALLBACK_MODEL


def test_defaults_use_current_groq_models():
    settings = Settings()
    assert "llama" not in settings.llm_model
    assert all("llama" not in m for m in settings.gd_models)
