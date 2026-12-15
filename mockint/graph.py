from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from mockint import adaptive, agents, body, fluency, notes as notes_mod, panel as panel_mod
from mockint.config import Settings
from mockint.llm import ChatModel
from mockint.scoring import answer_score

SKIPPED = {
    "technical_accuracy": 0.0,
    "communication": 0.0,
    "structure": 0.0,
    "weak_points": [],
    "missing": [],
    "model_answer": "",
    "summary": "Skipped.",
}


class InterviewState(TypedDict, total=False):
    plan: list[dict[str, Any]]
    index: int
    current: dict[str, Any]
    follow_ups_used: int
    asked: list[str]
    turns: list[dict[str, Any]]
    transcript: str
    words: list[dict[str, Any]]
    body_samples: list[dict[str, Any]]
    control: str
    notes: list[str]
    fluency: dict[str, Any]
    body: dict[str, Any]
    evaluation: dict[str, Any]
    decision: dict[str, str]
    finished: bool
    pool: dict[str, list[dict[str, Any]]]
    level: str
    levels: list[str]


def start_state(
    plan: list[dict[str, Any]], pool: dict[str, list[dict[str, Any]]] | None = None, level: str = ""
) -> InterviewState:
    first = plan[0]
    state: InterviewState = {
        "plan": plan,
        "index": 0,
        "current": first,
        "follow_ups_used": 0,
        "asked": [first["text"]],
        "turns": [],
        "finished": False,
    }
    if pool:
        state.update(pool=pool, level=level or adaptive.START_LEVEL, levels=[])
    return state


def build_graph(
    llm: ChatModel,
    settings: Settings,
    profile: dict[str, Any],
    round_name: str,
    benchmark: dict[str, Any],
    panel: list[dict[str, Any]] | None = None,
    notes_index: "notes_mod.NotesIndex | None" = None,
):
    def analyze_fluency_node(state: InterviewState) -> InterviewState:
        if state.get("control") == "skip" or not state.get("words"):
            return {"fluency": None}
        return {"fluency": fluency.analyze(state.get("words", []), settings).to_dict()}

    def analyze_body_node(state: InterviewState) -> InterviewState:
        samples = state.get("body_samples") or []
        if not samples or state.get("control") == "skip":
            return {"body": None}
        return {"body": body.analyze(samples).to_dict()}

    def evaluate_node(state: InterviewState) -> InterviewState:
        control = state.get("control")
        if control == "skip":
            return {"evaluation": dict(SKIPPED)}
        transcript = state.get("transcript", "")
        if control == "dont_know":
            transcript = (transcript + " (The candidate said they don't know.)").strip()
        round_for = round_name
        if panel:
            member = panel_mod.find_panelist(panel, state["current"].get("asker", ""))
            round_for = member["round"] if member else round_name
        reference = notes_mod.reference_for(notes_index, state["current"]["text"])
        evaluation = agents.evaluate_answer(llm, state["current"], transcript, round_for, profile, benchmark, reference)
        if reference:
            evaluation["from_notes"] = True
        if control == "dont_know":
            evaluation.update(technical_accuracy=0.0, structure=0.0, summary="You said you don't know. Study the model answer.")
        return {"evaluation": evaluation}

    def decide_node(state: InterviewState) -> InterviewState:
        remaining = len(state["plan"]) - state["index"] - 1
        if state.get("control") in {"skip", "dont_know"}:
            action = "next" if remaining else "end"
            return {"decision": {"action": action, "question": "", "reason": state["control"]}}
        args = (
            state["current"],
            state.get("transcript", ""),
            state["evaluation"],
            state["asked"],
            state["follow_ups_used"],
            settings.max_follow_ups,
            remaining,
        )
        if panel:
            decision = panel_mod.decide_panel(llm, panel, *args)
        else:
            decision = agents.decide_next(llm, *args)
        return {"decision": decision}

    def record_node(state: InterviewState) -> InterviewState:
        control = state.get("control")
        status = {"skip": "skipped", "dont_know": "dont_know"}.get(control or "", "answered")
        fluency_report = state.get("fluency")
        body_report = state.get("body")
        turn = {
            "question": state["current"],
            "status": status,
            "transcript": state.get("transcript", ""),
            "fluency": fluency_report,
            "body": body_report,
            "notes": state.get("notes", []),
            "evaluation": state["evaluation"],
            "decision": state["decision"],
            "score": answer_score(state["evaluation"], fluency_report, body_report),
        }
        return {"turns": state["turns"] + [turn]}

    def advance_node(state: InterviewState) -> InterviewState:
        decision = state["decision"]
        reset = {"control": "", "notes": [], "body_samples": [], "transcript": "", "words": []}
        if decision["action"] == "end":
            return {"finished": True, **reset}
        if decision["action"] in {"follow_up", "dig_deeper", "cut_in"}:
            parent = state["current"]
            current = {
                **parent,
                "text": decision["question"],
                "kind": "follow_up",
                "asker": decision.get("speaker") or parent.get("asker", ""),
                "cut_in": decision["action"] == "cut_in",
                "parent_kind": parent.get("parent_kind", parent["kind"]),
                "cross_questions": [q for q in parent.get("cross_questions", []) if q != decision["question"]],
            }
            return {
                "current": current,
                "follow_ups_used": state["follow_ups_used"] + 1,
                "asked": state["asked"] + [current["text"]],
                **reset,
            }
        index = state["index"] + 1
        current = state["plan"][index]
        extra: InterviewState = {}
        if state.get("pool"):
            score = adaptive.main_question_score(state["turns"], state["follow_ups_used"] + 1)
            level = adaptive.next_level(state["level"], score)
            if current["kind"] == "bank" and current.get("source") != "notes":
                member = panel_mod.find_panelist(panel, current.get("asker", "")) if panel else None
                pick = adaptive.draw(state["pool"], member["round"] if member else round_name, level, state["asked"])
                if pick:
                    current = {**pick, "asker": current.get("asker", "")}
                    plan = list(state["plan"])
                    plan[index] = current
                    extra["plan"] = plan
            extra.update(level=level, levels=state.get("levels", []) + [level])
        return {
            "index": index,
            "current": current,
            "follow_ups_used": 0,
            "asked": state["asked"] + [current["text"]],
            **extra,
            **reset,
        }

    graph = StateGraph(InterviewState)
    graph.add_node("analyze_fluency", analyze_fluency_node)
    graph.add_node("analyze_body", analyze_body_node)
    graph.add_node("evaluate", evaluate_node)
    graph.add_node("interviewer", decide_node)
    graph.add_node("record", record_node)
    graph.add_node("advance", advance_node)
    graph.set_entry_point("analyze_fluency")
    graph.add_edge("analyze_fluency", "analyze_body")
    graph.add_edge("analyze_body", "evaluate")
    graph.add_edge("evaluate", "interviewer")
    graph.add_edge("interviewer", "record")
    graph.add_edge("record", "advance")
    graph.add_edge("advance", END)
    return graph.compile()


def submit_answer(
    app,
    state: InterviewState,
    transcript: str,
    words: list[dict[str, Any]],
    body_samples: list[dict[str, Any]] | None = None,
    control: str = "",
    notes: list[str] | None = None,
) -> InterviewState:
    return app.invoke(
        {
            **state,
            "transcript": transcript,
            "words": words,
            "body_samples": body_samples or [],
            "control": control,
            "notes": notes or [],
        }
    )
