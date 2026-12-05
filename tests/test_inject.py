from copilot.latex.inject import inject, set_a4
from copilot.latex.parser import parse_native


def test_no_changes_equals_source_except_paper(jake_tex):
    out = inject(parse_native(jake_tex)).tex
    assert out == jake_tex.replace(r"\documentclass[letterpaper,11pt]", r"\documentclass[a4paper,11pt]", 1)
    assert "letterpaper" not in out.split("\n")[7]


def test_set_a4_variants():
    assert set_a4(r"\documentclass{article}") == r"\documentclass[a4paper]{article}"
    assert set_a4(r"\documentclass[11pt]{article}") == r"\documentclass[a4paper,11pt]{article}"
    assert set_a4(r"\documentclass[a4paper,11pt]{article}") == r"\documentclass[a4paper,11pt]{article}"
    assert set_a4(r"\documentclass[11pt,letterpaper]{article}") == r"\documentclass[11pt,a4paper]{article}"
    assert set_a4("% \\documentclass[letterpaper]{x}\n\\documentclass[letterpaper]{article}") == \
        "% \\documentclass[letterpaper]{x}\n\\documentclass[a4paper]{article}"


def test_one_change_lands_in_place_escaped(jake_tex):
    m = parse_native(jake_tex)
    b = m.bullet("exp1_b3")
    b.text = "Visualized GitHub collaboration for 30% of R&D classes"
    b.changed = True
    out = inject(m).tex
    assert r"\resumeItem{Visualized GitHub collaboration for 30\% of R\&D classes}" in out
    assert "Explored ways to visualize GitHub collaboration" not in out
    # neighbours untouched
    assert r"\resumeItem{Developed a full-stack web application using Flask, React, PostgreSQL and Docker to analyze GitHub data}" in out
    # line count unchanged for a one-line edit
    assert out.count("\n") == jake_tex.count("\n")


def test_unchanged_bullet_keeps_inline_formatting(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("exp3_b2").text = "Built a Java game to test generated dungeons"
    out = inject(m).tex
    assert r"\emph{The Legend of Zelda}" in out


def test_hide_comments_out_macro(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("exp2_b2").hidden = True
    out = inject(m).tex
    assert r"% \resumeItem{Assess and troubleshoot computer problems" in out
    reparsed = parse_native(out).entry("exp2")
    assert [b.text for b in reparsed.bullets] == [
        "Communicate with managers to set up campus computers used on campus",
        "Maintain upkeep of computers, classroom equipment, and 200 printers across campus",
    ]
    assert out.count("\n") == jake_tex.count("\n")


def test_reorder_within_entry(jake_tex):
    m = parse_native(jake_tex)
    e = m.entry("exp1")
    e.bullets = [e.bullets[2], e.bullets[0], e.bullets[1]]
    out = inject(m).tex
    reparsed = parse_native(out).entry("exp1")
    assert [b.text for b in reparsed.bullets] == [
        "Explored ways to visualize GitHub collaboration in a classroom setting",
        "Developed a REST API using FastAPI and PostgreSQL to store data from learning management systems",
        "Developed a full-stack web application using Flask, React, PostgreSQL and Docker to analyze GitHub data",
    ]
    # other entries untouched
    assert [b.text for b in parse_native(out).entry("exp2").bullets] == \
        [b.text for b in m.entry("exp2").bullets]


def test_change_hide_reorder_together(jake_tex):
    m = parse_native(jake_tex)
    e = m.entry("proj1")
    e.bullets[0].text = "Built a full-stack Flask and React app serving a REST API"
    e.bullets[3].hidden = True
    e.bullets = [e.bullets[1], e.bullets[0], e.bullets[2], e.bullets[3]]
    out = inject(m).tex
    re_e = parse_native(out).entry("proj1")
    assert [b.text for b in re_e.bullets] == [
        "Implemented GitHub OAuth to get data from user\u2019s repositories",
        "Built a full-stack Flask and React app serving a REST API",
        "Visualized GitHub data to show collaboration",
    ]
    assert r"% \resumeItem{Used Celery and Redis for asynchronous tasks}" in out


def test_skills_and_tech_reorder(jake_tex):
    m = parse_native(jake_tex)
    s = m.skills[0]
    order = [6, 5, 4, 3, 2, 1, 0]
    s.items = [s.items[i] for i in order]
    s.items_raw = [s.items_raw[i] for i in order]
    p = m.entry("proj2")
    p.tech_raw = list(reversed(p.tech_raw))
    p.tech = list(reversed(p.tech))
    out = inject(m).tex
    assert r"\textbf{Languages}{: R, HTML/CSS, JavaScript, SQL (Postgres), C/C++, Python, Java}" in out
    assert r"\emph{Git, TravisCI, Maven, Java, Spigot API}" in out
    # unchanged skill lines identical
    assert r"\textbf{Libraries}{: pandas, NumPy, Matplotlib}" in out


def test_line_map_points_at_bullets(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("exp3_b5").text = "Wrote an 8-page paper"
    res = inject(m)
    lines = res.tex.split("\n")
    l1, l2 = res.line_map["exp3_b5"]
    assert r"\resumeItem{Wrote an 8-page paper}" in lines[l1 - 1]
    assert l1 == l2
