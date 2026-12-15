import json
import random
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, TypedDict

from langgraph.graph import END, StateGraph

from mockint import fluency
from mockint.config import Settings
from mockint.llm import ChatModel, TextModel

CANDIDATE = "candidate"
MODERATOR = "Moderator"

TOPICS = [
    "Should India move to a four-day work week?",
    "AI will create more jobs than it destroys in India.",
    "Work from home is here to stay.",
    "Is a college degree still needed to get a tech job?",
    "Social media does more harm than good to students.",
    "Should coding be compulsory from Class 6?",
    "Electric vehicles: is India ready?",
    "Will UPI make cash disappear in India?",
    "Brain drain: should India worry?",
    "Startup or MNC: where should a fresher begin?",
]


@dataclass(frozen=True)
class Seat:
    name: str
    style: str
    stance: str
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"
    model_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SEATS = [
    Seat("Arjun Reddy", "aggressive", "strongly for the topic", "en-IN-PrabhatNeural", "+10%", "+0Hz", 0),
    Seat("Kavya Nair", "data-driven", "against the topic", "en-IN-NeerjaNeural", "+0%", "+0Hz", 1),
    Seat("Rohit Verma", "interrupter", "practical middle ground", "en-IN-PrabhatNeural", "-4%", "-6Hz", 2),
    Seat("Sneha Kulkarni", "quiet", "balanced, sees both sides", "en-IN-NeerjaNeural", "-8%", "+6Hz", 3),
]
MODERATOR_VOICE = {"voice": "en-IN-NeerjaNeural", "rate": "-4%", "pitch": "-4Hz"}

STYLE_RULES = {
    "aggressive": "You speak with force and challenge the previous speaker directly. Two or three sentences.",
    "data-driven": "You back your point with a well-known fact or a rough figure. Never invent precise statistics; say 'roughly' or 'around' when unsure. Two or three sentences.",
    "interrupter": "You cut in on the last speaker before making your point, for example 'Sorry to cut in, but'. Two sentences.",
    "quiet": "You speak briefly and calmly, one or two short sentences, often building on someone else.",
}

SEAT_SYSTEM = """You are {name}, a final-year student in a campus placement group discussion in India.
Your stance: {stance}. Your style: {rule}
Speak in simple Indian English, as spoken words, with no lists or headings. Refer to other speakers by first name when you respond to them.
Reply with only what you say aloud."""

MODERATOR_SYSTEM = """You moderate a campus placement group discussion in India. Pick who speaks next so the discussion feels real:
vary the speakers, let people respond to each other, and leave gaps for the candidate, especially if they have been quiet.
Return strict JSON: {"next": a participant name or "candidate", "reason": short}"""

JUDGE_SYSTEM = """You judge one contribution by a candidate in an Indian campus group discussion.
Return strict JSON:
move: one of builds_on, counters, new_point, summary, repeat, off_topic
refers_to: first name of the participant they responded to, or ""
quality: 0-10, for relevance, clarity and how much it moves the discussion forward
note: one short sentence of feedback spoken to the candidate
If interrupted is set, the candidate cut that speaker off mid-sentence. In a GD a short, polite cut-in that adds something is fine; cutting someone off to repeat a point or without acknowledging them should lower quality and be mentioned in the note."""

REVIEW_SYSTEM = """You review a candidate's performance in an Indian campus placement group discussion.
Return strict JSON:
summary: two sentences on how they did
strengths: list of 2 short strings
improve: list of 2 short strings
model_point: one strong point, 2-3 spoken sentences, they could have made on this topic"""


class GDState(TypedDict, total=False):
    topic: str
    seats: list[dict[str, Any]]
    candidate_name: str
    turns: list[dict[str, Any]]
    max_turns: int
    phase: str
    awaiting: bool
    finished: bool
    pending: dict[str, Any] | None
    passed: bool


def pick_topic(seed: int | None = None) -> str:
    return random.Random(seed).choice(TOPICS)


def default_seats(count: int) -> list[Seat]:
    return SEATS[: max(3, min(4, count))]


