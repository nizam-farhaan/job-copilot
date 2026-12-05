# Job Application Copilot – Low-Level Design

Dec 5, 2026 · Farhaan · Status: Approved

The build spec for the HLD (`docs/HLD.md`): every module, schema, node and command Claude Code needs, in the order it should build them.

## Repo structure and tech stack

Python 3.12, one package `copilot/`, with the UI in `app.py`. Pin every dependency to its latest stable version in `requirements.txt` at build time.

```
job-copilot/
  app.py                      # Streamlit entry point
  copilot/
    config.py                 # env vars, limits, model names
    llm.py                    # Gemini model factory (tier, api_key)
    schemas.py                # all Pydantic models
    state.py                  # graph state TypedDict + reducers
    graph.py                  # build_graph(checkpointer)
    nodes/
      fetch_jd.py  analyze_jd.py  parse_resume.py  gap_finder.py
      tailor_writer.py  fact_checker.py  render.py  human_review.py
      cover_letter.py  interview_prep.py  recruiter_message.py
    prompts/                  # one .md prompt per LLM node
    latex/
      parser.py  escape.py  inject.py  compile.py  convert.py  render.py
      templates/jake_resume.tex.j2  templates/cover_letter.tex.j2
    services/
      fetch.py                # safe URL fetch (SSRF guard)
      scoring.py              # deterministic match score
      checks.py               # code-level fact checks
      keys.py                 # fallback key limits
  ui/
    styles.css  components.py  preview.py
  samples/                    # 3 resume + JD pairs for evals
  scripts/run_evals.py  scripts/run_headless.py  scripts/make_sample_pdf.py
  tests/
  docs/HLD.md  docs/LLD.md  CLAUDE.md
  Dockerfile  .dockerignore  .env.example  requirements.txt  README.md
```

| Concern | Library |
| --- | --- |
| Graph | `langgraph` (`StateGraph`, `interrupt`, `Command`, `MemorySaver`) |
| LLM | `langchain-google-genai` (`ChatGoogleGenerativeAI`) |
| Schemas | `pydantic` v2 |
| UI | `streamlit` |
| Templates | `jinja2` with LaTeX-safe delimiters |
| PDF text and pages | `pypdf` |
| PDF preview image | `pypdfium2` |
| Fetch | `requests`, `beautifulsoup4` |
| Tracing | `langsmith` |
| Tests | `pytest` |
| LaTeX | TeX Live `pdflatex` (system package, not pip) |

Known-good versions (Dec 2026): langgraph 1.2.25, langchain-core 1.9.1, langchain-google-genai 4.5.4, langsmith 0.16.8, pydantic 2.13.5, streamlit 1.68.0, Jinja2 3.1.6, pypdf 6.17.0, pypdfium2 5.14.0, requests 2.34.2, beautifulsoup4 4.15.0, python-dotenv 1.2.3, pytest 9.1.1.

## Configuration

All settings come from environment variables, read once in `config.py` into a frozen settings object. `.env.example` lists every key with a safe default.

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_FAST_MODEL` | current Gemini Flash model id | Parsing, analysis, checks, message |
| `GEMINI_STRONG_MODEL` | current Gemini Pro model id | Writer, cover letter, interview prep |
| `GEMINI_FALLBACK_KEY` | unset | Shared key; from Secret Manager in prod |
| `FALLBACK_RUNS_PER_SESSION` | 3 | Runs per browser session on the shared key |
| `FALLBACK_DAILY_CAP` | 50 | Runs per instance per UTC day on the shared key |
| `LANGSMITH_TRACING` | true | Enable tracing |
| `LANGSMITH_API_KEY` | unset | From Secret Manager |
| `LANGSMITH_PROJECT` | job-copilot | Trace project |
| `LANGSMITH_HIDE_INPUTS` / `LANGSMITH_HIDE_OUTPUTS` | true | Mask resume and JD text in traces |
| `SHOW_TRACE_LINK` | false | Show "View trace" on Results |
| `MAX_UPLOAD_MB` | 2 | Resume file limit |
| `MAX_JD_CHARS` | 20000 | Pasted or fetched JD limit |
| `MIN_JD_CHARS` | 300 | Below this, ask for pasted JD |
| `FETCH_TIMEOUT_S` / `FETCH_MAX_BYTES` | 5 / 2,000,000 | Safe fetch limits |
| `COMPILE_TIMEOUT_S` | 20 | pdflatex timeout |
| `MAX_FACT_RETRIES` | 2 | Per bullet |
| `MAX_FIT_PASSES` | 3 | 1-page trimming passes |

Model ids are config only, never hard-coded, so a newer Gemini model is a one-line change. Check the current Flash / Pro model ids in Google AI Studio before the first run.

## Data models

One resume model is the single source of truth: the parser builds it, the writer proposes edits to it, the UI edits it, and the renderer turns it into LaTeX. All live in `schemas.py`.

```python
FactStatus = Literal["unchecked", "passed", "failed", "reverted"]

