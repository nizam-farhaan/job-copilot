"""Stage functions for app.py: upload -> running -> review -> (running) -> results.

Everything that must survive a rerun lives in st.session_state. The Gemini key
is kept only there and passed to the graph through config, never into state.
"""
from __future__ import annotations

import hashlib
import os
import re
import time
import uuid
from pathlib import Path

import streamlit as st
from langgraph.types import Command

from copilot import tracing
from copilot.config import settings
from copilot.graph import build_graph
from copilot.latex.render import render_resume
from copilot.nodes import analyze_jd, cover_letter
from copilot.nodes.human_review import apply_decision
from copilot.schemas import ResumeModel
from copilot.services.fetch import safe_fetch
from copilot.services.keys import friendly_error, reserve_fallback_run, shared_key, validate_key
from copilot.services.scoring import display_skill, gap_options, normalize
from ui.preview import pdf_to_png

FAKE = os.environ.get("COPILOT_FAKE_LLM") == "1"     # offline demo / UI tests
CSS = (Path(__file__).parent / "styles.css").read_text(encoding="utf-8")

NODES = [
    ("fetch_jd", "Read the job post"),
    ("parse_resume", "Parse your resume"),
    ("analyze_jd", "Analyse the job"),
    ("gap_finder", "Find skill gaps"),
    ("tailor_writer", "Rewrite bullets"),
    ("fact_checker", "Fact-check every change"),
    ("render", "Render the 1-page PDF"),
    ("human_review", "Your review"),
    ("cover_letter", "Write the cover letter"),
    ("interview_prep", "Build the interview brief"),
    ("recruiter_message", "Draft the recruiter message"),
]
STEPS = [("upload", "Upload"), ("review", "Review"), ("results", "Results")]
PRIVACY = "Your resume is processed for this session only and never stored."


# ------------------------------------------------------------------ session
def init_state() -> None:
    ss = st.session_state
    if "thread_id" not in ss:
        ss.thread_id = str(uuid.uuid4())
        ss.stage = "upload"
        ss.graph = build_graph()
        ss.progress = {}
        ss.review_round = 0
        ss.reviewed_once = False
        ss.error = None
        ss.payload = None
        ss.key_source = None
        ss.started_at = None
        if FAKE:
            from copilot.fake_llm import fake_factory
            ss.llm_factory = fake_factory()[0]


def start_over() -> None:
    keep = {"fallback_runs"}                 # the per-session cap survives "Start over"
    for k in list(st.session_state.keys()):
        if k not in keep:
            del st.session_state[k]


def graph_config() -> dict:
    ss = st.session_state
    cfg = {"thread_id": ss.thread_id, "api_key": ss.get("api_key", "")}
    if ss.get("llm_factory") is not None:
        cfg["llm_factory"] = ss.llm_factory
    return {"configurable": cfg}


def resolve_key() -> tuple[str | None, str | None, str | None]:
    """(api_key, source, error). Source is 'user', 'fallback' or 'fake'."""
    user = (st.session_state.get("user_api_key") or "").strip()
    if user:
        return user, "user", None
    if FAKE:
        return "", "fake", None
    if shared_key():
        return shared_key(), "fallback", None
    return None, None, "Add your Gemini API key to start (free at aistudio.google.com)."


def inject_css() -> None:
    st.html(f"<style>{CSS}</style>")


# ------------------------------------------------------------------ sidebar
def sidebar() -> None:
    ss = st.session_state
    with st.sidebar:
        st.html('<div class="brand">Tailor<span class="mark">.</span></div>')
        current = {"upload": 0, "running": 1 if ss.reviewed_once else 0, "review": 1,
                   "results": 2}[ss.stage]
        for i, (_, label) in enumerate(STEPS):
            if i < current:
                st.markdown(f":material/check_circle: {i + 1}. {label} — done")
            elif i == current:
                st.markdown(f":material/radio_button_checked: **{i + 1}. {label}** — now")
            else:
                st.markdown(f":material/radio_button_unchecked: {i + 1}. {label}")
        values = current_values()
        if values.get("score_before") is not None and values.get("jd") is not None:
            before = values["score_before"]
            after = values.get("score_after")
            if after is not None:
                st.metric("Match score", f"{after:.1f}", delta=f"{after - before:+.1f} from {before:.1f}")
            else:
                st.metric("Match score (before)", f"{before:.1f}")
        st.divider()
        st.html('<div class="dot-ok">Never invents experience</div>')
        st.caption(PRIVACY)
        if ss.stage != "upload":
            st.button("Start over", icon=":material/restart_alt:", on_click=start_over,
                      key="start_over", width="stretch")


