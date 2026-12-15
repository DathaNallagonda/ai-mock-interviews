from mockint import adaptive, harvester, notes
from mockint.config import Settings
from mockint.experienced import bank_for_mode, experience_questions
from mockint.graph import build_graph, start_state, submit_answer
from mockint.planner import plan_questions
from mockint.question_bank import load_bank
from mockint.resume import intro_benchmark, normalize_profile
from mockint.store import Store
from tests.test_interview import PROFILE, words_for


class ScoreLLM:
    def __init__(self, scores):
        self.scores = list(scores)
        self.contexts = []

    def json(self, system, user, max_tokens=800):
        if "evaluator" in system:
            self.contexts.append(user)
            s = self.scores.pop(0) if self.scores else 6
            return {"technical_accuracy": s, "communication": s, "structure": s, "summary": "ok"}
        return {"action": "next"}


def test_next_level_moves_with_score():
    assert adaptive.next_level("Medium", 9) == "Hard"
    assert adaptive.next_level("Medium", 3) == "Easy"
    assert adaptive.next_level("Medium", 6) == "Medium"
    assert adaptive.next_level("Hard", 9) == "Hard"
    assert adaptive.next_level("Easy", 1) == "Easy"


def test_adaptive_interview_swaps_bank_questions_by_level():
    bank = load_bank()
    profile = {**PROFILE, "projects": []}
    plan = [q.to_dict() for q in plan_questions(profile, bank, "TCS", "Technical", "Adaptive", total=4, seed=2)]
    pool = adaptive.build_pool(bank, "TCS", ["Technical"], seed=2)
    llm = ScoreLLM([9, 9, 2])
    app = build_graph(llm, Settings(), profile, "Technical", intro_benchmark(profile))
    state = start_state(plan, pool, "Medium")
    words = words_for("I clearly explain the answer with an example and a result")
    state = submit_answer(app, state, "answer", words)
    assert state["level"] == "Hard" and state["current"]["level"] == "Hard"
    state = submit_answer(app, state, "answer", words)
    state = submit_answer(app, state, "answer", words)
    assert state["levels"][-1] == "Medium"
    assert len(set(state["asked"])) == len(state["asked"])


def test_experienced_mode_adds_role_questions_and_bank():
    profile = normalize_profile(
        {"name": "Ravi", "experience": [{"title": "Software Engineer", "company": "Infosys", "highlights": ["Cut API latency by 40%"]}]}
    )
    items = experience_questions(profile)
    assert "Software Engineer at Infosys" in items[0]["text"]
    assert "Cut API latency by 40%" in items[0]["cross_questions"][0]
    bank = bank_for_mode(load_bank(), "Experienced")
    assert any(q.topic == "system design" for q in bank)
    assert all(q.difficulty != "Easy" for q in bank if q.role != "Experienced")
    plan = plan_questions({**profile, "mode": "Experienced"}, bank, "Infosys", "Technical", "Medium", total=4, seed=1)
    assert plan[1].topic == "work experience"


def test_fresher_bank_leaves_out_experienced_questions():
    assert all(q.role != "Experienced" for q in bank_for_mode(load_bank(), "Fresher"))


NOTES = (
    "Normalization in DBMS removes redundancy. First normal form needs atomic values. Second normal form removes "
    "partial dependency on a composite key. Third normal form removes transitive dependency. "
    "A primary key uniquely identifies each row in a table and cannot be null. "
) * 3 + (
    "Polymorphism in Java lets one interface have many forms. Method overloading is compile time polymorphism, "
    "and method overriding is run time polymorphism through dynamic dispatch on the object type. "
) * 3


def test_notes_index_finds_the_right_chunk():
    index = notes.NotesIndex.from_files([("dbms.md", NOTES.encode())])
    assert len(index) >= 2
    hit = index.search("What is third normal form?", k=1)[0]
    assert "normal form" in hit["text"]
    assert notes.reference_for(index, "Explain method overriding in Java")
    assert notes.reference_for(index, "zebra giraffe") == []


