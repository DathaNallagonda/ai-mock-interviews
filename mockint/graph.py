from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from mockint import agents, fluency
from mockint.config import Settings
from mockint.llm import ChatModel
from mockint.scoring import answer_score


class InterviewState(TypedDict, total=False):
    plan: list[dict[str, Any]]
    index: int
    current: dict[str, Any]
    follow_ups_used: int
    asked: list[str]
    turns: list[dict[str, Any]]
    transcript: str
    words: list[dict[str, Any]]
    fluency: dict[str, Any]
    evaluation: dict[str, Any]
    decision: dict[str, str]
    finished: bool


def start_state(plan: list[dict[str, Any]]) -> InterviewState:
    first = plan[0]
    return {
        "plan": plan,
        "index": 0,
        "current": first,
        "follow_ups_used": 0,
        "asked": [first["text"]],
        "turns": [],
        "finished": False,
    }


def build_graph(llm: ChatModel, settings: Settings, profile: dict[str, Any], round_name: str, benchmark: dict[str, Any]):
    def analyze_node(state: InterviewState) -> InterviewState:
        return {"fluency": fluency.analyze(state.get("words", []), settings).to_dict()}

    def evaluate_node(state: InterviewState) -> InterviewState:
        evaluation = agents.evaluate_answer(
            llm, state["current"], state.get("transcript", ""), round_name, profile, benchmark
        )
        return {"evaluation": evaluation}

    def decide_node(state: InterviewState) -> InterviewState:
        remaining = len(state["plan"]) - state["index"] - 1
        decision = agents.decide_next(
            llm,
            state["current"],
            state.get("transcript", ""),
            state["evaluation"],
            state["asked"],
            state["follow_ups_used"],
            settings.max_follow_ups,
            remaining,
        )
        return {"decision": decision}

    def record_node(state: InterviewState) -> InterviewState:
        turn = {
            "question": state["current"],
            "transcript": state.get("transcript", ""),
            "fluency": state["fluency"],
            "evaluation": state["evaluation"],
            "decision": state["decision"],
            "score": answer_score(state["evaluation"], state["fluency"]),
        }
        return {"turns": state["turns"] + [turn]}

    def advance_node(state: InterviewState) -> InterviewState:
        decision = state["decision"]
        if decision["action"] == "end":
            return {"finished": True}
        if decision["action"] in {"follow_up", "dig_deeper"}:
            parent = state["current"]
            current = {
                **parent,
                "text": decision["question"],
                "kind": "follow_up",
                "parent_kind": parent.get("parent_kind", parent["kind"]),
                "cross_questions": [q for q in parent.get("cross_questions", []) if q != decision["question"]],
            }
            return {
                "current": current,
                "follow_ups_used": state["follow_ups_used"] + 1,
                "asked": state["asked"] + [current["text"]],
            }
        index = state["index"] + 1
        current = state["plan"][index]
        return {
            "index": index,
            "current": current,
            "follow_ups_used": 0,
            "asked": state["asked"] + [current["text"]],
        }

    graph = StateGraph(InterviewState)
    graph.add_node("analyze_fluency", analyze_node)
    graph.add_node("evaluate", evaluate_node)
    graph.add_node("interviewer", decide_node)
    graph.add_node("record", record_node)
    graph.add_node("advance", advance_node)
    graph.set_entry_point("analyze_fluency")
    graph.add_edge("analyze_fluency", "evaluate")
    graph.add_edge("evaluate", "interviewer")
    graph.add_edge("interviewer", "record")
    graph.add_edge("record", "advance")
    graph.add_edge("advance", END)
    return graph.compile()


def submit_answer(app, state: InterviewState, transcript: str, words: list[dict[str, Any]]) -> InterviewState:
    result = app.invoke({**state, "transcript": transcript, "words": words})
    return result
