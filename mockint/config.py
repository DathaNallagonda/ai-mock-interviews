import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
CACHE_DIR = ROOT / ".cache"

DEFAULT_FILLERS = [
    "uh",
    "um",
    "umm",
    "basically",
    "actually",
    "like",
    "you know",
    "so",
    "right",
    "okay",
    "i mean",
]


@dataclass
class Settings:
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "llama-3.3-70b-versatile"))
    stt_model: str = field(default_factory=lambda: os.getenv("STT_MODEL", "whisper-large-v3"))
    tts_voice: str = field(default_factory=lambda: os.getenv("TTS_VOICE", "en-IN-NeerjaNeural"))
    fillers: list[str] = field(default_factory=lambda: list(DEFAULT_FILLERS))
    filler_flag_per_minute: float = 5.0
    cluster_min_fillers: int = 3
    long_pause_seconds: float = 3.0
    sentence_gap_seconds: float = 0.8
    slow_wpm: float = 100.0
    fast_wpm: float = 170.0
    max_main_questions: int = 6
    max_follow_ups: int = 2
    gd_models: list[str] = field(
        default_factory=lambda: [
            m.strip()
            for m in os.getenv(
                "GD_MODELS",
                "llama-3.3-70b-versatile,openai/gpt-oss-120b,llama-3.1-8b-instant,openai/gpt-oss-20b",
            ).split(",")
            if m.strip()
        ]
    )
    gd_turn_delay: float = 0.6


def get_settings() -> Settings:
    return Settings()
