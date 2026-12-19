import hmac
import os
from typing import Any, Mapping

TRUE_WORDS = {"1", "true", "yes", "on"}
ICE_KEYS = (
    "CLOUDFLARE_TURN_KEY_ID",
    "CLOUDFLARE_TURN_KEY_API_TOKEN",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
)
PASSTHROUGH_KEYS = (*ICE_KEYS, "LLM_MODEL", "STT_MODEL", "TTS_VOICE", "GD_MODELS")


def load_secrets() -> Mapping[str, Any]:
    try:
        import streamlit as st

        return {key: st.secrets[key] for key in st.secrets}
    except Exception:
        return {}


def lookup(name: str, secrets: Mapping[str, Any], default: Any = None) -> Any:
    if name in secrets:
        return secrets[name]
    return os.getenv(name, default)


def is_hosted(secrets: Mapping[str, Any]) -> bool:
    value = lookup("HOSTED", secrets, False)
    return value is True or str(value).strip().lower() in TRUE_WORDS


def accounts(secrets: Mapping[str, Any]) -> dict[str, str]:
    users = secrets.get("users") or {}
    return {str(name).strip().lower(): str(password) for name, password in dict(users).items()}


def check_login(username: str, password: str, users: Mapping[str, str]) -> str | None:
    name = username.strip().lower()
    expected = users.get(name)
    if not expected or not password:
        return None
    return name if hmac.compare_digest(expected.encode(), password.encode()) else None


def admins(secrets: Mapping[str, Any]) -> set[str]:
    value = lookup("ADMIN_USERS", secrets, []) or []
    if isinstance(value, str):
        value = value.split(",")
    return {str(name).strip().lower() for name in value if str(name).strip()}


def export_to_env(secrets: Mapping[str, Any], environ: dict[str, str] | None = None) -> None:
    target = os.environ if environ is None else environ
    for key in PASSTHROUGH_KEYS:
        value = secrets.get(key)
        if value and not target.get(key):
            target[key] = str(value)


def turn_configured(environ: Mapping[str, str] | None = None) -> bool:
    source = os.environ if environ is None else environ
    pairs = [ICE_KEYS[0:2], ICE_KEYS[2:4]]
    return any(all(source.get(key) for key in pair) for pair in pairs)


def looks_like_groq_key(key: str) -> bool:
    key = key.strip()
    return key.startswith("gsk_") and len(key) > 20