def current_values() -> dict:
    ss = st.session_state
    try:
        return ss.graph.get_state(graph_config()).values or {}
    except Exception:  # noqa: BLE001 - no checkpoint yet
        return {}


# ------------------------------------------------------------------ right panel
def progress_panel(live: bool = False) -> dict:
    """Agent checklist. Returns placeholders (node -> st.empty) when live."""
    st.markdown("**Agent activity**")
    holders = {}
    for node, label in NODES:
        holders[node] = st.empty()
        _progress_row(holders[node], node, label)
    if not live and st.session_state.get("progress"):
        retries = sum((current_values().get("retry_counts") or {}).values())
        st.caption(f"Fact-check retries this round: {retries}")
    return holders


def _progress_row(holder, node: str, label: str, running: bool = False) -> None:
    n = st.session_state.progress.get(node, 0)
    if n:
        extra = f" ×{n}" if n > 1 else ""
        holder.markdown(f":material/check_circle: {label}{extra} — done")
    elif running:
        holder.markdown(f":material/progress_activity: {label} — working")
    else:
        holder.markdown(f":material/radio_button_unchecked: {label} — waiting")


# ------------------------------------------------------------------ upload
def upload_stage() -> None:
    ss = st.session_state
    main, right = st.columns([3, 1], gap="large")
    with right:
        progress_panel()
    with main:
        st.html('<div class="hero">Land the job. With your <span class="mark">real</span> '
                'experience.</div><div class="hero-sub">Tailor. rewrites only what is already '
                'true on your resume, proves it with a fact-check, and lets you review every '
                'change before anything is final.</div>')
        if ss.error:
            st.error(ss.error, title="That didn't work")
        with st.container(border=True, key="card_upload"):
            st.html('<span class="pill">TEX</span><span class="pill">PDF</span>'
                    '<span class="pill">TXT</span>')
            up = st.file_uploader("Your resume", type=["tex", "pdf", "txt"], key="resume_file",
                                  help="Jake's Resume .tex works best. Max 2 MB.")
            with st.container(horizontal=True, vertical_alignment="bottom"):
                st.text_input("Job post URL", key="job_url", placeholder="https://...",
                              width="stretch")
                st.button("Check job", key="check_job", on_click=check_job,
                          icon=":material/travel_explore:")
            if ss.get("jd_preview"):
                st.success(ss.jd_preview, icon=":material/work:")
            if ss.get("fetch_reason"):
                st.warning(f"Couldn't read that page: {ss.fetch_reason}. Paste the job "
                           "description below.", icon=":material/content_paste:")
            with st.expander("Paste the job description",
                             expanded=bool(ss.get("fetch_reason")) or not ss.get("jd_fetched"),
                             icon=":material/description:"):
                st.text_area("Job description", key="jd_paste", height=200,
                             label_visibility="collapsed",
                             placeholder="Paste the full job description here")
            c1, c2 = st.columns(2, vertical_alignment="bottom")
            with c1:
                st.text_input("Recruiter name (optional)", key="recruiter_name")
            with c2:
                st.segmented_control("Message tone", ["formal", "friendly"], default="formal",
                                     key="tone", required=True,
                                     format_func=str.capitalize)
            st.text_input("Gemini API key (optional)", key="user_api_key", type="password",
                          help="Used only for this session and never stored. Leave empty to "
                               "use the shared key (limited runs).")
            jd = final_jd()
            ready = up is not None and len(jd) >= settings.min_jd_chars
            if up is not None and not ready:
                st.caption(f"Add a job description (at least {settings.min_jd_chars} "
                           "characters) or check a job URL to continue.")
            st.button("Tailor my resume", type="primary", key="tailor", disabled=not ready,
                      on_click=start_run, icon=":material/auto_awesome:", width="stretch")


def final_jd() -> str:
    ss = st.session_state
    pasted = (ss.get("jd_paste") or "").strip()
    if len(pasted) >= settings.min_jd_chars:
        return pasted[: settings.max_jd_chars]
    return (ss.get("jd_fetched") or "")[: settings.max_jd_chars]