class Bullet(BaseModel):
    id: str                      # "exp1_b3", stable for the session
    original_raw: str            # LaTeX arg exactly as in the source
    original_text: str           # plain text of original_raw
    text: str                    # current plain text (= original_text until edited)
    changed: bool = False        # writer changed it
    hidden: bool = False         # commented out with %
    edited_by_user: bool = False # frozen for the writer
    fact_status: FactStatus = "unchecked"
    fact_issue: str | None = None
    relevance: float = 0.5       # writer's 0-1 score, used to trim to 1 page
    span: tuple[int, int] | None = None        # offsets of the arg content (native mode)
    macro_span: tuple[int, int] | None = None  # offsets of the whole \resumeItem{...}

class Entry(BaseModel):          # a job, project or school
    id: str                      # "exp1"
    kind: Literal["education", "experience", "project"]
    section: str                 # section name as written, e.g. "Experience"
    heading: dict[str, str]      # locked, plain text: title, company, location, dates / school, degree...
    heading_raw: list[str] = []  # raw LaTeX args (template rendering)
    tech: list[str] = []         # project tech, plain (reorder only)
    tech_raw: list[str] = []     # same items as raw LaTeX
    tech_span: tuple[int, int] | None = None
    bullets: list[Bullet]        # list order = display order

class SkillLine(BaseModel):
    category: str                # "Languages" (locked)
    items: list[str]             # plain, reorder only
    items_raw: list[str] = []    # raw LaTeX, same order
    span: tuple[int, int] | None = None

class ResumeModel(BaseModel):
    mode: Literal["native", "template"]  # edit user's .tex in place, or render ours
    source_tex: str | None       # original file (native mode)
    header: dict[str, str]       # locked: name, phone, email, links
    header_raw: str | None       # \begin{center}...\end{center} verbatim (native)
    entries: list[Entry]
    skills: list[SkillLine]
    # helpers: all_bullets(), bullet(id), visible_text(), full_original_text()

class JDAnalysis(BaseModel):
    role: str; company: str | None; seniority: str | None
    must_have: list[str]; nice_to_have: list[str]
    keywords: list[str]; responsibilities: list[str]

class BulletEdit(BaseModel):
    id: str; new_text: str | None; hide: bool = False; relevance: float  # 0..1

class OrderItem(BaseModel):       # Gemini structured output handles lists better than dicts
    key: str                      # entry id, skill category or project entry id
    order: list[str]

class EditPlan(BaseModel):
    bullet_edits: list[BulletEdit]
    entry_order: list[OrderItem]        # entry id -> bullet ids in new order
    skills_order: list[OrderItem]       # category -> items in new order
    project_tech_order: list[OrderItem] # project entry id -> tech in new order
    change_log: list[str]

class FactVerdict(BaseModel):
    id: str; passed: bool; issue: str | None

class FactCheckResult(BaseModel):
    verdicts: list[FactVerdict]

class Story(BaseModel):
    bullet_id: str; prompt: str; star_outline: str

class InterviewPrep(BaseModel):     # rendered to <= 1 page of markdown
    must_know_topics: list[str]; keywords: list[str]
    stories: list[Story]
    gaps_to_brush_up: list[str]; questions_to_ask: list[str]

class CoverLetter(BaseModel):
    greeting: str; paragraphs: list[str]  # 3-4 paragraphs, ~250 words

class RecruiterMessage(BaseModel):
    subject: str; body: str               # ~120 words

