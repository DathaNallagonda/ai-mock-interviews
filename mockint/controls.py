from typing import Any

MIN_WORDS = 3
SLOW_START_SECONDS = 5.0


def format_seconds(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def check_answer(stt: dict[str, Any], time_limit: int = 0) -> dict[str, Any]:
    words = [w for w in stt.get("words") or [] if str(w.get("word", "")).strip()]
    if len(words) < MIN_WORDS:
        return {"status": "silent", "transcript": "", "words": [], "notes": []}
    notes = []
    start = float(words[0]["start"])
    if start > SLOW_START_SECONDS:
        notes.append(f"You took {start:.0f} seconds to start answering.")
    transcript = stt.get("text", "").strip()
    if time_limit and float(words[-1]["end"]) > time_limit:
        words = [w for w in words if float(w["start"]) < time_limit]
        transcript = " ".join(str(w["word"]).strip() for w in words)
        notes.append(f"Cut off at {format_seconds(time_limit)}, the time limit.")
    return {"status": "ok", "transcript": transcript, "words": words, "notes": notes}