def start_gd(topic: str, seats: list[Seat], candidate_name: str, max_turns: int = 12) -> GDState:
    names = ", ".join([s.name.split()[0] for s in seats] + [candidate_name.split()[0]])
    opening = (
        f"Good afternoon, everyone. Today's topic is: {topic} "
        f"Our participants are {names}. You have the floor, and anyone can begin."
    )
    return {
        "topic": topic,
        "seats": [s.to_dict() for s in seats],
        "candidate_name": candidate_name,
        "turns": [{"speaker": MODERATOR, "kind": "moderator", "text": opening}],
        "max_turns": max_turns,
        "phase": "discussion",
        "awaiting": True,
        "finished": False,
        "pending": None,
        "passed": False,
    }


def discussion_turns(turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [t for t in turns if t["kind"] != "moderator"]


def transcript_text(turns: list[dict[str, Any]], candidate_name: str, last: int = 14) -> str:
    lines = []
    for turn in turns[-last:]:
        speaker = candidate_name if turn["speaker"] == CANDIDATE else turn["speaker"]
        tail = " (cut off)" if turn.get("cut_off") else ""
        lines.append(f"{speaker}: {turn['text']}{tail}")
    return "\n".join(lines)


def talk_share(turns: list[dict[str, Any]]) -> float:
    words = {"candidate": 0, "others": 0}
    for turn in discussion_turns(turns):
        key = "candidate" if turn["speaker"] == CANDIDATE else "others"
        words[key] += len(turn["text"].split())
    total = words["candidate"] + words["others"]
    return round(words["candidate"] / total, 3) if total else 0.0


def turns_since_candidate(turns: list[dict[str, Any]]) -> int:
    count = 0
    for turn in reversed(discussion_turns(turns)):
        if turn["speaker"] == CANDIDATE:
            break
        count += 1
    return count


def choose_next(llm: ChatModel, state: GDState) -> str:
    seats = [s["name"] for s in state["seats"]]
    spoken = discussion_turns(state["turns"])
    last = spoken[-1]["speaker"] if spoken else None
    quiet_for = turns_since_candidate(state["turns"])
    if state.get("passed"):
        options = [n for n in seats if n != last]
    else:
        if spoken and quiet_for >= 4 and quiet_for % 4 == 0:
            return CANDIDATE
        options = [n for n in seats if n != last] + ([CANDIDATE] if last != CANDIDATE and quiet_for >= 2 else [])
    context = {
        "topic": state["topic"],
        "participants": options,
        "recent": transcript_text(state["turns"], state["candidate_name"], last=6),
        "candidate_talk_share": talk_share(state["turns"]),
        "turns_since_candidate_spoke": quiet_for,
    }
    try:
        choice = str(llm.json(MODERATOR_SYSTEM, json.dumps(context), max_tokens=80).get("next", ""))
    except Exception:
        choice = ""
    if choice.lower() == CANDIDATE and CANDIDATE in options:
        return CANDIDATE
    match = next((n for n in options if n != CANDIDATE and n.lower() == choice.lower()), None)
    return match or random.choice([n for n in options if n != CANDIDATE])


def seat_says(llm: TextModel, seat: dict[str, Any], state: GDState) -> str:
    system = SEAT_SYSTEM.format(name=seat["name"], stance=seat["stance"], rule=STYLE_RULES[seat["style"]])
    user = (
        f"Topic: {state['topic']}\nDiscussion so far:\n{transcript_text(state['turns'], state['candidate_name'])}\n"
        f"Now you speak. Add something new; do not repeat earlier points."
    )
    return llm.text(system, user, max_tokens=160) or "I agree with some of that, but we need to think about the practical side too."


def judge(llm: ChatModel, state: GDState, text: str, interrupted: str = "") -> dict[str, Any]:
    context = {
        "topic": state["topic"],
        "discussion_before": transcript_text(state["turns"], state["candidate_name"]),
        "candidate_said": text,
        "interrupted": interrupted,
    }
    try:
        raw = llm.json(JUDGE_SYSTEM, json.dumps(context), max_tokens=200)
    except Exception:
        raw = {}
    move = str(raw.get("move") or "new_point")
    if move not in {"builds_on", "counters", "new_point", "summary", "repeat", "off_topic"}:
        move = "new_point"
    try:
        quality = round(min(10.0, max(0.0, float(raw.get("quality", 5)))), 1)
    except (TypeError, ValueError):
        quality = 5.0
    return {"move": move, "refers_to": str(raw.get("refers_to") or ""), "quality": quality, "note": str(raw.get("note") or "")}


def build_gd_graph(
    moderator: ChatModel,
    seat_model: Callable[[int], TextModel],
    settings: Settings,
    sleep: Callable[[float], None] = time.sleep,
):
    def route(state: GDState) -> str:
        return "candidate" if state.get("pending") else "moderator"

    def candidate_node(state: GDState) -> GDState:
        pending = state["pending"] or {}
        text = pending.get("text", "").strip()
        words = pending.get("words", [])
        turn = {
            "speaker": CANDIDATE,
            "kind": "candidate",
            "text": text,
            "audio_index": pending.get("audio_index"),
            "fluency": fluency.analyze(words, settings).to_dict() if words else None,
            "judgment": judge(moderator, state, text, pending.get("interrupted", "")),
            "interrupted": pending.get("interrupted", ""),
            "invited": state.get("awaiting", False),
            "position": len(discussion_turns(state["turns"])),
        }
        if state["phase"] == "summary":
            turn["judgment"]["move"] = "summary"
        return {"turns": state["turns"] + [turn], "pending": None, "passed": False}

    def moderator_node(state: GDState) -> GDState:
        turns = state["turns"]
        if state["phase"] == "summary":
            return {"finished": True, "awaiting": False}
        if len(discussion_turns(turns)) >= state["max_turns"]:
            name = state["candidate_name"].split()[0]
            line = f"Thank you, everyone. We're out of time. {name}, could you summarise the discussion for us?"
            return {
                "phase": "summary",
                "awaiting": True,
                "turns": turns + [{"speaker": MODERATOR, "kind": "moderator", "text": line}],
            }
        choice = choose_next(moderator, state)
        if choice == CANDIDATE:
            name = state["candidate_name"].split()[0]
            spoken = any(t["speaker"] == CANDIDATE for t in turns)
            line = (
                f"{name}, you've been quiet. What's your view?"
                if not spoken
                else f"{name}, would you like to respond to that?"
            )
            return {"awaiting": True, "turns": turns + [{"speaker": MODERATOR, "kind": "moderator", "text": line}]}
        seat = next(s for s in state["seats"] if s["name"] == choice)
        if discussion_turns(turns):
            sleep(settings.gd_turn_delay)
        text = seat_says(seat_model(seat["model_index"]), seat, state)
        return {
            "awaiting": False,
            "passed": False,
            "turns": turns + [{"speaker": seat["name"], "kind": "seat", "text": text}],
        }

    graph = StateGraph(GDState)
    graph.add_node("candidate", candidate_node)
    graph.add_node("moderator", moderator_node)
    graph.set_conditional_entry_point(route, {"candidate": "candidate", "moderator": "moderator"})
    graph.add_edge("candidate", "moderator")
    graph.add_edge("moderator", END)
    return graph.compile()


def speak_turn(
    app,
    state: GDState,
    text: str,
    words: list[dict[str, Any]],
    audio_index: int | None = None,
    interrupted: str = "",
) -> GDState:
    pending = {"text": text, "words": words, "audio_index": audio_index, "interrupted": interrupted}
    return app.invoke({**state, "pending": pending})


def cut_off(state: GDState, index: int, fraction: float) -> tuple[GDState, str]:
    turns = list(state["turns"])
    if not 0 <= index < len(turns) or turns[index]["speaker"] == CANDIDATE:
        return state, ""
    turn = dict(turns[index])
    words = turn["text"].split()
    keep = max(1, int(round(len(words) * max(0.0, min(1.0, fraction)))))
    turn.update(text=" ".join(words[:keep]), full_text=turn.get("full_text", turn["text"]), cut_off=True)
    turns[index] = turn
    name = "" if turn["kind"] == "moderator" else turn["speaker"]
    return {**state, "turns": turns}, name


def drop_unheard(state: GDState, heard: int) -> GDState:
    turns = list(state["turns"])
    while len(turns) > heard + 1 and turns[-1]["speaker"] != CANDIDATE:
        turns.pop()
    return {**state, "turns": turns, "awaiting": False}


def interruptions(state: GDState) -> list[str]:
    return [t["interrupted"] for t in state["turns"] if t["speaker"] == CANDIDATE and t.get("interrupted")]


def continue_turn(app, state: GDState) -> GDState:
    return app.invoke({**state, "pending": None, "passed": bool(state.get("awaiting"))})


def entry_score(position: int | None) -> float:
    if position is None:
        return 0.0
    for limit, score in ((1, 10.0), (3, 9.0), (5, 7.0), (8, 5.0)):
        if position <= limit:
            return score
    return 3.0


def share_score(share: float, participants: int) -> float:
    ideal = 1 / participants
    gap = share - ideal
    penalty = abs(gap) / ideal if gap < 0 else 0.5 * gap / ideal
    return round(max(0.0, min(10.0, 10 * (1 - penalty))), 1)


def score_gd(state: GDState) -> dict[str, Any]:
    mine = [t for t in state["turns"] if t["speaker"] == CANDIDATE and t["text"]]
    participants = len(state["seats"]) + 1
    share = talk_share(state["turns"])
    first = mine[0]["position"] if mine else None
    judged = [t["judgment"] for t in mine]
    engaging = sum(1 for j in judged if j["move"] in {"builds_on", "counters", "summary"})
    if judged:
        mean_quality = sum(j["quality"] for j in judged) / len(judged)
        interaction = round(mean_quality * (0.7 + 0.3 * engaging / len(judged)), 1)
    else:
        interaction = 0.0
    flu = [t["fluency"]["score"] for t in mine if t.get("fluency")]
    fluency_score = round(sum(flu) / len(flu), 1) if flu else None
    parts = {
        "entry": entry_score(first),
        "talk_share": share_score(share, participants),
        "interaction": interaction,
        "fluency": fluency_score,
    }
    weights = {"entry": 0.15, "talk_share": 0.2, "interaction": 0.45, "fluency": 0.2}
    used = {k: w for k, w in weights.items() if parts[k] is not None}
    overall = round(sum(parts[k] * w for k, w in used.items()) / sum(used.values()), 1)
    return {
        **parts,
        "overall": overall,
        "share": share,
        "ideal_share": round(1 / participants, 3),
        "first_position": first,
        "contributions": len(mine),
        "engaging": engaging,
    }


def review(llm: ChatModel, state: GDState) -> dict[str, Any]:
    mine = [t["text"] for t in state["turns"] if t["speaker"] == CANDIDATE and t["text"]]
    context = {
        "topic": state["topic"],
        "discussion": transcript_text(state["turns"], state["candidate_name"], last=40),
        "candidate_contributions": mine,
    }
    try:
        raw = llm.json(REVIEW_SYSTEM, json.dumps(context), max_tokens=500)
    except Exception:
        raw = {}
    return {
        "summary": str(raw.get("summary") or ""),
        "strengths": [str(x) for x in raw.get("strengths") or []][:2],
        "improve": [str(x) for x in raw.get("improve") or []][:2],
        "model_point": str(raw.get("model_point") or ""),
    }


def coach_turns(state: GDState, scores: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for turn in state["turns"]:
        if turn["speaker"] != CANDIDATE or not turn["text"]:
            continue
        j = turn["judgment"]
        out.append(
            {
                "question": {"text": f"Group discussion: {state['topic']}", "kind": "gd", "topic": "group discussion"},
                "status": "answered",
                "transcript": turn["text"],
                "evaluation": {"weak_points": [j["note"]] if j["quality"] < 6 else [], "missing": []},
                "fluency": turn.get("fluency"),
                "score": {"overall": j["quality"], "talk_share": scores["share"], "move": j["move"]},
            }
        )
    return out