# Template mode only: what the LLM returns when structuring a PDF/TXT resume
class ExtractedEntry(BaseModel):
    kind: Literal["education", "experience", "project"]; section: str
    title: str; organization: str; location: str; dates: str
    tech: list[str]; bullets: list[str]
class ExtractedSkill(BaseModel):
    category: str; items: list[str]
class ExtractedResume(BaseModel):
    name: str; phone: str; email: str; links: list[str]
    entries: list[ExtractedEntry]; skills: list[ExtractedSkill]
```

LLM nodes use these with `with_structured_output(Model)`. The writer and checker never see `original_raw` or spans, only ids and plain text.

## Graph state and wiring

State holds data only. The Gemini key travels in `config["configurable"]["api_key"]`, so it never enters the checkpointer.

```python
class CopilotState(TypedDict, total=False):
    # inputs
    resume_bytes: bytes; resume_filename: str
    job_url: str | None; jd_text: str          # jd_text already set by the UI pre-flight
    recruiter_name: str | None; tone: Literal["formal", "friendly"]
    # analysis
    jd: JDAnalysis; resume: ResumeModel
    matched: list[str]; missing: list[str]
    score_before: float; score_after: float
    # tailoring loop
    rewrite_ids: list[str]                     # bullets the writer must (re)write
    retry_counts: dict[str, int]
    revision_instruction: str | None
    change_log: list[str]
    # render
    tex: str; pdf: bytes; page_count: int; render_notes: list[str]
    # outputs
    cover_letter: CoverLetter; cover_pdf: bytes
    interview_prep_md: str; recruiter_message: RecruiterMessage
    errors: Annotated[list[str], operator.add]  # parallel-safe
```

Parallel nodes write disjoint keys, so only `errors` needs a reducer.

```python
g.add_edge(START, "fetch_jd");        g.add_edge(START, "parse_resume")
g.add_edge("fetch_jd", "analyze_jd")
g.add_edge(["analyze_jd", "parse_resume"], "gap_finder")   # waits for both
g.add_edge("gap_finder", "tailor_writer")
g.add_edge("tailor_writer", "fact_checker")
g.add_conditional_edges("fact_checker", after_check)  # rewrite_ids ? "tailor_writer" : "render"
g.add_edge("render", "human_review")
g.add_conditional_edges("human_review", after_review)
#   approve -> ["cover_letter", "interview_prep", "recruiter_message"]  (parallel)
#   revise  -> "tailor_writer"
for n in ("cover_letter", "interview_prep", "recruiter_message"):
    g.add_edge(n, END)
graph = g.compile(checkpointer=MemorySaver())
```

**Interrupt contract** (`human_review`):

- Pauses with `interrupt({"stage": "review"})`; the UI reads everything else from `graph.get_state(config).values`.
- Resumes with `Command(resume=ReviewDecision)`:

```python
class ReviewDecision(TypedDict):
    action: Literal["approve", "revise"]
    edits: dict[str, str]          # bullet id -> new text (user's words)
    hide: list[str]; unhide: list[str]
    instruction: str | None        # required when action == "revise"
