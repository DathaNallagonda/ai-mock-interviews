from mockint.config import Settings
from mockint.ui import highlight


def test_highlight_marks_fillers_and_escapes_html():
    out = highlight("Um so I built <app>, you know, uhh basically", Settings().fillers)
    assert out.count("<mark>") == 5
    assert "&lt;app&gt;" in out
    assert "<mark>you know</mark>" in out


def test_highlight_leaves_words_containing_fillers():
    out = highlight("Software is alike and umbrella", Settings().fillers)
    assert "<mark>" not in out
