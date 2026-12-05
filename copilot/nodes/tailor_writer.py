"""tailor_writer: strong model -> EditPlan for rewrite_ids only; code validates and applies it.

Plan validation (LLD):
1. Drop edits for ids not in rewrite_ids, and any edit to a bullet edited by the user.
2. Orders must be exact permutations of the current lists, else that part is ignored.
   Bullets only move within their own entry.
3. Never hide every bullet of an entry.
4. Strip any LaTeX the model returns anyway, to plain text.
5. A bullet whose new text equals its current text is not marked changed.
"""
from __future__ import annotations

import json
import re

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.schemas import EditPlan, JDAnalysis, OrderItem, ResumeModel


# ------------------------------------------------------------------ plain text guard
def strip_latex(text: str) -> str:
    t = re.sub(r"\\[A-Za-z]+\*?", " ", text or "")   # \commands
    t = re.sub(r"\\(.)", r"\1", t)                      # \& -> &, \% -> %
    t = t.replace("{", "").replace("}", "").replace("\\", "")
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _canon(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip()
    return t.rstrip(".;").strip()


def same_text(a: str, b: str) -> bool:
    """Equal apart from whitespace, a trailing period and curly vs straight apostrophes."""
    return _canon(a) == _canon(b)


def match_style(new: str, original: str) -> str:
    """Keep the original's trailing-period style (Jake's bullets usually have none)."""
    if new.endswith(".") and not original.rstrip().endswith(".") and not new.endswith(".."):
        return new[:-1].rstrip()
    return new


# ------------------------------------------------------------------ prompt payloads
def resume_structure(resume: ResumeModel) -> str:
    data = {
        "entries": [{"id": e.id, "kind": e.kind, "heading": e.heading,
                     "bullet_ids": [b.id for b in e.bullets], "tech": e.tech}
                    for e in resume.entries],
        "skills": [{"category": s.category, "items": s.items} for s in resume.skills],
    }
    return data_block("resume_structure", json.dumps(data, ensure_ascii=False, indent=1))


def bullets_payload(resume: ResumeModel, ids: list[str]) -> str:
    items = []
    for bid in ids:
        b = resume.bullet(bid)
        item = {"id": b.id, "entry_id": resume.entry_of(b.id).id,
                "original_text": b.original_text}
        if b.text != b.original_text:
            item["current_text"] = b.text
        if b.fact_status == "failed" and b.fact_issue:
            item["checker_issue"] = b.fact_issue
        items.append(item)
    return data_block("bullets_to_rewrite", json.dumps(items, ensure_ascii=False, indent=1))


def jd_payload(jd: JDAnalysis) -> str:
    return data_block("job_analysis", jd.model_dump_json(indent=1))


# ------------------------------------------------------------------ validation + apply
def _perm(order: list[str], current: list[str]) -> bool:
    return len(order) == len(current) and sorted(order) == sorted(current)


def _orders(items: list[OrderItem]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for it in items:
        out.setdefault(it.key, it.order)   # first one wins
    return out


def apply_plan(resume: ResumeModel, plan: EditPlan, rewrite_ids: list[str],
               order_by_relevance: bool = False) -> tuple[ResumeModel, list[str]]:
    m = resume.model_copy(deep=True)
    allowed = set(rewrite_ids)
    notes: list[str] = []

    # A bullet sent back after failing the check starts again from its original;
    # if the writer returns nothing for it, the original stands.
    for bid in rewrite_ids:
        b = m.bullet(bid)
        if b.fact_status == "failed":
            b.text, b.changed = b.original_text, False

    for edit in plan.bullet_edits:
        if edit.id not in allowed:
            continue                                   # rule 1
        try:
            b = m.bullet(edit.id)
        except KeyError:
            continue
        if b.edited_by_user:
            continue                                   # rule 1
        b.relevance = max(0.0, min(1.0, edit.relevance))
        if edit.new_text is not None:
            new = match_style(strip_latex(edit.new_text), b.original_text)   # rule 4
            if same_text(new, b.original_text):
                new = b.original_text                  # punctuation-only edit: keep original
            if new and new != b.text:                  # rule 5
                b.text = new
                b.changed = new != b.original_text
                b.fact_status = "unchecked"
                b.fact_issue = None
            elif new == b.original_text:
                b.changed = False
        if edit.hide and not b.hidden:
            entry = m.entry_of(b.id)
            if sum(1 for x in entry.bullets if not x.hidden) > 1:   # rule 3
                b.hidden = True
                notes.append(f"{b.id}: hidden as less relevant")

    # rule 2: orders must be exact permutations
    ordered: set[str] = set()
    for eid, order in _orders(plan.entry_order).items():
        try:
            e = m.entry(eid)
        except KeyError:
            continue
        current = [b.id for b in e.bullets]
        if _perm(order, current):
            ordered.add(eid)
            if order != current:
                by_id = {b.id: b for b in e.bullets}
                e.bullets = [by_id[i] for i in order]
    if order_by_relevance:
        # The writer scored every bullet; when it sent no valid order for an entry,
        # put the most relevant bullets first (stable, within the entry only).
        for e in m.entries:
            if e.id in ordered or len(e.bullets) < 2:
                continue
            if any(b.edited_by_user or b.id not in allowed for b in e.bullets):
                continue                     # never rearrange around the user's own bullets
            new = sorted(e.bullets, key=lambda b: -round(b.relevance, 1))
            if [b.id for b in new] != [b.id for b in e.bullets]:
                e.bullets = new
                notes.append(f"{e.id}: most relevant bullets moved to the top")
    for cat, order in _orders(plan.skills_order).items():
        line = next((s for s in m.skills if s.category == cat), None)
        if line and _perm(order, line.items) and order != line.items:
            raw = dict(zip(line.items, line.items_raw or line.items))
            line.items = list(order)
            line.items_raw = [raw[i] for i in order]
    for eid, order in _orders(plan.project_tech_order).items():
        try:
            e = m.entry(eid)
        except KeyError:
            continue
        if e.tech and _perm(order, e.tech) and order != e.tech:
            raw = dict(zip(e.tech, e.tech_raw or e.tech))
            e.tech = list(order)
            e.tech_raw = [raw[t] for t in order]
    return m, notes


# ------------------------------------------------------------------ node
def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    resume: ResumeModel = state["resume"]
    rewrite_ids = [i for i in state.get("rewrite_ids", [])
                   if not resume.bullet(i).edited_by_user]
    if not rewrite_ids:
        return {}
    retrying = bool(state.get("retry_counts")) and any(
        resume.bullet(i).fact_status == "failed" for i in rewrite_ids)
    plan = call_structured(
        config, "strong", EditPlan, "tailor_writer",
        mode="retry" if retrying else "full",
        job_analysis=jd_payload(state["jd"]),
        revision_instruction=state.get("revision_instruction") or "",
        resume_structure=resume_structure(resume),
        bullets_to_rewrite=bullets_payload(resume, rewrite_ids),
    )
    if retrying:
        plan = plan.model_copy(update={"entry_order": [], "skills_order": [],
                                       "project_tech_order": []})
    new_resume, notes = apply_plan(resume, plan, rewrite_ids, order_by_relevance=not retrying)
    log = list(state.get("change_log") or []) + list(plan.change_log) + notes
    return {"resume": new_resume, "change_log": log}
