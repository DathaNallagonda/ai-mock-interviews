from typing import Any

WEIGHTS = {
    "technical_accuracy": 0.3,
    "communication": 0.2,
    "structure": 0.15,
    "fluency": 0.2,
    "body_language": 0.15,
}
PARTS = list(WEIGHTS)


def answer_score(
    evaluation: dict[str, Any],
    fluency: dict[str, Any] | None,
    body: dict[str, Any] | None = None,
) -> dict[str, float | None]:
    parts: dict[str, float | None] = {
        "technical_accuracy": evaluation["technical_accuracy"],
        "communication": evaluation["communication"],
        "structure": evaluation["structure"],
        "fluency": fluency["score"] if fluency else None,
        "body_language": body["score"] if body and body.get("frames") else None,
    }
    used = {k: w for k, w in WEIGHTS.items() if parts[k] is not None}
    total = sum(used.values())
    parts["overall"] = round(sum(parts[k] * w for k, w in used.items()) / total, 1)
    return parts


def session_score(turns: list[dict[str, Any]]) -> dict[str, float | None]:
    keys = [*PARTS, "overall"]
    if not turns:
        return {key: 0.0 for key in keys}
    out: dict[str, float | None] = {}
    for key in keys:
        values = [t["score"][key] for t in turns if t["score"].get(key) is not None]
        out[key] = round(sum(values) / len(values), 1) if values else None
    return out
