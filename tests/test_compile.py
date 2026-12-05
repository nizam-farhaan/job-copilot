import pytest
from pypdf import PdfReader
import io

from copilot.latex.compile import compile_tex, prescan
from copilot.latex.inject import inject
from copilot.latex.parser import parse_native
from tests.conftest import needs_tex

A4_W, A4_H = 595.28, 841.89


@pytest.mark.parametrize("body", [
    r"\immediate\write18{rm -rf /}",
    r"\write18{ls}",
    r"\input{/etc/passwd}",
    r"\input{../secret}",
    r"\input secret",
    r"\include{chapter}",
    r"\openin5=/etc/passwd",
    r"\catcode`\^^M=13",
    r"\directlua{os.execute('x')}",
    r"\InputIfFileExists{/etc/hosts}{}{}",
])
def test_prescan_refuses_dangerous(body):
    tex = "\\documentclass{article}\n\\begin{document}\n" + body + "\n\\end{document}\n"
    assert prescan(tex) is not None


def test_prescan_allows_glyphtounicode_and_comments(jake_tex):
    assert prescan(jake_tex) is None
    assert prescan("% \\write18{x}\n\\input{glyphtounicode}\n") is None


def test_refused_file_not_compiled():
    res = compile_tex("\\documentclass{article}\\begin{document}\\input{/etc/passwd}\\end{document}")
    assert not res.ok and res.refused and res.pdf is None


@needs_tex
def test_jake_sample_compiles_to_one_a4_page(jake_tex):
    res = compile_tex(inject(parse_native(jake_tex)).tex)
    assert res.ok, res.log[-2000:]
    assert res.page_count == 1
    page = PdfReader(io.BytesIO(res.pdf)).pages[0]
    assert abs(float(page.mediabox.width) - A4_W) < 1
    assert abs(float(page.mediabox.height) - A4_H) < 1
    text = page.extract_text()
    assert "Jake Ryan" in text and "Gitlytics" in text


@needs_tex
def test_compile_error_reports_line():
    tex = "\\documentclass{article}\n\\begin{document}\nok\n\\undefinedmacro\n\\end{document}\n"
    res = compile_tex(tex)
    assert not res.ok and res.error_line == 4
