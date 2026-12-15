from mockint.config import Settings
from mockint.gd import (
    CANDIDATE,
    build_gd_graph,
    coach_turns,
    continue_turn,
    default_seats,
    entry_score,
    score_gd,
    share_score,
    speak_turn,
    start_gd,
    talk_share,
)


class Scripted:
    def __init__(self, picks=None):
        self.picks = list(picks or [])
        self.spoken = 0

    def json(self, system, user, max_tokens=800):
        if "moderate" in system:
            return {"next": self.picks.pop(0) if self.picks else ""}
        if "judge one contribution" in system:
            return {"move": "counters", "refers_to": "Arjun", "quality": 8, "note": "Good counter."}
        return {"summary": "ok"}

    def text(self, system, user, max_tokens=300):
        self.spoken += 1
        return f"Point number {self.spoken} from me."


def words_for(text):
    return [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(text.split())]


def make(picks, max_turns=6, seats=4):
    llm = Scripted(picks)
    app = build_gd_graph(llm, lambda i: llm, Settings(), sleep=lambda s: None)
    return llm, app, start_gd("Work from home is here to stay.", default_seats(seats), "Ravi Kumar", max_turns)


def test_seats_have_distinct_styles_voices_and_models():
    seats = default_seats(4)
    assert {s.style for s in seats} == {"aggressive", "data-driven", "interrupter", "quiet"}
    assert len({(s.voice, s.rate, s.pitch) for s in seats}) == 4
    assert len({s.model_index for s in seats}) == 4


def test_opening_invites_everyone_and_candidate_can_go_first():
    _, app, state = make([])
    assert state["awaiting"] and "Ravi" in state["turns"][0]["text"]
    state = speak_turn(app, state, "I think hybrid work is the future", words_for("I think hybrid work is the future"))
    mine = state["turns"][1]
    assert mine["speaker"] == CANDIDATE and mine["position"] == 0 and mine["invited"]
    assert mine["judgment"]["move"] == "counters"
    assert state["turns"][-1]["kind"] == "seat"


def test_continue_lets_a_seat_speak_and_never_the_same_twice():
    llm, app, state = make(["Arjun Reddy", "Arjun Reddy", "Kavya Nair"])
    state = continue_turn(app, state)
    state = continue_turn(app, state)
    speakers = [t["speaker"] for t in state["turns"] if t["kind"] == "seat"]
    assert speakers[0] == "Arjun Reddy" and speakers[1] != "Arjun Reddy"


def test_moderator_invites_quiet_candidate_then_asks_for_summary():
    _, app, state = make(["Arjun Reddy", "Kavya Nair", "Rohit Verma", "Sneha Kulkarni"], max_turns=5)
    for _ in range(5):
        state = continue_turn(app, state)
    assert [t["kind"] for t in state["turns"]].count("seat") == 4
    assert state["awaiting"] and "quiet" in state["turns"][-1]["text"]
    state = speak_turn(app, state, "Offices still matter for freshers", words_for("Offices still matter for freshers"))
    assert state["phase"] == "summary" and "summarise" in state["turns"][-1]["text"]
    state = speak_turn(app, state, "To sum up, hybrid works best", words_for("To sum up, hybrid works best"))
    assert state["finished"]
    assert state["turns"][-1]["judgment"]["move"] == "summary"


def test_scoring_entry_share_and_interaction():
    assert entry_score(0) == 10.0 and entry_score(None) == 0.0 and entry_score(12) == 3.0
    assert share_score(0.2, 5) == 10.0
    assert share_score(0.05, 5) == 2.5
    assert share_score(0.3, 5) == 7.5
    _, app, state = make(["Arjun Reddy"], max_turns=3)
    state = speak_turn(app, state, "Hybrid is best because it saves commute time", words_for("Hybrid is best because it saves commute time"))
    scores = score_gd(state)
    assert scores["first_position"] == 0 and scores["entry"] == 10.0
    assert 0 < scores["share"] < 1
    assert scores["interaction"] == 8.0
    assert scores["contributions"] == 1
    assert coach_turns(state, scores)[0]["score"]["overall"] == 8


def test_talk_share_ignores_moderator():
    turns = [
        {"speaker": "Moderator", "kind": "moderator", "text": "many words here from the moderator"},
        {"speaker": CANDIDATE, "kind": "candidate", "text": "one two"},
        {"speaker": "Arjun Reddy", "kind": "seat", "text": "three four"},
    ]
    assert talk_share(turns) == 0.5


def test_cut_off_truncates_the_seat_and_tags_the_candidate_turn():
    from mockint import gd

    state = gd.start_gd("Is UPI replacing cash?", gd.default_seats(3), "Ananya Rao")
    state["turns"].append({"speaker": "Arjun Reddy", "kind": "seat", "text": "one two three four five six seven eight nine ten"})
    state["turns"].append({"speaker": "Kavya Nair", "kind": "seat", "text": "never heard"})
    state = gd.drop_unheard(state, 1)
    assert state["turns"][-1]["speaker"] == "Arjun Reddy"
    state, name = gd.cut_off(state, 1, 0.3)
    assert name == "Arjun Reddy" and state["turns"][1]["text"] == "one two three" and state["turns"][1]["cut_off"]
    assert "(cut off)" in gd.transcript_text(state["turns"], "Ananya Rao")
    seen = {}

    class Judge:
        def json(self, system, user, max_tokens=800):
            seen.setdefault("user", user)
            return {"move": "counters", "refers_to": "Arjun", "quality": 7, "note": "ok"}

        def text(self, system, user, max_tokens=300):
            return "Fair point."

    app = gd.build_gd_graph(Judge(), lambda i: Judge(), Settings(), sleep=lambda s: None)
    state = gd.speak_turn(app, state, "Sorry Arjun, but cash still matters in villages.", [], interrupted=name)
    mine = [t for t in state["turns"] if t["speaker"] == gd.CANDIDATE][0]
    assert mine["interrupted"] == "Arjun Reddy" and '"interrupted": "Arjun Reddy"' in seen["user"]
    assert gd.interruptions(state) == ["Arjun Reddy"]
