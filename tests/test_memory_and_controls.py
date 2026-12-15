from mockint.coach import focus_from_history, review_session
from mockint.controls import check_answer
from mockint.store import Store

TURN = {
    "question": {"text": "What is normalization?", "kind": "bank", "topic": "DBMS"},
    "status": "answered",
    "transcript": "um it is about tables",
    "evaluation": {"weak_points": ["vague"], "missing": ["1NF, 2NF, 3NF"]},
    "fluency": {"fillers_per_minute": 6.0},
    "body": None,
    "score": {"overall": 4.0},
}
CONFIG = {"company": "TCS", "round": "Technical", "difficulty": "Medium"}


class CoachLLM:
    def __init__(self, reply):
        self.reply = reply
        self.seen = None

    def json(self, system, user, max_tokens=800):
        self.seen = user
        return self.reply


def words(text, start=0.0, step=0.4):
    return [{"word": w, "start": start + i * step, "end": start + i * step + 0.3} for i, w in enumerate(text.split())]


def test_store_saves_session_and_tracks_weak_areas():
    store = Store(":memory:")
    uid = store.user("ravi  kumar")
    assert store.user("Ravi Kumar") == uid
    coach = {"weak_areas": [{"topic": "dbms", "severity": 2, "note": "vague"}], "improved": [], "next_focus": ["dbms"], "plan": "p", "tips": []}
    sid = store.save_session(uid, CONFIG, [TURN], {"overall": 4.0}, coach)
    assert store.weak_areas(uid) == [{"topic": "dbms", "severity": 2, "note": "vague"}]
    history = store.history(uid)
    assert history[0]["id"] == sid and history[0]["overall_score"] == 4.0
    assert store.latest_coach_plan(uid)["next_focus"] == ["dbms"]
    store.save_session(uid, CONFIG, [TURN], {"overall": 5.0}, None)
    assert store.latest_coach_plan(uid)["next_focus"] == ["dbms"]
    store.apply_coach(uid, sid, {"weak_areas": [], "improved": ["dbms"]})
    store.apply_coach(uid, sid, {"weak_areas": [], "improved": ["dbms"]})
    assert store.weak_areas(uid) == []


def test_delete_user_removes_everything():
    store = Store(":memory:")
    uid = store.user("Asha")
    store.save_session(uid, CONFIG, [TURN], {"overall": 4.0}, {"weak_areas": [{"topic": "sql", "severity": 1}]})
    store.delete_user_data(uid)
    assert store.users() == []
    assert store.db.execute("SELECT COUNT(*) FROM answers").fetchone()[0] == 0
    assert store.db.execute("SELECT COUNT(*) FROM weak_areas").fetchone()[0] == 0


def test_coach_output_is_cleaned_and_fed_to_planner():
    llm = CoachLLM({"weak_areas": [{"topic": " DBMS ", "severity": 7, "note": "n"}, {"bad": 1}], "next_focus": ["DBMS", "SQL"], "plan": "x", "tips": ["a", "b", "c", "d"]})
    coach = review_session(llm, [TURN], CONFIG, [{"topic": "oop", "severity": 1, "note": ""}])
    assert coach["weak_areas"] == [{"topic": "dbms", "severity": 3, "note": "n"}]
    assert len(coach["tips"]) == 3
    assert "oop" in llm.seen and "normalization" in llm.seen
    assert focus_from_history([{"topic": "oop"}, {"topic": "dbms"}], coach) == ["dbms", "sql", "oop"]


def test_silence_detected():
    assert check_answer({"text": "", "words": []})["status"] == "silent"
    assert check_answer({"text": "um", "words": words("um")})["status"] == "silent"


def test_time_limit_cuts_answer_and_notes_it():
    result = check_answer({"text": "one two three four five", "words": words("one two three four five", step=30)}, 60)
    assert result["transcript"] == "one two"
    assert result["notes"] == ["Cut off at 1:00, the time limit."]


def test_slow_start_noted():
    result = check_answer({"text": "I am Ravi", "words": words("I am Ravi", start=7.0)})
    assert result["status"] == "ok"
    assert "7 seconds" in result["notes"][0]
