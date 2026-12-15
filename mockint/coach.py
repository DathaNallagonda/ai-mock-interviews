import json
from typing import Any

from mockint.llm import ChatModel

COACH_SYSTEM = """You are the coach agent for a candidate preparing for Indian campus placement interviews.
You get the results of the session that just ended and the candidate's known weak areas from earlier sessions.
Return strict JSON:
weak_areas: list of {topic, severity, note}. topic is a short lowercase subject a question bank can be searched for, such as "sql", "oop", "dbms", "java", "project depth", "intro", "behavioural", "fluency", "eye contact". severity is 1 (minor), 2 (clear gap) or 3 (serious). note is one short sentence of evidence from this session.
improved: list of earlier weak-area topics that this session shows are now fine.
next_focus: list of 2-4 topics the next session should target, most important first.
plan: one or two sentences, spoken to the candidate, on what the next session will practise and why.
tips: list of 3 short, concrete things to practise before the next session.
Base every claim on the evidence given. Keep strings short."""


def _turn_digest(turn: dict[str, Any]) -> dict[str, Any]:
    evaluation = turn.get("evaluation") or {}
    digest = {
        "question": turn["question"]["text"],
        "topic": turn["question"].get("topic") or turn["question"].get("project") or turn["question"]["kind"],
        "status": turn.get("status", "answered"),
        "scores": turn["score"],
        "weak_points": evaluation.get("weak_points", [])[:3],
        "missing": evaluation.get("missing", [])[:3],
        "fillers_per_minute": (turn.get("fluency") or {}).get("fillers_per_minute"),
    }
    body = turn.get("body")
    if body and body.get("frames"):
        digest["body_flags"] = body.get("flags", [])
    return digest


def _clean(raw: dict[str, Any]) -> dict[str, Any]:
    areas = []
    for item in raw.get("weak_areas") or []:
        if isinstance(item, dict) and item.get("topic"):
            try:
                severity = min(3, max(1, int(item.get("severity", 1))))
            except (TypeError, ValueError):
                severity = 1
            areas.append({"topic": str(item["topic"]).strip().lower(), "severity": severity, "note": str(item.get("note") or "")})
    return {
        "weak_areas": areas,
        "improved": [str(x).strip().lower() for x in raw.get("improved") or []],
        "next_focus": [str(x).strip().lower() for x in raw.get("next_focus") or []][:4],
        "plan": str(raw.get("plan") or ""),
        "tips": [str(x) for x in raw.get("tips") or []][:3],
    }


def review_session(
    llm: ChatModel,
    turns: list[dict[str, Any]],
    config: dict[str, Any],
    previous_weak_areas: list[dict[str, Any]],
) -> dict[str, Any]:
    context = {
        "company": config["company"],
        "round": config["round"],
        "answers": [_turn_digest(t) for t in turns],
        "earlier_weak_areas": previous_weak_areas,
    }
    return _clean(llm.json(COACH_SYSTEM, json.dumps(context), max_tokens=900))


def focus_from_history(weak_areas: list[dict[str, Any]], coach_plan: dict[str, Any] | None) -> list[str]:
    topics = list((coach_plan or {}).get("next_focus", []))
    for area in weak_areas:
        if area["topic"] not in topics:
            topics.append(area["topic"])
    return topics
