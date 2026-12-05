"""Render page 1 of a PDF to PNG for st.image (browsers often block data-URL PDFs)."""
from __future__ import annotations

import io

import pypdfium2 as pdfium


def pdf_to_png(pdf: bytes, scale: float = 2.0, page: int = 0) -> bytes:
    doc = pdfium.PdfDocument(pdf)
    try:
        image = doc[page].render(scale=scale).to_pil()
    finally:
        doc.close()
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()
