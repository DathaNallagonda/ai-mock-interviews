import json
from dataclasses import dataclass
from pathlib import Path

from mockint.config import DATA_DIR

DIFFICULTIES = ["Easy", "Medium", "Hard"]
ROUNDS = ["HR", "Technical", "Managerial"]
HR_TOPICS = {
    "intro",
    "behavioural",
    "logistics",
    "company",
    "career",
    "personal",
    "teamwork",
    "goals",
    "closing",
    "leadership",
    "learning",
    "ethics",
    "strengths",
    "motivation",
    "scenario",
    "academics",
    "branch",
    "internship",
}
RESUME_TOPICS = {"project", "resume"}


@dataclass(frozen=True)
class BankQuestion:
    company: str
    round: str
    role: str
    difficulty: str
    topic: str
    text: str
    source: str = "seed"
    source_url: str = ""
    id: int = 0


def _round_for(raw_round: str, topic: str) -> str | None:
    if raw_round in ROUNDS:
        return raw_round
    if raw_round == "Interview":
        return "HR" if topic.lower() in HR_TOPICS else "Technical"
    return None


def load_bank(path: Path | None = None) -> list[BankQuestion]:
    path = path or DATA_DIR / "question_bank.json"
    items = json.loads(path.read_text(encoding="utf-8"))
    bank = []
    for index, item in enumerate(items, start=1):
        topic = str(item.get("topic") or "")
        round_name = _round_for(str(item.get("round") or ""), topic)
        text = item.get("question") or item.get("text")
        if not round_name or not text:
            continue
        bank.append(
            BankQuestion(
                company=str(item.get("company") or "Any"),
                round=round_name,
                role=str(item.get("role") or "Fresher"),
                difficulty=str(item.get("difficulty") or "medium").capitalize(),
                topic=topic,
                text=str(text),
                source=str(item.get("source") or "seed"),
                source_url=str(item.get("source_url") or ""),
                id=int(item.get("id") or index),
            )
        )
    return bank


def companies(bank: list[BankQuestion]) -> list[str]:
    return sorted({q.company for q in bank if q.company != "Any"})


def filter_bank(
    bank: list[BankQuestion],
    company: str,
    round_name: str,
    difficulty: str | None = None,
    skip_resume_topics: bool = True,
) -> list[BankQuestion]:
    matches = []
    for q in bank:
        topic = q.topic.lower()
        if q.round != round_name or q.company not in (company, "Any") or topic == "intro":
            continue
        if skip_resume_topics and topic in RESUME_TOPICS:
            continue
        matches.append(q)
    if difficulty in DIFFICULTIES:
        matches.sort(key=lambda q: q.difficulty != difficulty)
    return sorted(matches, key=lambda q: q.company == "Any")