```

- On resume the node applies edits (`edited_by_user=True`, `changed=True`, `fact_status="passed"`), then: **approve** sets `score_after` and fans out; **revise** sets `revision_instruction`, `rewrite_ids` = visible bullets not edited by the user, resets `retry_counts`, and goes back to the writer.
- LangGraph re-runs the node from the top on resume, so code before `interrupt()` must have no side effects.

**Outside the graph, while paused or done:**

- Re-render: UI applies edits to a copy of `resume`, calls `latex.render.render_resume(model)`, shows the preview. No agent runs.
- Cover letter revision: UI calls `nodes.cover_letter.run(values, config, instruction=...)`, then `graph.update_state(config, {...}, as_node="cover_letter")`.

## Node specifications

Each node is a function `run(state, config) -> dict` that returns only the keys it changes. LLM nodes load their prompt from `prompts/<node>.md` and wrap user text in `<resume>` / `<job_description>` tags marked as data.

| Node | Reads | Writes | Logic |
| --- | --- | --- | --- |
| `fetch_jd` | `jd_text` | `jd_text` | Trims to `MAX_JD_CHARS`; errors if shorter than `MIN_JD_CHARS` (UI pre-flight should prevent this) |
| `analyze_jd` | `jd_text` | `jd` | Fast model → `JDAnalysis`; skills normalised to lowercase canonical names |
| `parse_resume` | `resume_bytes`, filename | `resume` | `.tex` with Jake macros → native parse (code only). Otherwise extract text (pypdf / strip LaTeX) → fast model → `ExtractedResume` → `ResumeModel` in template mode |
| `gap_finder` | `jd`, `resume` | `matched`, `missing`, `score_before`, `rewrite_ids` | Code only (scoring module). `rewrite_ids` = all visible bullet ids |
| `tailor_writer` | `jd`, `resume`, `rewrite_ids`, `revision_instruction`, last fact issues | `resume`, `change_log` | Strong model → `EditPlan` for `rewrite_ids` only. Code validates the plan (below) and applies it |
| `fact_checker` | `resume` | `resume`, `rewrite_ids`, `retry_counts` | Code checks first, then fast model on changed, unchecked bullets. Failed and retries < 2 → back in `rewrite_ids`; else revert to original |
| `render` | `resume` | `tex`, `pdf`, `page_count`, `render_notes`, `resume` | Calls `render_resume`; hides lowest-relevance bullets until 1 page (max 3 passes); compile error → revert offending bullet |
| `human_review` | all | per interrupt contract | Interrupt; applies `ReviewDecision` |
| `cover_letter` | `jd`, `resume`, `recruiter_name` | `cover_letter`, `cover_pdf` | Strong model → `CoverLetter`; render with cover template; 1 page |
| `interview_prep` | `jd`, `resume`, `missing` | `interview_prep_md` | Strong model → `InterviewPrep` → markdown, ≤ 450 words |
| `recruiter_message` | `jd`, `resume`, `recruiter_name`, `tone` | `recruiter_message` | Fast model, ≤ 120 words |

**Edit-plan validation** (code, before applying):

1. Drop edits for ids not in `rewrite_ids`, and any edit to a bullet with `edited_by_user`.
2. `entry_order`, `skills_order`, `project_tech_order` must be exact permutations of the current lists; otherwise ignore that part. Reordering only moves bullets within their own entry.
3. Hidden bullets: never hide every bullet of an entry.
4. Strip any LaTeX the model returns anyway (`\` commands, braces) to plain text.
5. A bullet whose new text equals its current text is not marked `changed`.

**Writer prompt rules:** rewrite each bullet only from its own original text; no merging bullets; never add a tool, skill, metric or number not in that bullet; prefer JD keywords only when already true; start with a strong verb; one line where possible (about 110 characters). On retries, include the checker's issue for that bullet.

**Checker prompt rules:** for each pair (original, new) answer passed or failed with one-line reason; fail on any new claim, tool, scope, seniority or number.

## LaTeX module

The module has one public entry point, `render_resume(model) -> RenderResult(tex, pdf, page_count, notes, model)` in `latex/render.py`, used by both the graph and the Re-render button.

**parser.py (native mode)**

1. Build a comment mask: from each unescaped `%` to end of line. Every match inside the mask is ignored. Jake's file has commented sample blocks, so this is required.
2. Native only if the file uses `\resumeSubheading` and `\resumeItem` outside comments and outside their `\newcommand` definitions; otherwise → template mode via `convert.py`.
3. Walk the file with a brace-aware reader: `read_arg(pos)` returns the content of `{...}` honouring nesting and escaped `\{` `\}`, skipping whitespace and comments between args.
4. Track the current `\section{Name}`. Map `\resumeSubheading` args by section: Education → school, location, degree, dates; anything else → title, dates, company, location. `\resumeSubSubheading{title}{dates}` starts a new experience entry that inherits company and location from the previous one.
5. `\resumeProjectHeading{A}{dates}`: name = text of `\textbf{...}` in A; tech list = comma split of `\emph{...}` after `$|$`, with its span for reordering (keep `tech_raw`).
6. Each `\resumeItem{...}` under the current entry → `Bullet` with `original_raw`, `original_text` (plain), `span`, `macro_span`. Ids: `edu1`, `exp1`, `proj1`… and `_b1`, `_b2`…
7. Technical Skills (section name contains "skill"): each `\textbf{Category}{: a, b, c}` → `SkillLine`; split items on commas not inside parentheses; keep `items_raw` and the span of the item list (after `: `).
8. Header block (first `\begin{center}`…`\end{center}` outside comments) → `header_raw` verbatim; plain fields extracted (name from `\textbf{...}`, contacts split on `$|$`) for the cover letter.

**Plain text** of a LaTeX snippet: unescape `\& \% \$ \# \_`; keep the text inside `\emph \textbf \textit \underline`, and the second arg of `\href`; drop other commands; collapse whitespace.

