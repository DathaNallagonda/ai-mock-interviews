import random
from typing import Any

from mockint.question_bank import DIFFICULTIES, BankQuestion, filter_bank

STEP_UP = 7.5
STEP_DOWN = 4.5
START_LEVEL = "Medium"


def next_level(level: str, score: float | None) -> str:
    if score is None or level not in DIFFICULTIES:
        return level if level in DIFFICULTIES else START_LEVEL
    index = DIFFICULTIES.index(level)
    if score >= STEP_UP:
        index = min(index + 1, len(DIFFICULTIES) - 1)
    elif score <= STEP_DOWN:
        index = max(index - 1, 0)
    return DIFFICULTIES[index]


def pool_key(round_name: str, level: str) -> str:
    return f"{round_name}|{level}"


def build_pool(
    bank: list[BankQuestion],
    company: str,
    rounds: list[str],
    focus: set[str] | None = None,
    skip_resume_topics: bool = True,
    seed: int | None = None,
) -> dict[str, list[dict[str, Any]]]:
    rng = random.Random(seed)
    focus = focus or set()
    pool: dict[str, list[dict[str, Any]]] = {}
    for round_name in rounds:
        matches = filter_bank(bank, company, round_name, None, skip_resume_topics)
        if len(matches) < 12:
            for other in sorted({b.company for b in bank} - {company}):
                matches += [q for q in filter_bank(bank, other, round_name, None, skip_resume_topics) if q not in matches]
        for level in DIFFICULTIES:
            items = [q for q in matches if q.difficulty == level]
            rng.shuffle(items)
            items.sort(
                key=lambda q: (
                    0 if any(t in f"{q.topic} {q.text}".lower() for t in focus) else 1,
                    q.company not in (company, "Any"),
                )
            )
            pool[pool_key(round_name, level)] = [
                {"text": q.text, "kind": "bank", "source": q.source, "topic": q.topic, "project": "", "cross_questions": [], "asker": ""}
                for q in items
            ]
    return pool


def draw(pool: dict[str, list[dict[str, Any]]], round_name: str, level: str, asked: list[str]) -> dict[str, Any] | None:
    seen = set(asked)
    order = [level] + [d for d in sorted(DIFFICULTIES, key=lambda d: abs(DIFFICULTIES.index(d) - DIFFICULTIES.index(level))) if d != level]
    for option in order:
        for item in pool.get(pool_key(round_name, option), []):
            if item["text"] not in seen:
                return {**item, "level": option}
    return None


def main_question_score(turns: list[dict[str, Any]], count: int) -> float | None:
    recent = [t for t in turns[-count:] if t.get("status", "answered") != "skipped"]
    scores = [t["score"]["overall"] for t in recent if t["score"].get("overall") is not None]
    if not scores:
        return 0.0 if turns[-count:] else None
    return sum(scores) / len(scores)
