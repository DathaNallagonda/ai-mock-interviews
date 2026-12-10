from typing import Any

WEIGHTS = {
    "technical_accuracy": 0.35,
    "communication": 0.25,
    "structure": 0.2,
    "fluency": 0.2,
}


def answer_score(evaluation: dict[str, Any], fluency: dict[str, Any]) -> dict[str, float]:
    parts = {
        "technical_accuracy": evaluation["technical_accuracy"],
        "communication": evaluation["communication"],
        "structure": evaluation["structure"],
        "fluency": fluency["score"],
    }
    parts["overall"] = round(sum(parts[k] * w for k, w in WEIGHTS.items()), 1)
    return parts


def session_score(turns: list[dict[str, Any]]) -> dict[str, float]:
    if not turns:
        return {key: 0.0 for key in [*WEIGHTS, "overall"]}
    keys = [*WEIGHTS, "overall"]
    return {key: round(sum(t["score"][key] for t in turns) / len(turns), 1) for key in keys}
