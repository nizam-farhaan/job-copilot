"""Generate samples/case2/resume.pdf from samples/case2/resume_source.txt (A4, 1 page).

Usage: python scripts/make_sample_pdf.py [source.txt] [out.pdf]
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "samples" / "case2" / "resume_source.txt"
OUT = ROOT / "samples" / "case2" / "resume.pdf"

MARGIN = 18 * mm
FONT, BOLD = "Helvetica", "Helvetica-Bold"
SIZE, LEADING = 10, 13


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if stringWidth(trial, font, size) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def make_pdf(src: Path = SRC, out: Path = OUT) -> Path:
    lines = src.read_text(encoding="utf-8").splitlines()
    page_w, page_h = A4
    width = page_w - 2 * MARGIN
    c = canvas.Canvas(str(out), pagesize=A4, invariant=1)  # invariant -> reproducible bytes
    c.setTitle("Resume")
    y = page_h - MARGIN

    def draw(text: str, font: str = FONT, size: float = SIZE, indent: float = 0, centered=False):
        nonlocal y
        for i, ln in enumerate(_wrap(text, font, size, width - indent)):
            c.setFont(font, size)
            if centered:
                c.drawCentredString(page_w / 2, y, ln)
            else:
                c.drawString(MARGIN + indent + (8 if i and indent else 0), y, ln)
            y -= size * 1.3

    for idx, raw in enumerate(lines):
        line = raw.rstrip()
        if not line:
            y -= LEADING * 0.4
            continue
        if idx == 0:
            draw(line, BOLD, 18, centered=True)
            y -= 2
        elif idx == 1:
            draw(line, FONT, 9.5, centered=True)
        elif line.isupper():
            y -= 3
            draw(line, BOLD, 11)
            c.setLineWidth(0.5)
            c.line(MARGIN, y + 9, page_w - MARGIN, y + 9)
            y -= 1
        elif line.startswith("- "):
            draw("• " + line[2:], FONT, SIZE, indent=10)
        else:
            draw(line, BOLD if ("—" in line or "|" in line) else FONT, SIZE)
    c.showPage()
    c.save()
    return out


if __name__ == "__main__":
    args = [Path(a) for a in sys.argv[1:3]]
    path = make_pdf(*args)
    print(f"wrote {path}")