def check_job() -> None:
    ss = st.session_state
    ss.jd_preview = ss.fetch_reason = None
    ss.jd_fetched = ""
    url = (ss.get("job_url") or "").strip()
    if not url:
        ss.fetch_reason = "add a URL first"
        return
    res = safe_fetch(url)
    if not res.ok:
        ss.fetch_reason = res.reason
        return
    ss.jd_fetched = res.text
    label = res.title or "Job found"
    key, source, _ = resolve_key()
    if key is not None:
        try:
            cfg = {"configurable": {"api_key": key, "llm_factory": ss.get("llm_factory")}}
            jd = analyze_jd.analyze(res.text, cfg)
            label = jd.role + (f" · {jd.company}" if jd.company else "")
        except Exception:  # noqa: BLE001 - the title is a fine fallback
            pass
    ss.jd_preview = label


def start_run() -> None:
    ss = st.session_state
    ss.error = None
    up = ss.get("resume_file")
    if up is None:
        ss.error = "Upload a resume first."
        return
    key, source, err = resolve_key()
    if err:
        ss.error = err
        return
    if source == "user":
        digest = hashlib.sha256(key.encode()).hexdigest()
        if ss.get("validated_key") != digest:
            ok, reason = validate_key(key, ss.get("llm_factory"))
            if not ok:
                ss.error = reason
                return
            ss.validated_key = digest
    elif source == "fallback":
        ok, reason = reserve_fallback_run(ss)
        if not ok:
            ss.error = reason
            return
    ss.api_key, ss.key_source = key, source
    ss.resume_name = up.name
    ss.thread_id = str(uuid.uuid4())              # fresh run, fresh checkpoint thread
    ss.payload = {
        "resume_bytes": up.getvalue(), "resume_filename": up.name,
        "job_url": (ss.get("job_url") or "").strip() or None, "jd_text": final_jd(),
        "recruiter_name": (ss.get("recruiter_name") or "").strip() or None,
        "tone": ss.get("tone") or "formal",
    }
    ss.progress = {}
    ss.reviewed_once = False
    ss.started_at = time.perf_counter()
    ss.stage = "running"


# ------------------------------------------------------------------ running
def running_stage() -> None:
    ss = st.session_state
    main, right = st.columns([3, 1], gap="large")
    with right:
        holders = progress_panel(live=True)
    with main:
        title = "Applying your review…" if ss.reviewed_once else "Tailoring your resume…"
        st.html(f'<div class="hero" style="font-size:2.4rem">{title}</div>')
        st.caption("Each agent ticks off on the right as it finishes. This usually takes "
                   "under two minutes.")
        with st.spinner("Agents at work", show_time=True):
            next_stage = _stream(holders)
    ss.stage = next_stage
    st.rerun()


