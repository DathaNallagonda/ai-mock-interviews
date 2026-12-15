import random
from dataclasses import dataclass, field
from typing import Any

from mockint.experienced import experience_questions
from mockint.question_bank import BankQuestion, filter_bank

INTRO_TEXT = "Tell me about yourself."


@dataclass
class PlannedQuestion:
    text: str
    kind: str
    source: str
    topic: str = ""
    project: str = ""
    cross_questions: list[str] = field(default_factory=list)
    asker: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "kind": self.kind,
            "source": self.source,
            "topic": self.topic,
            "project": self.project,
            "cross_questions": list(self.cross_questions),
            "asker": self.asker,
        }


def _project_questions(profile: dict[str, Any], limit: int) -> list[PlannedQuestion]:
    planned = []
    if profile.get("mode") == "Experienced":
        for item in experience_questions(profile, limit):
            planned.append(
                PlannedQuestion(
                    text=item["text"],
                    kind="project",
                    source="resume",
                    topic=item["topic"],
                    project=item["project"],
                    cross_questions=item["cross_questions"],
                )
            )
        limit = max(0, limit - len(planned))
    for project in profile.get("projects", [])[:limit]:
        opener = (
            project["questions"][0]
            if project["questions"]
            else f"Walk me through your project {project['name']}. What was your role?"
        )
        planned.append(
            PlannedQuestion(
                text=opener,
                kind="project",
                source="resume",
                topic=", ".join(project["stack"][:3]),
                project=project["name"],
                cross_questions=project["questions"][1:] + project["cross_questions"],
            )
        )
    return planned


def _priority(question: BankQuestion, focus: set[str]) -> int:
    text = f"{question.topic} {question.text}".lower()
    return 0 if any(term in text for term in focus) else 1


def plan_questions(
    profile: dict[str, Any],
    bank: list[BankQuestion],
    company: str,
    round_name: str,
    difficulty: str,
    total: int = 6,
    focus_topics: list[str] | None = None,
    weak_areas: list[str] | None = None,
    seed: int | None = None,
) -> list[PlannedQuestion]:
    rng = random.Random(seed)
    focus = {t.strip().lower() for t in (focus_topics or []) + (weak_areas or []) if t.strip()}
    plan = [PlannedQuestion(text=INTRO_TEXT, kind="intro", source="planner", topic="intro")]
    project_slots = 3 if round_name == "Technical" else 1
    projects = _project_questions(profile, project_slots)
    level = "Medium" if difficulty == "Adaptive" else difficulty
    has_projects = bool(profile.get("projects"))
    candidates = filter_bank(bank, company, round_name, level, skip_resume_topics=has_projects)
    if len(candidates) < total:
        others = [
            q
            for other in {b.company for b in bank} - {company}
            for q in filter_bank(bank, other, round_name, level, skip_resume_topics=has_projects)
        ]
        candidates += [q for q in others if q not in candidates]
    rng.shuffle(candidates)
    candidates.sort(
        key=lambda q: (_priority(q, focus), q.company not in (company, "Any"), q.difficulty != level)
    )
    bank_items = [
        PlannedQuestion(text=q.text, kind="bank", source=q.source, topic=q.topic) for q in candidates
    ]
    body: list[PlannedQuestion] = []
    while (projects or bank_items) and len(body) < total - 1:
        if projects:
            body.append(projects.pop(0))
        if bank_items and len(body) < total - 1:
            body.append(bank_items.pop(0))
    return plan + body
