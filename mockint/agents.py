import json
from typing import Any

from mockint.llm import ChatModel

EVALUATOR_SYSTEM = """You are the evaluator agent for an Indian campus placement mock interview.
Judge only the content of the candidate's spoken answer (a raw transcript, so ignore filler words and grammar slips).
Return strict JSON:
technical_accuracy: 0-10 (for HR questions, judge relevance and honesty instead)
communication: 0-10, clarity and how easy it is to follow
structure: 0-10, STAR for behavioural answers, logical order for technical ones
weak_points: list of short strings quoting or describing vague or wrong parts
missing: list of short strings, what a strong answer would have included
model_answer: a strong 80-120 word answer the candidate could give, in simple Indian English, true to their resume
summary: one sentence verdict
If an intro benchmark is given, also return intro: {structure: 0-10, length: 0-10, points_covered: list, points_missed: list}.
If candidate_level is Experienced, judge them as a working professional: expect ownership, real examples from their job, trade-offs and numbers.
If reference_notes are given, they are the candidate's own study notes: use them as the reference for correctness and draw the model answer from them when they fit.
Be strict but fair, like a TCS or Infosys panel. Keep every string short."""

INTERVIEWER_SYSTEM = """You are the interviewer agent in an Indian placement mock interview, a calm but probing panelist.
After each answer decide one action:
follow_up: the answer was thin or vague; ask for the missing detail
dig_deeper: the answer was good; push harder on the same topic, often with a cross question ("why this, not that?")
next: move to the next planned question
end: the interview has covered enough
Return strict JSON: {"action": one of the four, "question": the exact words you will say next (empty for next or end), "reason": short}
Questions must be one or two short spoken sentences. Never repeat a question already asked."""

DONT_KNOW = ("i don't know", "i do not know", "no idea", "not sure about this", "i don't remember", "skip")


def evaluate_answer(
    llm: ChatModel,
    question: dict[str, Any],
    transcript: str,
    round_name: str,
    profile: dict[str, Any],
    benchmark: dict[str, Any] | None = None,
    reference_notes: list[str] | None = None,
) -> dict[str, Any]:
    context = {
        "round": round_name,
        "candidate_level": profile.get("mode", "Fresher"),
        "question": question["text"],
        "question_kind": question["kind"],
        "project": question.get("project", ""),
        "candidate_skills": profile.get("skills", [])[:12],
        "answer_transcript": transcript or "(no answer)",
    }
    if question["kind"] == "intro" and benchmark:
        context["intro_benchmark"] = benchmark["points"]
    if reference_notes:
        context["reference_notes"] = reference_notes
    raw = llm.json(EVALUATOR_SYSTEM, json.dumps(context), max_tokens=900)
    return normalize_evaluation(raw, question["kind"] == "intro" and benchmark is not None)


def _clamp(value: Any) -> float:
    try:
        return round(min(10.0, max(0.0, float(value))), 1)
    except (TypeError, ValueError):
        return 0.0


def normalize_evaluation(raw: dict[str, Any], is_intro: bool) -> dict[str, Any]:
    result = {
        "technical_accuracy": _clamp(raw.get("technical_accuracy")),
        "communication": _clamp(raw.get("communication")),
        "structure": _clamp(raw.get("structure")),
        "weak_points": [str(x) for x in raw.get("weak_points") or []],
        "missing": [str(x) for x in raw.get("missing") or []],
        "model_answer": str(raw.get("model_answer") or ""),
        "summary": str(raw.get("summary") or ""),
    }
    if is_intro:
        intro = raw.get("intro") or {}
        result["intro"] = {
            "structure": _clamp(intro.get("structure")),
            "length": _clamp(intro.get("length")),
            "points_covered": [str(x) for x in intro.get("points_covered") or []],
            "points_missed": [str(x) for x in intro.get("points_missed") or []],
        }
    return result


def is_dont_know(transcript: str) -> bool:
    text = transcript.lower().strip()
    return len(text.split()) <= 12 and any(phrase in text for phrase in DONT_KNOW)


def decide_next(
    llm: ChatModel,
    question: dict[str, Any],
    transcript: str,
    evaluation: dict[str, Any],
    asked: list[str],
    follow_ups_used: int,
    max_follow_ups: int,
    remaining: int,
) -> dict[str, str]:
    if is_dont_know(transcript):
        return {"action": "next" if remaining else "end", "question": "", "reason": "Candidate did not know"}
    if follow_ups_used >= max_follow_ups:
        return {"action": "next" if remaining else "end", "question": "", "reason": "Follow-up limit reached"}
    context = {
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
    raw = llm.json(INTERVIEWER_SYSTEM, json.dumps(context), max_tokens=250)
    action = str(raw.get("action") or "next")
    text = str(raw.get("question") or "").strip()
    if action not in {"follow_up", "dig_deeper", "next", "end"}:
        action = "next"
    if action in {"follow_up", "dig_deeper"} and (not text or text in asked):
        action = "next"
    if action == "next" and not remaining:
        action = "end"
    if action == "end" and remaining:
        action = "next"
    return {"action": action, "question": text if action in {"follow_up", "dig_deeper"} else "", "reason": str(raw.get("reason") or "")}
