import json
import random
from dataclasses import asdict, dataclass
from typing import Any

from mockint.agents import is_dont_know
from mockint.llm import ChatModel
from mockint.planner import INTRO_TEXT, PlannedQuestion, _priority, _project_questions
from mockint.question_bank import BankQuestion, filter_bank


@dataclass(frozen=True)
class Panelist:
    name: str
    role: str
    round: str
    style: str
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PANELISTS = [
    Panelist(
        name="Priya Sharma",
        role="HR Manager",
        round="HR",
        style="Warm and encouraging, but notices vague or rehearsed answers and asks for a real example.",
        voice="en-IN-NeerjaNeural",
    ),
    Panelist(
        name="Rajesh Iyer",
        role="Technical Lead",
        round="Technical",
        style="Blunt and quick. Pushes on fundamentals and on why the candidate chose one tool over another.",
        voice="en-IN-PrabhatNeural",
        rate="+8%",
    ),
    Panelist(
        name="Anil Mehta",
        role="Delivery Manager",
        round="Managerial",
        style="Calm and practical. Asks about deadlines, clients, teamwork and what the candidate would do under pressure.",
        voice="en-IN-PrabhatNeural",
        rate="-6%",
        pitch="-8Hz",
    ),
]

PANEL_SYSTEM = """You run an interview panel in an Indian campus placement interview. The panelists are:
{roster}
After each answer, decide what happens next and who speaks. Actions:
follow_up: the panelist who asked wants the missing detail
dig_deeper: the panelist who asked pushes harder on the same topic, often with a cross question
cut_in: a different panelist jumps in with their own angle on the same answer, the way real panels interrupt
next: move to the next planned question
Return strict JSON: {{"action": one of the four, "speaker": exact panelist name, "question": the exact words they will say (empty for next), "reason": short}}
Each question is one or two short spoken sentences, in that panelist's style. Cut in only when the answer gives another panelist a real opening. Never repeat a question already asked."""


def default_panel(size: int) -> list[Panelist]:
    return PANELISTS[: max(2, min(3, size))]


def find_panelist(panel: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    return next((p for p in panel if p["name"].lower() == str(name).strip().lower()), None)


def plan_panel(
    profile: dict[str, Any],
    bank: list[BankQuestion],
    company: str,
    difficulty: str,
    panel: list[Panelist],
    total: int = 6,
    focus_topics: list[str] | None = None,
    weak_areas: list[str] | None = None,
    seed: int | None = None,
) -> list[PlannedQuestion]:
    rng = random.Random(seed)
    focus = {t.strip().lower() for t in (focus_topics or []) + (weak_areas or []) if t.strip()}
    level = "Medium" if difficulty == "Adaptive" else difficulty
    by_round = {p.round: p for p in panel}
    hr = by_round.get("HR", panel[0])
    tech = by_round.get("Technical", panel[-1])
    intro = PlannedQuestion(text=INTRO_TEXT, kind="intro", source="planner", topic="intro")
    intro.asker = hr.name
    queues: dict[str, list[PlannedQuestion]] = {}
    has_projects = bool(profile.get("projects"))
    for member in panel:
        items: list[PlannedQuestion] = []
        if member is tech:
            for q in _project_questions(profile, 2):
                q.asker = member.name
                items.append(q)
        candidates = filter_bank(bank, company, member.round, level, skip_resume_topics=has_projects)
        if len(candidates) < total:
            for other in sorted({b.company for b in bank} - {company}):
                candidates += [
                    q
                    for q in filter_bank(bank, other, member.round, level, skip_resume_topics=has_projects)
                    if q not in candidates
                ]
        rng.shuffle(candidates)
        candidates.sort(key=lambda q: (_priority(q, focus), q.company not in (company, "Any"), q.difficulty != level))
        for q in candidates:
            planned = PlannedQuestion(text=q.text, kind="bank", source=q.source, topic=q.topic)
            planned.asker = member.name
            items.append(planned)
        queues[member.name] = items
    plan = [intro]
    order = [p.name for p in panel if p is not hr] + [hr.name]
    seen = {intro.text}
    while len(plan) < total and any(queues.values()):
        for name in order:
            while queues[name] and queues[name][0].text in seen:
                queues[name].pop(0)
            if queues[name] and len(plan) < total:
                item = queues[name].pop(0)
                seen.add(item.text)
                plan.append(item)
    return plan


def decide_panel(
    llm: ChatModel,
    panel: list[dict[str, Any]],
    question: dict[str, Any],
    transcript: str,
    evaluation: dict[str, Any],
    asked: list[str],
    follow_ups_used: int,
    max_follow_ups: int,
    remaining: int,
) -> dict[str, str]:
    done = "next" if remaining else "end"
    asker = question.get("asker") or panel[0]["name"]
    if is_dont_know(transcript):
        return {"action": done, "speaker": "", "question": "", "reason": "Candidate did not know"}
    if follow_ups_used >= max_follow_ups:
        return {"action": done, "speaker": "", "question": "", "reason": "Follow-up limit reached"}
    roster = "\n".join(f"- {p['name']}, {p['role']}: {p['style']}" for p in panel)
    context = {
        "asked_by": asker,
        "current_question": question["text"],
        "question_kind": question["kind"],
        "project": question.get("project", ""),
        "cross_questions_available": question.get("cross_questions", []),
        "answer_transcript": transcript,
        "evaluator_summary": evaluation.get("summary", ""),
        "weak_points": evaluation.get("weak_points", []),
        "questions_already_asked": asked[-10:],
        "follow_ups_used_on_this_question": follow_ups_used,
        "planned_questions_remaining": remaining,
    }
    raw = llm.json(PANEL_SYSTEM.format(roster=roster), json.dumps(context), max_tokens=250)
    action = str(raw.get("action") or "next")
    text = str(raw.get("question") or "").strip()
    speaker = find_panelist(panel, raw.get("speaker", ""))
    if action not in {"follow_up", "dig_deeper", "cut_in", "next"}:
        action = "next"
    if action in {"follow_up", "dig_deeper"}:
        speaker = find_panelist(panel, asker)
    if action == "cut_in" and (speaker is None or speaker["name"] == asker):
        others = [p for p in panel if p["name"] != asker]
        speaker = others[0] if others else None
    if action != "next" and (not text or text in asked or speaker is None):
        action = "next"
    if action == "next":
        return {"action": done, "speaker": "", "question": "", "reason": str(raw.get("reason") or "")}
    return {"action": action, "speaker": speaker["name"], "question": text, "reason": str(raw.get("reason") or "")}


def scores_by_panelist(turns: list[dict[str, Any]]) -> list[tuple[str, float]]:
    totals: dict[str, list[float]] = {}
    for turn in turns:
        asker = turn["question"].get("asker")
        if asker and turn.get("status", "answered") == "answered":
            totals.setdefault(asker, []).append(turn["score"]["overall"])
    return [(name, round(sum(v) / len(v), 1)) for name, v in totals.items()]
