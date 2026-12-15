from mockint.config import Settings
from mockint.graph import build_graph, start_state, submit_answer
from mockint.planner import INTRO_TEXT, plan_questions
from mockint.question_bank import load_bank
from mockint.resume import intro_benchmark, normalize_profile

PROFILE = normalize_profile(
    {
        "name": "Test Candidate",
        "education": ["B.Tech CSE, 2026, CGPA 8.2"],
        "skills": ["Python", "SQL", "Flask"],
        "projects": [
            {
                "name": "Library App",
                "stack": ["Flask", "MySQL"],
                "role": "Backend",
                "results": "Used by 300 students",
                "questions": ["Walk me through Library App.", "How did you design the tables?"],
                "cross_questions": ["Why MySQL and not MongoDB?"],
            },
            {"name": "Chatbot", "stack": ["Python"], "questions": [], "cross_questions": []},
        ],
    }
)


class FakeLLM:
    def __init__(self, actions):
        self.actions = list(actions)

    def json(self, system, user, max_tokens=800):
        if "evaluator" in system:
            return {"technical_accuracy": 7, "communication": 6, "structure": 5, "summary": "ok", "intro": {"structure": 6, "length": 7}}
        return self.actions.pop(0) if self.actions else {"action": "next"}


def words_for(text):
    return [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(text.split())]


def test_bank_loads_all_rounds():
    bank = load_bank()
    assert len(bank) >= 190
    assert {"TCS", "Infosys", "Accenture", "Wipro", "Cognizant"} <= {q.company for q in bank}
    assert all(q.difficulty in {"Easy", "Medium", "Hard"} for q in bank)


def test_plan_opens_with_intro_and_mixes_projects():
    plan = plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Medium", total=6, seed=1)
    assert plan[0].text == INTRO_TEXT
    assert len(plan) == 6
    assert plan[1].kind == "project" and plan[1].project == "Library App"
    assert {q.kind for q in plan[1:]} == {"project", "bank"}
    assert len({q.text for q in plan}) == len(plan)


def test_plan_prioritises_focus_topics():
    plan = plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Easy", total=4, focus_topics=["sql"], seed=3)
    bank_items = [q for q in plan if q.kind == "bank"]
    assert bank_items and "sql" in (bank_items[0].topic + bank_items[0].text).lower()


def test_intro_benchmark_points():
    points = intro_benchmark(PROFILE)["points"]
    assert points[0].startswith("Education")
    assert any("Library App" in p for p in points)


def test_loop_follow_up_then_next_then_end():
    plan = [q.to_dict() for q in plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Medium", total=2, seed=1)]
    llm = FakeLLM([{"action": "follow_up", "question": "Which college project are you proudest of?"}, {"action": "next"}, {"action": "next"}])
    app = build_graph(llm, Settings(), PROFILE, "Technical", intro_benchmark(PROFILE))
    state = start_state(plan)
    state = submit_answer(app, state, "I am a final year student", words_for("I am a final year student"))
    assert state["current"]["kind"] == "follow_up"
    assert state["turns"][0]["evaluation"]["intro"]["structure"] == 6
    state = submit_answer(app, state, "The library app", words_for("The library app"))
    assert state["index"] == 1 and state["current"]["kind"] == "project"
    state = submit_answer(app, state, "It used Flask", words_for("It used Flask"))
    assert state["finished"] is True
    assert len(state["turns"]) == 3
    assert 0 < state["turns"][0]["score"]["overall"] <= 10


def test_dont_know_moves_on_without_llm_decision():
    plan = [q.to_dict() for q in plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Medium", total=3, seed=1)]
    llm = FakeLLM([{"action": "follow_up", "question": "should not be used"}])
    app = build_graph(llm, Settings(), PROFILE, "Technical", intro_benchmark(PROFILE))
    state = submit_answer(app, start_state(plan), "Sorry, I don't know", words_for("Sorry I don't know"))
    assert state["index"] == 1
    assert state["turns"][0]["decision"]["action"] == "next"


def test_skip_and_dont_know_controls():
    plan = [q.to_dict() for q in plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Medium", total=3, seed=1)]
    llm = FakeLLM([])
    app = build_graph(llm, Settings(), PROFILE, "Technical", intro_benchmark(PROFILE))
    state = submit_answer(app, start_state(plan), "", [], control="skip")
    skipped = state["turns"][0]
    assert skipped["status"] == "skipped" and skipped["score"]["overall"] == 0.0
    assert skipped["fluency"] is None and state["index"] == 1
    state = submit_answer(app, state, "", [], control="dont_know")
    dont_know = state["turns"][1]
    assert dont_know["status"] == "dont_know"
    assert dont_know["evaluation"]["technical_accuracy"] == 0.0
    assert state["index"] == 2


def test_body_samples_feed_the_score():
    plan = [q.to_dict() for q in plan_questions(PROFILE, load_bank(), "TCS", "Technical", "Medium", total=2, seed=1)]
    app = build_graph(FakeLLM([{"action": "next"}]), Settings(), PROFILE, "Technical", intro_benchmark(PROFILE))
    pose = {
        "nose": (0.5, 0.3, 1.0),
        "left_shoulder": (0.65, 0.6, 1.0),
        "right_shoulder": (0.35, 0.6, 1.0),
        "left_wrist": (0.6, 0.9, 1.0),
        "right_wrist": (0.4, 0.9, 1.0),
    }
    samples = [{"t": i * 0.2, "pose": pose, "face": {"yaw": 0.0, "pitch": 0.5, "iris": 0.0}} for i in range(30)]
    state = submit_answer(app, start_state(plan), "I am a student", words_for("I am a student"), samples)
    turn = state["turns"][0]
    assert turn["body"]["eye_contact_pct"] == 100.0
    assert turn["score"]["body_language"] == turn["body"]["score"]
