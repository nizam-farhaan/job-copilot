from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="session")
def jake_tex() -> str:
    return (SAMPLES / "case1" / "resume.tex").read_text(encoding="utf-8")


def _tex_available() -> bool:
    from copilot.latex.compile import tex_available
    return tex_available()


needs_tex = pytest.mark.skipif(not _tex_available(),
                               reason="pdflatex not available (local or job-copilot-tex image)")
