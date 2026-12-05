from copilot.latex.compile import prescan
from copilot.latex.convert import (
    extract_text_from_tex,
    header_tex,
    jake_preamble,
    model_from_extracted,
    render_cover_tex,
    render_template,
)
from copilot.latex.parser import is_native, parse_native
from copilot.schemas import CoverLetter, ExtractedEntry, ExtractedResume, ExtractedSkill


def _extracted() -> ExtractedResume:
    return ExtractedResume(
        name="Priya Nair", phone="+91 98765 43210", email="priya@example.com",
        links=["linkedin.com/in/priyanair", "github.com/priyanair"],
        entries=[
            ExtractedEntry(kind="experience", section="Experience", title="Software Engineer II",
                           organization="Quickcart", location="Bengaluru",
                           dates="Jul 2022 -- Present",
                           bullets=["Built services in Java handling 4K req/s & more",
                                    "Cut refunds 100% using C# _ok_"]),
            ExtractedEntry(kind="project", section="Projects", title="LedgerLite",
                           dates="2023", tech=["Go", "PostgreSQL"],
                           bullets=["Double-entry ledger in Go"]),
            ExtractedEntry(kind="education", section="Education", title="B.Tech in CS",
                           organization="NIT Calicut", location="Calicut", dates="2016 -- 2020"),
        ],
        skills=[ExtractedSkill(category="Languages", items=["Java", "Go", "C++"])],
    )


def test_model_from_extracted_ids_and_headings():
    m = model_from_extracted(_extracted())
    assert m.mode == "template"
    assert [e.id for e in m.entries] == ["exp1", "proj1", "edu1"]
    assert m.bullet("exp1_b2").text == "Cut refunds 100% using C# _ok_"
    assert m.entry("edu1").heading == {"school": "NIT Calicut", "location": "Calicut",
                                       "degree": "B.Tech in CS", "dates": "2016 -- 2020"}
    assert m.header["name"] == "Priya Nair"


def test_render_template_escapes_and_marks_bullets():
    m = model_from_extracted(_extracted())
    res = render_template(m)
    tex = res.tex
    assert r"\documentclass[a4paper,11pt]{article}" in tex
    assert "License : MIT" in tex
    assert r"\resumeItem{Cut refunds 100\% using C\# \_ok\_} % BID:exp1_b2" in tex
    assert r"\resumeItem{Built services in Java handling 4K req/s \& more} % BID:exp1_b1" in tex
    assert r"\resumeProjectHeading" in tex and r"\emph{Go, PostgreSQL}" in tex
    assert r"\textbf{Languages}{: Java, Go, C++}" in tex
    lines = tex.split("\n")
    for bid, (l1, _) in res.line_map.items():
        assert f"BID:{bid}" in lines[l1 - 1]
    assert set(res.line_map) == {"exp1_b1", "exp1_b2", "proj1_b1"}
    assert prescan(tex) is None


def test_rendered_template_parses_back_natively():
    m = model_from_extracted(_extracted())
    tex = render_template(m).tex
    assert is_native(tex)
    back = parse_native(tex)
    assert [b.text for b in back.all_bullets()] == [b.text for b in m.all_bullets()]
    assert back.entry("edu1").heading["school"] == "NIT Calicut"


def test_hidden_and_reordered_template():
    m = model_from_extracted(_extracted())
    e = m.entry("exp1")
    e.bullets[0].hidden = True
    e.bullets.reverse()
    tex = render_template(m).tex
    i_cut = tex.index("Cut refunds")
    i_built = tex.index("Built services")
    assert i_cut < i_built
    assert r"% \resumeItem{Built services" in tex


def test_header_tex_escapes_and_links():
    h = header_tex({"name": "A & B", "phone": "+1 555", "email": "a_b@x.com",
                    "links": "github.com/ab | https://site.io/x?y=1"})
    assert r"\scshape A \& B" in h
    assert r"\href{mailto:a_b@x.com}{\underline{a\_b@x.com}}" in h
    assert r"\href{https://github.com/ab}" in h
    assert h.startswith(r"\begin{center}")


def test_cover_letter_template_mode():
    m = model_from_extracted(_extracted())
    tex = render_cover_tex(m, CoverLetter(greeting="Dear Hiring Team,",
                                          paragraphs=["I build 100% reliable APIs & more.",
                                                      "Thanks."]), date="5 December 2026")
    assert r"\documentclass[a4paper,11pt]{article}" in tex
    assert r"I build 100\% reliable APIs \& more." in tex
    assert "5 December 2026" in tex and "Priya Nair" in tex
    assert prescan(tex) is None


def test_cover_letter_native_reuses_header(jake_tex):
    m = parse_native(jake_tex)
    tex = render_cover_tex(m, CoverLetter(greeting="Dear Ana,", paragraphs=["Hello."]),
                           date="1 Jan 2027")
    assert m.header_raw in tex
    assert r"\documentclass[a4paper,11pt]{article}" in tex
    assert tex.count(r"\begin{document}") == 1


def test_jake_preamble_has_no_document():
    p = jake_preamble()
    assert r"\begin{document}" not in p and r"\newcommand{\resumeItem}" in p


def test_extract_text_from_unknown_tex():
    tex = (r"\documentclass{article}\begin{document}\section{Work} \textbf{Acme} \\"
           "\n\\begin{itemize}\\item Built X \\& Y\n\\end{itemize}\\end{document}")
    text = extract_text_from_tex(tex)
    assert "Acme" in text and "Built X & Y" in text
