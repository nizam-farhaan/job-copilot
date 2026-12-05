from pathlib import Path

from ui.preview import pdf_to_png

ROOT = Path(__file__).resolve().parent.parent


def test_pdf_to_png():
    png = pdf_to_png((ROOT / "samples" / "case2" / "resume.pdf").read_bytes())
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 10_000