**escape.py:** `& % $ # _ { }` → backslash forms; `~` → `\textasciitilde{}`; `^` → `\textasciicircum{}`; `\` → `\textbackslash{}`. Map risky Unicode to ASCII first (`→` to `->`, `≥` to `>=`, `•` to `-`, smart quotes to straight). Escape runs exactly once, at injection.

**inject.py (native mode):** collect replacements `(start, end, text)` and assemble the output in one pass from start to end, recording where each changed bullet lands (line map for compile errors).

- Changed bullet → `\resumeItem{` + `escape(text)` + `}`. Unchanged bullets keep the source text (inline formatting kept).
- Reorder within an entry → the bullets' macro slots stay (sorted by original position); each slot receives the macro of the bullet now in that position.
- Hidden bullet → its slot is written as `% ` + macro (newlines inside the macro replaced by spaces first).
- Skills and project tech → replace the list span with `", ".join(raw items in new order)`.
- Paper → set `a4paper` in `\documentclass[...]` (replace `letterpaper`, or add it). Applied last; it is on line 1 area and does not shift line numbers.
- With no changes, output must equal the source except for the paper option.

**convert.py (template mode):** build `ResumeModel` from `ExtractedResume`, and render `templates/jake_resume.tex.j2` (Jake's preamble, MIT attribution kept, `a4paper`) from the model with Jinja2 delimiters `\VAR{...}`, `\BLOCK{...}`, `\#{...}`. Every value passes through `escape`. Each bullet line ends with a marker comment `% BID:<id>` so compile errors map to bullets.

**compile.py**

- Pre-scan the final .tex (comments stripped); refuse it if it contains `\write18`, `\immediate\write`, `\openin`, `\openout`, `\catcode`, `\directlua`, or any `\input`/`\include` other than `\input{glyphtounicode}`.
- Write `main.tex` in a `TemporaryDirectory`; run `pdflatex -interaction=nonstopmode -halt-on-error -no-shell-escape main.tex` with `cwd` = that folder, env `openin_any=p openout_any=p shell_escape=f`, timeout `COMPILE_TIMEOUT_S`.
- Return PDF bytes, the log, the error line (`l.<n>`) if any, and `page_count` from pypdf.

**Fit and recover loop** (inside `render_resume`):

1. Compile. Error → read `l.<n>` from the log, find the changed bullet that covers line n, revert it (`fact_status="reverted"`, note), recompile. No match → compile the untouched original and note it.
2. More than 1 page → hide the visible, non-user-edited bullet with the lowest `relevance` (ties: last in its entry; never the last visible bullet of an entry), recompile. At most `MAX_FIT_PASSES`; still over → note shown on Review.

**Cover letter template** (`cover_letter.tex.j2`): same document class, margins, fonts and `\begin{center}` header as the resume (native mode reuses `header_raw`); then date, greeting, 3–4 escaped paragraphs, sign-off with the name.

**Preview:** `ui/preview.py` renders page 1 to PNG with pypdfium2 (scale 2) for `st.image`; browsers often block PDFs embedded as data URLs.

## Fetch, scoring and code checks

These three services are deterministic code with no LLM, so they are unit-tested first.

**services/fetch.py — `safe_fetch(url) -> FetchResult(text, title, ok, reason)`**

