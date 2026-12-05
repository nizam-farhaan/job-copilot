from copilot.latex.parser import (
    comment_mask,
    is_native,
    parse_native,
    read_arg,
    split_top_level,
    to_plain,
)


def test_jake_sample_is_native(jake_tex):
    assert is_native(jake_tex)


def test_entries_and_bullets(jake_tex):
    m = parse_native(jake_tex)
    assert [e.id for e in m.entries] == ["edu1", "edu2", "exp1", "exp2", "exp3", "proj1", "proj2"]
    counts = {e.id: len(e.bullets) for e in m.entries}
    assert counts == {"edu1": 0, "edu2": 0, "exp1": 3, "exp2": 3, "exp3": 6,
                      "proj1": 4, "proj2": 4}
    assert m.bullet("exp3_b2").text == "Developed a game in Java to test the generated dungeons"
    assert m.mode == "native" and m.source_tex == jake_tex


def test_commented_sample_block_ignored(jake_tex):
    m = parse_native(jake_tex)
    all_text = " ".join(b.text for b in m.all_bullets())
    assert "Apache Beam" not in all_text
    assert not any("Software Engineer I" == e.heading.get("title") for e in m.entries)


def test_newcommand_definitions_not_parsed_as_bullets(jake_tex):
    m = parse_native(jake_tex)
    assert not any("#1" in b.original_raw for b in m.all_bullets())


def test_education_vs_experience_arg_order(jake_tex):
    m = parse_native(jake_tex)
    edu = m.entry("edu1").heading
    assert edu == {"school": "Southwestern University", "location": "Georgetown, TX",
                   "degree": "Bachelor of Arts in Computer Science, Minor in Business",
                   "dates": "Aug. 2018 -- May 2021"}
    exp = m.entry("exp1").heading
    assert exp == {"title": "Undergraduate Research Assistant", "dates": "June 2020 -- Present",
                   "company": "Texas A&M University", "location": "College Station, TX"}


def test_escaped_ampersand_and_raw_kept(jake_tex):
    m = parse_native(jake_tex)
    e = m.entry("exp1")
    assert e.heading_raw[2] == r"Texas A\&M University"
    assert e.heading["company"] == "Texas A&M University"


def test_bullet_spans_point_at_source(jake_tex):
    m = parse_native(jake_tex)
    for b in m.all_bullets():
        a, z = b.span
        assert jake_tex[a:z] == b.original_raw
        ma, mz = b.macro_span
        assert jake_tex[ma:mz].startswith(r"\resumeItem{") and jake_tex[ma:mz].endswith("}")


def test_inline_formatting_to_plain(jake_tex):
    m = parse_native(jake_tex)
    b = m.bullet("exp3_b1")
    assert r"\emph{" in b.original_raw
    assert b.text.endswith("based off of The Legend of Zelda")


def test_projects_and_tech(jake_tex):
    m = parse_native(jake_tex)
    p = m.entry("proj1")
    assert p.heading == {"name": "Gitlytics", "dates": "June 2020 -- Present"}
    assert p.tech == ["Python", "Flask", "React", "PostgreSQL", "Docker"]
    a, z = p.tech_span
    assert jake_tex[a:z] == "Python, Flask, React, PostgreSQL, Docker"


def test_skills(jake_tex):
    m = parse_native(jake_tex)
    cats = [s.category for s in m.skills]
    assert cats == ["Languages", "Frameworks", "Developer Tools", "Libraries"]
    lang = m.skills[0]
    assert lang.items == ["Java", "Python", "C/C++", "SQL (Postgres)", "JavaScript", "HTML/CSS",
                          "R"]
    a, z = lang.span
    assert jake_tex[a:z] == "Java, Python, C/C++, SQL (Postgres), JavaScript, HTML/CSS, R"


def test_header(jake_tex):
    m = parse_native(jake_tex)
    assert m.header["name"] == "Jake Ryan"
    assert m.header["email"] == "jake@su.edu"
    assert m.header["phone"] == "123-456-7890"
    assert "linkedin.com/in/jake" in m.header["links"]
    assert m.header_raw.startswith(r"\begin{center}") and m.header_raw.endswith(r"\end{center}")


def test_read_arg_nested_and_escaped_braces():
    s = r"  {a {b} \{ c \} {d {e}}} rest"
    a, b, after = read_arg(s, 0)
    assert s[a:b] == r"a {b} \{ c \} {d {e}}"
    assert s[after:] == " rest"


def test_read_arg_skips_comments_between_args():
    s = "{one}% comment {not}\n  {two}"
    mask = comment_mask(s)
    _, _, after = read_arg(s, 0, mask)
    a, b, _ = read_arg(s, after, mask)
    assert s[a:b] == "two"


def test_comment_mask_escaped_percent():
    s = "50\\% done % real comment\nnext"
    mask = comment_mask(s)
    assert not mask[s.index("done")]
    assert mask[s.index("real")]
    assert not mask[s.index("next")]


def test_split_top_level_respects_parens():
    s = "SQL (Postgres, MySQL), Go , C++"
    assert [s[a:b] for a, b in split_top_level(s)] == ["SQL (Postgres, MySQL)", "Go", "C++"]


def test_to_plain():
    assert to_plain(r"Cut cost 30\% using \textbf{Go} \& \emph{k8s}") == \
        "Cut cost 30% using Go & k8s"
    assert to_plain(r"\href{https://x.y}{\underline{site}} $|$ \vspace{1pt} a\_b") == \
        "site | a_b"
    assert to_plain(r"a\textasciitilde{}b \textbackslash{} c") == "a~b \\ c"


def test_non_jake_file_is_not_native():
    tex = r"\documentclass{article}\begin{document}\section{X} hello \end{document}"
    assert not is_native(tex)


def test_subsubheading_inherits_company():
    tex = r"""
\section{Experience}
\resumeSubheading{Engineer II}{2022 -- Now}{Acme}{Pune}
\resumeItemListStart \resumeItem{Did A} \resumeItemListEnd
\resumeSubSubheading{Engineer I}{2020 -- 2022}
\resumeItemListStart \resumeItem{Did B} \resumeItemListEnd
"""
    m = parse_native(tex)
    assert [e.id for e in m.entries] == ["exp1", "exp2"]
    assert m.entry("exp2").heading["company"] == "Acme"
    assert m.bullet("exp2_b1").text == "Did B"
