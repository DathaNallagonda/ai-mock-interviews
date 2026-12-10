from mockint.config import Settings
from mockint.fluency import analyze, find_fillers, session_summary, to_words


def timed(text: str, start: float = 0.0, step: float = 0.4, gaps: dict[int, float] | None = None):
    words = []
    t = start
    for i, token in enumerate(text.split()):
        t += (gaps or {}).get(i, 0.0)
        words.append({"word": token, "start": round(t, 2), "end": round(t + step * 0.8, 2)})
        t += step
    return words


def test_counts_single_and_phrase_fillers():
    words = to_words(timed("so I mean the project was you know basically good"))
    labels = [label for _, _, label in find_fillers(words, Settings().fillers)]
    assert labels == ["so", "i mean", "you know", "basically"]


def test_hesitation_variants_are_fillers():
    words = to_words(timed("uhh ummm hmm the answer"))
    labels = [label for _, _, label in find_fillers(words, Settings().fillers)]
    assert labels == ["uh", "um", "um"]


def test_cluster_detected_within_one_sentence():
    raw = timed("um so basically I built uh an app. Then I tested it carefully.")
    report = analyze(raw, Settings())
    assert len(report.clusters) == 1
    assert report.clusters[0]["filler_count"] == 4
    assert report.worst_moments[0]["start"] == 0.0


def test_no_cluster_when_fillers_are_spread_out():
    raw = timed("um I built an app. So it worked well. Basically it was fine.")
    report = analyze(raw, Settings())
    assert report.clusters == []
    assert report.filler_count == 3


def test_rate_is_per_minute():
    raw = timed(" ".join(["um"] + ["word"] * 99), step=0.6)
    report = analyze(raw, Settings())
    assert 0.9 < report.fillers_per_minute < 1.1
    assert 95 < report.wpm < 105


def test_long_pause_flagged():
    raw = timed("I worked on a chatbot project", gaps={3: 3.5})
    report = analyze(raw, Settings())
    assert len(report.long_pauses) == 1
    assert report.long_pauses[0]["after_word"] == "on"


def test_high_filler_rate_lowers_score_and_flags():
    clean = analyze(timed("I built a web application using Python and Flask for my college"), Settings())
    messy = analyze(timed("um uh I um built uh a um web uh app um using uh Python um"), Settings())
    assert messy.score < clean.score
    assert any("filler rate" in flag for flag in messy.flags)


def test_empty_input():
    report = analyze([], Settings())
    assert report.word_count == 0
    assert report.score == 0.0


def test_session_summary_picks_worst_moments():
    a = analyze(timed("um so basically uh I did it."), Settings()).to_dict()
    b = analyze(timed("I did it well and on time."), Settings()).to_dict()
    summary = session_summary([a, b])
    assert summary["total_fillers"] == 4
    assert summary["worst_moments"][0]["answer_index"] == 0
