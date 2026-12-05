import pytest

from copilot.latex.escape import escape, normalize_unicode
from copilot.latex.parser import to_plain


@pytest.mark.parametrize("raw,expected", [
    ("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_"),
    ("{", r"\{"), ("}", r"\}"),
    ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}"),
    ("\\", r"\textbackslash{}"),
    ("<", r"\textless{}"), (">", r"\textgreater{}"), ("|", r"\textbar{}"),
])
def test_each_special_character(raw, expected):
    assert escape(raw) == expected


def test_backslash_escaped_once_not_double():
    assert escape(r"\&") == r"\textbackslash{}\&"


def test_mixed_sentence():
    assert escape("Cut AWS cost 30% & saved $5K for R&D_team #1") == \
        r"Cut AWS cost 30\% \& saved \$5K for R\&D\_team \#1"


@pytest.mark.parametrize("raw,expected", [
    ("→", "->"), ("≥", ">="), ("•", "-"),
    ("“quoted”", '"quoted"'), ("it’s", "it's"), ("‘a’", "'a'"),
    ("2019–2021", "2019--2021"), ("a—b", "a---b"), ("…", "..."),
    ("a b", "a b"),
])
def test_unicode_map(raw, expected):
    assert normalize_unicode(raw) == expected


def test_unicode_then_escape():
    assert escape("latency ≥ 50% → fixed") == r"latency \textgreater{}= 50\% -\textgreater{} fixed"


def test_latin1_letters_kept_and_others_folded():
    assert normalize_unicode("café") == "café"
    assert normalize_unicode("Łódź") == "Lódz"


def test_newlines_flattened():
    assert escape("a\nb\r\nc") == "a b  c"


def test_round_trip_plain():
    s = "C++ & C# with 50% less ~cost^2 {x} \\ y_z $1"
    assert to_plain(escape(s)) == s