1. Scheme must be `http` or `https`; no credentials in the URL; ports 80/443 only.
2. Resolve the host with `socket.getaddrinfo`; reject if any address is private, loopback, link-local (covers `169.254.169.254`), reserved, multicast or unspecified (`ipaddress` module).
3. `requests.get(..., allow_redirects=False, stream=True, timeout=FETCH_TIMEOUT_S)`; follow at most 3 redirects manually, re-checking steps 1–2 each time.
4. Read at most `FETCH_MAX_BYTES`; only `text/html` or `text/plain`.
5. BeautifulSoup: drop `script`, `style`, `nav`, `footer`, `header`; prefer `main` or `article` if present; collapse whitespace; cap at `MAX_JD_CHARS`.
6. `ok=False` with a short reason when blocked, failed or under `MIN_JD_CHARS`; the UI then opens the paste box.

**services/scoring.py — `match_score(jd, resume_text) -> (score, matched, missing)`**

- Normalise skills: lowercase, strip punctuation, apply a small alias map (`k8s`→`kubernetes`, `js`→`javascript`, `gcp`→`google cloud`, `ml`→`machine learning`, extendable).
- `resume_text` = visible bullets + skills + project tech + entry headings, plain text, lowercased.
- Match each skill with a word-boundary regex (escape `+`, `#`, `.` for `c++`, `c#`, `node.js`); a skill phrased "A or B" / "A / B" matches if either side matches.
- `score = 100 × (2 × must_matched + nice_matched) / (2 × must_total + nice_total)`, rounded to 1 decimal; 0 if the JD lists no skills.

**services/checks.py — run before the LLM checker on every changed bullet**

| Check | Fails when |
| --- | --- |
| Numbers | The new text has a number (digits, `%`, `K`, `x`) not present in the original bullet |
| New tech | The new text names a skill from the JD or alias map that appears nowhere in the original resume |
| Length | Longer than 220 characters (risk of 3-line bullets) |
| Empty | Blank after stripping |

A code-check failure counts as a fact-check failure (same retry and revert path), and its reason is passed to the writer on retry.

## Streamlit app

`app.py` is a small router over one `stage` value; each stage is a function in `ui/components.py`. Streamlit reruns the script on every click, so everything that must survive lives in `st.session_state`.

| Key | Holds |
| --- | --- |
| `stage` | `upload` → `running` → `review` → (`running`) → `results` |
| `thread_id` | `uuid4()` per session; new one on "Start over" |
| `graph` | compiled graph with its own `MemorySaver` (built once per session) |
| `api_key`, `key_source` | user key or fallback; never logged |
| `inputs` | file bytes, name, url, jd_text, recruiter, tone |
| `jd_preview` | role and company from pre-flight |
| `working_resume` | editable copy of `resume` during Review |
| `preview_png`, `preview_pdf` | latest render |
| `progress` | list of node name → status for the right panel |

**Layout:** `st.set_page_config(layout="wide")`; sidebar = step list + score; body = `st.columns([3, 1])` for main and the right panel; CSS from `ui/styles.css` injected once with `st.markdown(..., unsafe_allow_html=True)`.

**Upload stage**

1. `st.file_uploader` (`tex`, `pdf`, `txt`; `MAX_UPLOAD_MB`), URL input, expander with JD paste, recruiter name, tone toggle, API key field (`type="password"`).
2. Button **Check job** → `safe_fetch`; show "Senior ML Engineer · Acme" chip from a fast `analyze_jd` call, or open the paste box with the reason.
3. **Tailor my resume** is enabled only with a resume and a JD; it reserves a fallback run if needed, then sets `stage="running"`.

**Running stage**

```python
config = {"configurable": {"thread_id": tid, "api_key": key}}
for chunk in graph.stream(payload, config, stream_mode="updates"):
    if "__interrupt__" in chunk:
        st.session_state.stage = "review"; break
    node = next(iter(chunk)); mark_done(node)   # updates right panel placeholders
else:
    st.session_state.stage = "results"
st.rerun()
```

`payload` is the initial input on the first run and `Command(resume=decision)` after Review.

**Review stage:** left column lists entries; each bullet is a `st.text_area` with tags (changed, fact-checked, reverted, hidden, edited by you) and a hide toggle. Buttons: **Re-render** (local render, no agents), **Ask agent to revise** (text input + resume with `action="revise"`), **Approve** (resume with `action="approve"` and all edits). Right column: PNG preview of page 1, page count and render notes.

