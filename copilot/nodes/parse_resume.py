"""parse_resume: .tex with Jake's macros -> native parse (code only).

Anything else (PDF, TXT, unknown-macro .tex, or a .tex the compiler would refuse)
-> extract text -> fast model -> ExtractedResume -> template-mode ResumeModel.
"""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

import io
from pathlib import PurePath

from pypdf import PdfReader

from copilot.config import settings
from copilot.latex.compile import prescan
from copilot.latex.convert import extract_text_from_tex, model_from_extracted, to_template_mode
from copilot.latex.inject import set_a4
from copilot.latex.parser import ParseError, is_native, parse_native
from copilot.llm import call_structured, data_block
from copilot.schemas import ExtractedResume, ResumeModel

SUPPORTED = {".tex", ".pdf", ".txt"}


class ResumeInputError(ValueError):
    pass


def input_kind(filename: str) -> str:
    ext = PurePath(filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise ResumeInputError("Upload a .tex, .pdf or .txt resume")
    return ext[1:]


def pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def structure_text(text: str, config: dict | None) -> ResumeModel:
    if len(text.strip()) < 50:
        raise ResumeInputError("Could not read text from the resume (is it a scanned image?)")
    ext = call_structured(config, "fast", ExtractedResume, "parse_resume",
                          resume=data_block("resume", text))
    model = model_from_extracted(ext)
    if not model.all_bullets():
        raise ResumeInputError("No bullet points found in the resume")
    return model


def parse(data: bytes, filename: str, config: dict | None = None) -> ResumeModel:
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise ResumeInputError(f"Resume file is larger than {settings.max_upload_mb} MB")
    kind = input_kind(filename)
    if kind == "tex":
        tex = decode(data).replace("\r\n", "\n")
        if is_native(tex):
            try:
                model = parse_native(tex)
            except ParseError:
                model = None
            if model is not None and model.all_bullets():
                if prescan(set_a4(tex)) is None:
                    return model
                # Jake's macros but unsafe to compile as-is: keep the parsed text,
                # render it with our own template instead of the user's file.
                return to_template_mode(model)
        return structure_text(extract_text_from_tex(tex), config)
    if kind == "pdf":
        return structure_text(pdf_text(data), config)
    return structure_text(decode(data), config)


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    return {"resume": parse(state["resume_bytes"], state.get("resume_filename", ""), config)}