def _stream(holders) -> str:
    ss = st.session_state
    labels = dict(NODES)
    payload = ss.payload
    ss.payload = None
    kind = Path(ss.get("resume_name") or "x.txt").suffix.lstrip(".")
    tracker = tracing.RunTracking(ss.thread_id, ss.get("key_source") or "unknown", kind)
    config = tracker.config(graph_config()["configurable"])
    try:
        for chunk in ss.graph.stream(payload, config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                ss.review_round += 1
                ss.reviewed_once = True
                ss.preview_for = None
                return "review"
            for node in chunk:
                ss.progress[node] = ss.progress.get(node, 0) + 1
                if node in holders:
                    _progress_row(holders[node], node, labels[node])
        tracing.attach_numbers(tracker.run_id, current_values())
        ss.trace_url = tracker.trace_url()
        return "results"
    except Exception as exc:  # noqa: BLE001 - user sees a short message, not a trace
        ss.error = friendly_error(exc, ss.get("key_source") or "fallback")
        if ss.reviewed_once:
            ss.retry_after_error = True
            return "review"
        return "upload"


# ------------------------------------------------------------------ review
def review_stage() -> None:
    ss = st.session_state
    values = current_values()
    resume: ResumeModel | None = values.get("resume")
    if resume is None:
        ss.stage = "upload"
        st.rerun()
    rnd = ss.review_round
    if ss.get("preview_for") != rnd:          # fresh graph render for this round
        ss.preview_for = rnd
        ss.preview_pdf = values.get("pdf")
        ss.preview_notes = list(values.get("render_notes") or [])
        ss.preview_pages = values.get("page_count") or 0

    main, right = st.columns([3, 2], gap="large")
    with main:
        st.html('<div class="hero" style="font-size:2.4rem">Review every change</div>')
        if ss.error:
            st.error(ss.error, title="That didn't work")
            if ss.get("retry_after_error"):
                st.button("Try again", key="retry_run", on_click=_retry_run,
                          icon=":material/refresh:")
        st.caption("Edit any bullet in your own words, hide what doesn't fit, then approve. "
                   "Bullets you edit are trusted and never touched by the agents again.")
        for e in resume.entries:
            if not e.bullets:
                continue
            with st.container(border=True, key=f"card_{e.id}_{rnd}"):
                st.markdown(f"**{_heading(e)}**")
                for b in e.bullets:
                    _bullet_editor(b, rnd)
        _gap_skills_picker(values, rnd)
        log = values.get("change_log") or []
        if log:
            with st.expander("What the writer changed", icon=":material/history:"):
                for line in log:
                    st.markdown(f"- {line}")
        with st.container(border=True, key=f"card_actions_{rnd}"):
            st.text_input("Ask the agent to revise", key=f"instr_{rnd}",
                          placeholder="e.g. Put more weight on API design and testing")
            with st.container(horizontal=True):
                st.button("Re-render", key=f"rerender_{rnd}", on_click=_rerender,
                          icon=":material/refresh:")
                st.button("Ask agent to revise", key=f"revise_{rnd}", on_click=_submit,
                          args=("revise",), disabled=not (ss.get(f"instr_{rnd}") or "").strip(),
                          icon=":material/edit_note:")
                st.button("Approve", key=f"approve_{rnd}", type="primary", on_click=_submit,
                          args=("approve",), icon=":material/check:")
    with right:
        st.markdown("**Live preview**")
        if ss.preview_pdf:
            st.image(pdf_to_png(ss.preview_pdf), width="stretch",
                     alt="Preview of page 1 of your tailored resume")
            pages = ss.preview_pages
            st.caption(f"{pages} page{'s' if pages != 1 else ''} · A4")
        else:
            st.warning("No PDF preview yet: the LaTeX compiler isn't available here.",
                       icon=":material/picture_as_pdf:")
        for note in ss.preview_notes:
            st.caption(f":material/info: {note}")
        st.divider()
        progress_panel()


def _gap_skills_picker(values: dict, rnd: int) -> None:
    """Missing job skills the user can add themselves ("I have this"). The AI never adds them."""
    options = gap_options(values.get("missing") or [])
    already = {normalize(i) for s in values["resume"].skills if s.added_by_user for i in s.items}
    options = [o for o in options if o not in already]
    if not options:
        return
    must = {normalize(x) for m in values["jd"].must_have for x in [m, *m.split(" or ")]}
    with st.container(border=True, key=f"card_gaps_{rnd}"):
        st.markdown("**Skills the job asks for that aren't on your resume**")
        st.caption("Tick only the ones you genuinely have: they'll be added to your skills section "
                   "as an *Additional* line, and interviewers can ask about anything on the page. "
                   "Everything you leave unticked goes into a learning plan in your interview prep.")
        st.pills("Skills I have", options, selection_mode="multi", key=f"addskills_{rnd}",
                 format_func=lambda o: display_skill(o) + (" · must-have" if o in must else ""))


def _heading(e) -> str:
    h = e.heading
    if e.kind == "project":
        return f"{h.get('name', '')} · {h.get('dates', '')}"
    if e.kind == "education":
        return f"{h.get('school', '')} · {h.get('degree', '')}"
    return " · ".join(x for x in (h.get("title"), h.get("company"), h.get("dates")) if x)


def _bullet_editor(b, rnd: int) -> None:
    with st.container(horizontal=True, gap="small"):
        if b.edited_by_user:
            st.badge("Edited by you", icon=":material/person:", color="violet")
        elif b.fact_status == "reverted":
            st.badge("Reverted to original", icon=":material/undo:", color="orange",
                     help=b.fact_issue or None)
        elif b.changed:
            st.badge("Changed", icon=":material/edit:", color="blue")
            if b.fact_status == "passed":
                st.badge("Fact-checked", icon=":material/verified:", color="green")
        if b.hidden:
            st.badge("Hidden", icon=":material/visibility_off:", color="gray")
    st.text_area(f"Bullet {b.id}", value=b.text, key=f"txt_{b.id}_{rnd}", height=68,
                 label_visibility="collapsed")
    if b.changed and b.text != b.original_text:
        st.caption(f"Original: {b.original_text}")
    st.toggle("Hide this bullet", value=b.hidden, key=f"hide_{b.id}_{rnd}")


def _decision(action: str) -> dict:
    ss = st.session_state
    rnd = ss.review_round
    resume: ResumeModel = current_values()["resume"]
    edits, hide, unhide = {}, [], []
    for b in resume.all_bullets():
        txt = ss.get(f"txt_{b.id}_{rnd}")
        if txt is not None and " ".join(txt.split()) != b.text:
            edits[b.id] = txt
        hidden = ss.get(f"hide_{b.id}_{rnd}")
        if hidden is True and not b.hidden:
            hide.append(b.id)
        elif hidden is False and b.hidden:
            unhide.append(b.id)
    instruction = (ss.get(f"instr_{rnd}") or "").strip() or None
    return {"action": action, "edits": edits, "hide": hide, "unhide": unhide,
            "instruction": instruction, "add_skills": list(ss.get(f"addskills_{rnd}") or [])}


def _rerender() -> None:
    ss = st.session_state
    values = current_values()
    model, _ = apply_decision(values["resume"], _decision("approve"),
                              allowed_skills=gap_options(values.get("missing") or []))
    try:
        res = render_resume(model)
        ss.preview_pdf, ss.preview_pages, ss.preview_notes = res.pdf, res.page_count, res.notes
    except RuntimeError as exc:
        ss.preview_notes = [str(exc)]


def _submit(action: str) -> None:
    ss = st.session_state
    ss.error = None
    ss.retry_after_error = False
    ss.payload = Command(resume=_decision(action))
    ss.stage = "running"


def _retry_run() -> None:
    ss = st.session_state
    ss.error = None
    ss.retry_after_error = False
    ss.payload = None                 # continue from the last checkpoint
    ss.stage = "running"


# ------------------------------------------------------------------ results
def results_stage() -> None:
    ss = st.session_state
    values = current_values()
    main, right = st.columns([3, 1], gap="large")
    with main:
        st.html('<div class="hero" style="font-size:2.6rem">Your application is '
                '<span class="mark">ready</span>.</div>')
        if ss.error:
            st.error(ss.error, title="That didn't work")
        before, after = values.get("score_before", 0.0), values.get("score_after", 0.0)
        p_before = values.get("prominence_before", 0.0)
        p_after = values.get("prominence_after", p_before)
        with st.container(horizontal=True):
            st.metric("Skill coverage", f"{after:.1f}", delta=f"{after - before:+.1f} from {before:.1f}",
                      border=True, delta_color="off",
                      help="Share of the job's skills found anywhere on your resume (must-have "
                           "counts double). Tailoring never adds skills, so this rarely moves.")
            st.metric("Skill prominence", f"{p_after:.1f}",
                      delta=f"{p_after - p_before:+.1f} from {p_before:.1f}", border=True,
                      help="How visibly the job's skills appear: early bullets count most, the "
                           "skills list least. Reordering and precise wording raise it.")
        matched, missing = values.get("matched") or [], values.get("missing") or []
        resume_ = values.get("resume")
        added = {normalize(i) for s in (resume_.skills if resume_ else []) if s.added_by_user
                 for i in s.items}
        if matched or missing:
            st.markdown("**Skills the job asks for**")
            with st.container(horizontal=True, gap="small"):
                for s in matched:
                    if any(normalize(a) == s or a in s.split(" or ") for a in added):
                        st.badge(f"Added by you: {display_skill(s)}", icon=":material/person_add:",
                                 color="violet")
                    else:
                        st.badge(f"Have: {display_skill(s)}", icon=":material/check:", color="green")
                for s in missing:
                    st.badge(f"To learn: {display_skill(s)}", icon=":material/school:", color="gray")
            if missing:
                st.caption("Skills marked *To learn* have a study plan at the end of your "
                           "interview prep.")
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            _resume_card(values)
            _prep_card(values)
        with c2:
            _cover_card(values)
            _message_card(values)
    with right:
        _summary(values)


def _resume_card(values: dict) -> None:
    with st.container(border=True, key="card_resume"):
        st.html('<span class="tile tile-lavender">Resume</span> <span class="pill">PDF</span>'
                '<span class="pill">TEX</span>')
        pdf = values.get("pdf")
        if pdf:
            st.image(pdf_to_png(pdf), width="stretch", alt="Page 1 of your tailored resume")
            st.download_button("Download PDF", pdf, file_name="resume.pdf",
                               mime="application/pdf", key="dl_resume_pdf",
                               icon=":material/download:", width="stretch")
        else:
            st.warning("The PDF could not be built here (no LaTeX compiler).")
        if values.get("tex"):
            st.download_button("Download .tex", values["tex"], file_name="resume.tex",
                               mime="text/x-tex", key="dl_resume_tex",
                               icon=":material/code:", width="stretch")


def _cover_card(values: dict) -> None:
    ss = st.session_state
    with st.container(border=True, key="card_cover"):
        st.html('<span class="tile tile-green">Cover letter</span> <span class="pill">PDF</span>')
        pdf = values.get("cover_pdf")
        letter = values.get("cover_letter")
        if pdf:
            st.image(pdf_to_png(pdf), width="stretch", alt="Your cover letter")
            st.download_button("Download PDF", pdf, file_name="cover_letter.pdf",
                               mime="application/pdf", key="dl_cover_pdf",
                               icon=":material/download:", width="stretch")
        elif letter:
            st.code("\n\n".join([letter.greeting, *letter.paragraphs]), language=None,
                    wrap_lines=True)
        st.text_input("Revise the cover letter", key="cover_instr",
                      placeholder="e.g. Shorter, and mention the data platform team")
        st.button("Revise cover letter", key="cover_revise", on_click=_revise_cover,
                  disabled=not (ss.get("cover_instr") or "").strip(),
                  icon=":material/edit_note:")


def _revise_cover() -> None:
    ss = st.session_state
    config = graph_config()
    values = current_values()
    try:
        out = cover_letter.run(values, config, instruction=ss.get("cover_instr"))
        out.pop("errors", None)
        ss.graph.update_state(config, out, as_node="cover_letter")
        ss.error = None
    except Exception as exc:  # noqa: BLE001
        ss.error = friendly_error(exc, ss.get("key_source") or "fallback")


def _prep_card(values: dict) -> None:
    with st.container(border=True, key="card_prep"):
        st.html('<span class="tile tile-pink">Interview prep</span> <span class="pill">MD</span>')
        md = values.get("interview_prep_md") or ""
        # Rendered, not raw: headings, bold and lists read like a brief. Scrolls inside the card.
        with st.container(height=520, border=False, key="prep_body"):
            st.markdown(_demote_headings(md))
        st.download_button("Download .md", md, file_name="interview_prep.md",
                           mime="text/markdown", key="dl_prep_md", icon=":material/download:",
                           width="stretch")
        with st.expander("Copy as plain text", icon=":material/content_copy:"):
            st.code(md, language=None, wrap_lines=True)


def _demote_headings(md: str) -> str:
    """Card-sized headings: '#' -> '####', '##' -> '#####', '###' -> '######'."""
    return re.sub(r"^(#{1,3}) ", lambda m: "#" * (len(m.group(1)) + 3) + " ", md, flags=re.M)


def _message_card(values: dict) -> None:
    with st.container(border=True, key="card_message"):
        st.html('<span class="tile tile-yellow">Recruiter message</span> '
                '<span class="pill">TEXT</span>')
        msg = values.get("recruiter_message")
        if msg:
            st.code(f"Subject: {msg.subject}\n\n{msg.body}", language=None, wrap_lines=True)


def _summary(values: dict) -> None:
    ss = st.session_state
    st.markdown("**Run summary**")
    resume: ResumeModel | None = values.get("resume")
    if resume:
        changed = sum(1 for b in resume.all_bullets() if b.changed and b.text != b.original_text)
        reverted = sum(1 for b in resume.all_bullets() if b.fact_status == "reverted")
        hidden = sum(1 for b in resume.all_bullets() if b.hidden)
        st.markdown(f"- {changed} bullets rewritten\n- {reverted} reverted by the fact-checker\n"
                    f"- {hidden} hidden\n- {values.get('page_count', 0)} page(s), A4")
    if ss.get("started_at"):
        st.caption(f"Run time {time.perf_counter() - ss.started_at:.0f}s (including your review)")
    for err in values.get("errors") or []:
        st.caption(f":material/warning: {err}")
    if settings.show_trace_link and ss.get("trace_url"):
        st.link_button("View trace", ss.trace_url, icon=":material/timeline:")
    st.divider()
    progress_panel()