**Results stage:** score before → after (`st.metric` with delta), gap chips, four cards: Resume (preview + download PDF + download .tex), Cover Letter (preview, download, revise box), Interview Prep and Recruiter Message as `st.code(..., wrap_lines=True)` for the built-in copy button. **Start over** clears the session.

**styles.css** classes: `.hero` (large tight headline), `.mark` (yellow highlight), `.card` (white, 1 px border, 12 px radius), `.pill`, `.dot-ok`, `.tile-lavender/-pink/-green/-yellow`, and overrides for the app background (`#f4f0e8`), primary buttons (black) and download buttons (yellow).

## Observability and API keys

Tracing is set up through environment variables only; key limits live in `services/keys.py`.

**LangSmith**

- Env: `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT`, `LANGSMITH_HIDE_INPUTS=true`, `LANGSMITH_HIDE_OUTPUTS=true`.
- Each graph call passes `run_name="copilot_run"`, `tags=["v1", key_source]` and `metadata={"thread_id", "input_kind", "mode"}`; never the key or any text.
- After a run, attach numbers as metadata: `score_before`, `score_after`, `retries_total`, `reverted_count`, `page_count`, `compile_ok`.
- Results panel shows a "View trace" link only when `SHOW_TRACE_LINK=true`.

**llm.py**

```python
def get_llm(tier: Literal["fast", "strong"], api_key: str):
    model = settings.fast_model if tier == "fast" else settings.strong_model
    return ChatGoogleGenerativeAI(model=model, google_api_key=api_key,
                                  temperature=0.2 if tier == "strong" else 0)
```

Nodes call `get_llm(...).with_structured_output(Schema).with_retry(stop_after_attempt=3)`. The key comes from `config["configurable"]["api_key"]`. Tests inject a fake LLM through `config["configurable"]["llm_factory"]` so no network is used.

**keys.py — shared fallback key**

- `reserve_fallback_run(session_state) -> (ok, reason)`: checks the session counter (`FALLBACK_RUNS_PER_SESSION`) and a module-level daily counter keyed by UTC date, guarded by a `threading.Lock` (`FALLBACK_DAILY_CAP`).
- Counts one run per **Tailor my resume** click; revisions and cover-letter re-runs in the same run are free.
- Gemini quota errors (HTTP 429) on the user's own key show "Your Gemini key hit its limit"; on the fallback key, "Shared key is busy, add your own key".
- The user key is validated with one tiny call before the run; a failed call shows a clear error, not a stack trace.

## Testing and evals

Code modules get unit tests with no network or LLM; the graph gets a headless script with a fake LLM; real-model quality is measured by the eval script.

| Test file | Must prove |
| --- | --- |
| `test_parser.py` | Jake sample parses into the right entries, bullets and skills; commented sample blocks are ignored; nested braces and `\&` handled; Education vs Experience arg order correct |
| `test_inject.py` | Parse then inject with no changes gives the same file except `a4paper`; one change, one hide, one reorder land in the right places |
| `test_escape.py` | Every special character and the Unicode map |
| `test_compile.py` | Sample compiles to exactly 1 A4 page; a file with `\write18` or `\input{/etc/passwd}` is refused before compile (skip if `pdflatex` missing) |
| `test_fit.py` | An overlong resume ends at 1 page by hiding lowest-relevance bullets, never user-edited ones |
| `test_fetch.py` | Blocks `localhost`, `127.0.0.1`, `10.0.0.1`, `169.254.169.254`, `file://`, redirect to a private IP (mocked DNS and HTTP) |
| `test_scoring.py` | Weights, aliases, `c++` / `node.js` matching, empty JD |
| `test_checks.py` | New number, new tech, length, empty |
| `test_graph.py` | With a fake LLM: parallel join, fact-check loop retries only failed ids and reverts after 2, interrupt then approve reaches all three outputs, revise keeps user edits |

**Eval set** (`samples/`): `case1` Jake .tex + backend/data platform JD, `case2` PDF resume + payments backend JD (generate `resume.pdf` from `resume_source.txt` with `scripts/make_sample_pdf.py` in Phase 1), `case3` TXT resume + data analyst JD. `scripts/run_evals.py` runs each case headless with auto-approve and real Gemini, then writes `evals/report.md`:

