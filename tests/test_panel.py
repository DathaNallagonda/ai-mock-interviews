from mockint.config import Settings
from mockint.graph import build_graph, start_state, submit_answer
from mockint.panel import decide_panel, default_panel, plan_panel, scores_by_panelist
from mockint.planner import INTRO_TEXT
from mockint.question_bank import load_bank
from mockint.resume import intro_benchmark
from tests.test_interview import PROFILE, FakeLLM, words_for

EVALUATION = {"summary": "ok", "weak_points": []}


def panel_dicts(size=2):
    return [p.to_dict() for p in default_panel(size)]


def test_panel_sizes_and_distinct_voices():
    assert [p.role for p in default_panel(2)] == ["HR Manager", "Technical Lead"]
    three = default_panel(3)
    assert len({(p.voice, p.rate, p.pitch) for p in three}) == 3


def test_panel_plan_opens_with_hr_intro_and_shares_questions():
    panel = default_panel(3)
    plan = plan_panel(PROFILE, load_bank(), "TCS", "Medium", panel, total=7, seed=1)
    assert plan[0].text == INTRO_TEXT and plan[0].asker == "Priya Sharma"
    assert len(plan) == 7
    askers = [q.asker for q in plan]
    assert set(askers) == {"Priya Sharma", "Rajesh Iyer", "Anil Mehta"}
    tech_items = [q for q in plan if q.asker == "Rajesh Iyer"]
    assert tech_items[0].kind == "project"
    assert len({q.text for q in plan}) == len(plan)
    assert all(q.to_dict()["asker"] for q in plan)


def test_cut_in_hands_turn_to_another_panelist():
    llm = FakeLLM([{"action": "cut_in", "speaker": "Rajesh Iyer", "question": "Which database did you use, and why?"}])
    question = {"text": INTRO_TEXT, "kind": "intro", "asker": "Priya Sharma"}
    decision = decide_panel(llm, panel_dicts(), question, "I built a library app", EVALUATION, [INTRO_TEXT], 0, 2, 3)
    assert decision == {"action": "cut_in", "speaker": "Rajesh Iyer", "question": "Which database did you use, and why?", "reason": ""}


def test_cut_in_by_same_speaker_goes_to_someone_else():
    llm = FakeLLM([{"action": "cut_in", "speaker": "Priya Sharma", "question": "Tell me more."}])
    question = {"text": INTRO_TEXT, "kind": "intro", "asker": "Priya Sharma"}
    decision = decide_panel(llm, panel_dicts(), question, "I am Ravi", EVALUATION, [INTRO_TEXT], 0, 2, 3)
    assert decision["speaker"] == "Rajesh Iyer"


def test_follow_up_stays_with_asker_and_unknown_speaker_is_ignored():
    llm = FakeLLM([{"action": "follow_up", "speaker": "Somebody Else", "question": "Give one example."}])
    question = {"text": "Why TCS?", "kind": "bank", "asker": "Priya Sharma"}
    decision = decide_panel(llm, panel_dicts(), question, "Because it is big", EVALUATION, ["Why TCS?"], 0, 2, 3)
    assert decision["speaker"] == "Priya Sharma" and decision["action"] == "follow_up"


def test_limits_end_the_thread_without_calling_llm():
    llm = FakeLLM([{"action": "cut_in", "speaker": "Rajesh Iyer", "question": "never"}])
    question = {"text": "Why TCS?", "kind": "bank", "asker": "Priya Sharma"}
    assert decide_panel(llm, panel_dicts(), question, "x", EVALUATION, [], 2, 2, 0)["action"] == "end"
    assert decide_panel(llm, panel_dicts(), question, "I don't know", EVALUATION, [], 0, 2, 1)["action"] == "next"


def test_panel_loop_switches_speaker_and_scores_per_panelist():
    panel = default_panel(2)
    plan = [q.to_dict() for q in plan_panel(PROFILE, load_bank(), "TCS", "Medium", panel, total=3, seed=1)]
    llm = FakeLLM([{"action": "cut_in", "speaker": "Rajesh Iyer", "question": "How did you store the books?"}, {"action": "next"}, {"action": "next"}])
    app = build_graph(llm, Settings(), PROFILE, "Panel", intro_benchmark(PROFILE), [p.to_dict() for p in panel])
    state = submit_answer(app, start_state(plan), "I built a library app", words_for("I built a library app"))
    assert state["current"]["asker"] == "Rajesh Iyer" and state["current"]["cut_in"] is True
    state = submit_answer(app, state, "In MySQL tables", words_for("In MySQL tables"))
    assert state["index"] == 1
    ratings = dict(scores_by_panelist(state["turns"]))
    assert set(ratings) == {"Priya Sharma", "Rajesh Iyer"}