def test_notes_questions_and_reference_reach_the_evaluator():
    index = notes.NotesIndex.from_files([("dbms.md", NOTES.encode())])

    class NotesLLM(ScoreLLM):
        def json(self, system, user, max_tokens=800):
            if system.startswith("You write interview questions"):
                return {"questions": [{"text": "What is third normal form?", "topic": "dbms"}]}
            return super().json(system, user, max_tokens)

    llm = NotesLLM([7])
    qs = notes.notes_questions(llm, index, ["normalization"], 2)
    assert qs[0]["source"] == "notes"
    plan = [{"text": qs[0]["text"], "kind": "bank", "source": "notes", "topic": "dbms", "project": "", "cross_questions": []}]
    app = build_graph(llm, Settings(), PROFILE, "Technical", intro_benchmark(PROFILE), notes_index=index)
    state = submit_answer(app, start_state(plan), "It removes transitive dependency", words_for("It removes transitive dependency"))
    assert "reference_notes" in llm.contexts[-1]
    assert state["turns"][0]["evaluation"]["from_notes"] is True


def test_question_queue_review_and_dedupe():
    store = Store(":memory:")
    qid = store.add_question("What is a deadlock?", company="TCS", topic="OS")
    assert qid and store.add_question("what is a  DEADLOCK") is None
    assert store.questions("pending")[0]["source"] == "user-submitted"
    store.review_question(qid, "approved", difficulty="Easy")
    bank = store.approved_bank()
    assert bank[0].text == "What is a deadlock?" and bank[0].difficulty == "Easy"


def test_harvest_extracts_dedupes_and_queues_pending():
    class HarvestLLM:
        def json(self, system, user, max_tokens=800):
            return {
                "questions": [
                    {"question": "What is the difference between an abstract class and an interface?", "company": "infosys", "round": "technical", "difficulty": "easy"},
                    {"question": "Explain the four pillars of OOP with examples please", "company": "TCS", "round": "Technical"},
                    {"question": "hi", "company": "TCS"},
                ]
            }

    store = Store(":memory:")
    store.add_question("Explain the four pillars of OOP with examples.", source="user-submitted")
    post = harvester.Post("My Infosys interview experience", "They asked me a lot of things " * 5, "https://example.com/p/1")
    result = harvester.harvest(HarvestLLM(), store, [], [post])
    assert result == {"posts": 1, "found": 2, "queued": 1}
    queued = [q for q in store.questions("pending") if q["source"] == "harvested"][0]
    assert queued["company"] == "Infosys" and queued["source_url"] == "https://example.com/p/1"


def test_parse_rss_and_atom_feeds():
    rss = "<rss><channel><item><title>TCS NQT interview</title><link>https://x.test/a</link><description>&lt;p&gt;They asked about joins&lt;/p&gt;</description></item></channel></rss>"
    atom = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Wipro</title><link href="https://x.test/b"/><content>OOP questions</content></entry></feed>'
    a = harvester.parse_feed(rss)[0]
    b = harvester.parse_feed(atom)[0]
    assert a.url == "https://x.test/a" and a.body == "They asked about joins"
    assert b.url == "https://x.test/b" and b.title == "Wipro"


def test_privacy_deletes_resume_and_transcripts(tmp_path, monkeypatch):
    from mockint import store as store_mod

    monkeypatch.setattr(store_mod, "CACHE_DIR", tmp_path)
    (tmp_path / "resume_abc.json").write_text("{}")
    store = Store(":memory:")
    uid = store.user("Asha", "Fresher")
    store.save_resume(uid, {"name": "Asha"}, {"points": []})
    turn = {"question": {"text": "Q", "kind": "bank"}, "transcript": "my answer", "evaluation": {}, "score": {"overall": 5}}
    store.save_session(uid, {"company": "TCS", "round": "HR", "difficulty": "Easy"}, [turn], {"overall": 5})
    assert store.saved_counts(uid) == {"resumes": 1, "sessions": 1, "transcripts": 1}
    store.delete_resumes(uid)
    store.delete_answers(uid)
    assert store.saved_counts(uid) == {"resumes": 0, "sessions": 1, "transcripts": 0}
    assert not list(tmp_path.glob("resume_*.json"))


def test_adaptive_keeps_questions_from_notes():
    bank = load_bank()
    plan = [
        {"text": "Tell me about yourself.", "kind": "intro", "source": "planner", "topic": "intro", "project": "", "cross_questions": []},
        {"text": "What is third normal form?", "kind": "bank", "source": "notes", "topic": "dbms", "project": "", "cross_questions": []},
    ]
    app = build_graph(ScoreLLM([9]), Settings(), PROFILE, "Technical", intro_benchmark(PROFILE))
    state = submit_answer(app, start_state(plan, adaptive.build_pool(bank, "TCS", ["Technical"]), "Medium"), "a", words_for("an answer"))
    assert state["current"]["text"] == "What is third normal form?" and state["level"] == "Hard"