| Column | Source |
| --- | --- |
| compile_ok, pages | render result |
| fact_pass_rate | passed ÷ changed bullets |
| reverted | count |
| new_skill_violations | `checks.py` new-tech check on final text (target 0) |
| score_before, score_after, lift | scoring |
| seconds, tokens | timer and LangSmith |

## Docker and Cloud Run

One image, built from source by Cloud Build and deployed with a single `gcloud run deploy` command.

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    openin_any=p openout_any=p
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-extra texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER app
EXPOSE 8080
CMD streamlit run app.py --server.port=${PORT:-8080} --server.address=0.0.0.0 \
    --server.headless=true --server.maxUploadSize=2 --browser.gatherUsageStats=false
```

Run `test_compile.py` inside the image once; if `babel` English or `glyphtounicode` is missing, add `texlive-lang-english` (or the missing package) to the apt line.

**One-time setup**

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com
printf '%s' "$GEMINI_KEY"    | gcloud secrets create gemini-fallback-key --data-file=-
printf '%s' "$LANGSMITH_KEY" | gcloud secrets create langsmith-key --data-file=-
# grant the Cloud Run runtime service account roles/secretmanager.secretAccessor on both
```

**Deploy**

```bash
gcloud run deploy job-copilot --source . --region asia-south1 \
  --allow-unauthenticated --session-affinity \
  --min-instances 1 --max-instances 3 --cpu 2 --memory 2Gi \
  --concurrency 10 --timeout 3600 \
  --set-secrets GEMINI_FALLBACK_KEY=gemini-fallback-key:latest,LANGSMITH_API_KEY=langsmith-key:latest \
  --set-env-vars LANGSMITH_TRACING=true,LANGSMITH_PROJECT=job-copilot,LANGSMITH_HIDE_INPUTS=true,LANGSMITH_HIDE_OUTPUTS=true,GEMINI_FAST_MODEL=<id>,GEMINI_STRONG_MODEL=<id>
```

**Cost note:** `--min-instances 1` bills an always-on instance. Set it to 0 when you are not demoing, and add a billing budget alert on the project.

**Smoke test after deploy:** open the URL, run `case1` with your own key, confirm the Review preview, approve, download both PDFs, and check the trace has no resume text.

## Build phases

Claude Code builds in 9 phases, in order; each ends with its tests green and a commit. Phases 1–7 give a working local app; 8–9 make it measurable and public.

| Phase | Builds | Done when |
| --- | --- | --- |
| 1. Scaffold | Repo tree, `config.py`, `schemas.py`, `state.py`, `.env.example`, requirements, pytest setup, `make_sample_pdf.py` | `pytest` runs; settings load from `.env`; `samples/case2/resume.pdf` exists |
| 2. LaTeX core | `parser`, `escape`, `inject`, `compile`, `render_resume` with fit and recover loop, cover template, preview PNG | Parser, inject, escape, compile and fit tests pass; Jake sample renders to 1 A4 page |
| 3. Services | `fetch`, `scoring`, `checks` | Fetch, scoring and checks tests pass |
| 4. Analysis nodes | `llm.py`, `fetch_jd`, `analyze_jd`, `parse_resume` (both modes, `convert.py`), `gap_finder` | Headless script prints JD analysis, parsed resume and score for `case1` |
| 5. Tailoring loop | `tailor_writer` with plan validation, `fact_checker`, `render`, graph up to `render` | Headless run produces a tailored 1-page PDF; graph test shows per-bullet retries and reverts |
| 6. Review and outputs | `human_review` interrupt, routing, three output nodes | Headless run with auto-approve and with one revise produces all four outputs; user edits survive revise |
| 7. Streamlit UI | Stages, pre-flight, live progress, review editor, re-render, results cards, CSS, fallback key limits | Full flow works locally in the browser for all 3 samples |
| 8. Tracing and evals | LangSmith wiring with masking, `run_evals.py`, report | `evals/report.md` generated; trace shows nodes with no resume text |
| 9. Docker and deploy | Dockerfile, compile test in image, Cloud Run deploy | Public URL passes the smoke test |

**Time:** phases 1–7 are the core and are realistic in one focused session with Claude Code (a few hours rather than one); 8–9 can follow separately.
