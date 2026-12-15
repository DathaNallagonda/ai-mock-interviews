from mockint.config import Settings
from mockint import ui
from mockint.ui import highlight


def test_highlight_marks_fillers_and_escapes_html():
    out = highlight("Um so I built <app>, you know, uhh basically", Settings().fillers)
    assert out.count("<mark>") == 5
    assert "&lt;app&gt;" in out
    assert "<mark>you know</mark>" in out


def test_highlight_leaves_words_containing_fillers():
    out = highlight("Software is alike and umbrella", Settings().fillers)
    assert "<mark>" not in out


def test_gd_feed_marks_candidate_fillers_and_escapes_seats():
    turns = [
        {"speaker": "Moderator", "kind": "moderator", "text": "Topic is open."},
        {"speaker": "Arjun Reddy", "kind": "seat", "text": "Cash <is> dead."},
        {"speaker": "candidate", "kind": "candidate", "text": "Um I think basically no."},
    ]
    out = ui.gd_feed(turns, "Ananya Rao", ["um", "basically"])
    assert "Cash &lt;is&gt; dead." in out
    assert out.count("<mark>") == 2
    assert ">Ananya<" in out and ">Arjun<" in out
    assert ui.gd_feed([], "Ananya Rao", []) == ""


def test_gd_table_highlights_active_speaker():
    seats = [{"name": "Kavya Nair", "style": "data-driven"}]
    assert 'mi-plate on"><b>Kavya Nair' in ui.gd_table(seats, "Ananya Rao", "Kavya Nair")
    assert "mi-plate on you" in ui.gd_table(seats, "Ananya Rao", "candidate")
