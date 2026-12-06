# Decisions

Choices made where the LLD was silent or the environment differed. Newest last.

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-05 | Local Python 3.12 venv created with `uv venv --python 3.12` (uv-managed interpreter) | Machine only had 3.14; matches the `python:3.12-slim` Docker image without a system install |
| 2026-12-05 | `.gitattributes` forces LF line endings | Dev machine is Windows; LaTeX inject tests compare byte-for-byte and the image is Linux |
| 2026-12-05 | `LANGSMITH_TRACING` defaults to `false` in code (LLD table says `true`) | Matches `.env.example`; avoids tracing attempts with no key locally. Cloud Run sets it `true` explicitly in the deploy command |
| 2026-12-05 | Env vars override `.env` values | Cloud Run / Secret Manager values must win over any file on disk |
| 2026-12-05 | `Settings.__repr__` masks every `*key*` field | Keeps keys out of logs and tracebacks |
| 2026-12-05 | `reportlab` added to requirements (pinned) | Needed by `scripts/make_sample_pdf.py`; LLD names the script but not the library |
| 2026-12-05 | Pydantic list/dict fields given defaults (e.g. `EditPlan.change_log=[]`, `ExtractedEntry.location=""`) | Field names and types unchanged; defaults make Gemini structured output tolerant of omitted fields |
| 2026-12-05 | Added helpers `ResumeModel.entry()`, `entry_of()`, `visible_bullets()` alongside the LLD's `all_bullets()`, `bullet()`, `visible_text()`, `full_original_text()` | Convenience only; no schema change |
| 2026-12-05 | No local TeX on Windows: `pdflatex` runs via the project Docker image when not on PATH | Owner prefers Docker; keeps local compiles identical to production |
| 2026-12-05 | `escape` also maps `<` `>` `|` to `\textless{}` `\textgreater{}` `\textbar{}`, and folds non-Latin-1 characters to ASCII | Jake's template uses OT1 fonts, which print `<` `>` as inverted punctuation and `|` as a dash |
| 2026-12-05 | Pre-scan also refuses `\@@input`, `\InputIfFileExists`, `\verbatiminput`, `\lstinputlisting`, `\import`, `\subimport` | Same threat as `\input`; stricter than the LLD, never looser |
| 2026-12-05 | Inject decides "changed" by `text != original_text` (not the `changed` flag) | Reverted or user-restored bullets keep their original LaTeX, including inline formatting |
| 2026-12-05 | Compile error not traceable to one changed bullet: revert all changed bullets and retry, then fall back to the untouched original file | LLD says "compile the untouched original"; reverting text first keeps safe hides/reorders |
| 2026-12-05 | Fit tie-break across entries: lowest relevance, then deepest position in its entry, then the later entry | LLD says "ties: last in its entry"; this makes the choice deterministic |
| 2026-12-05 | Cover letter (native mode) reuses the user's own preamble (up to `\begin{document}`) plus `header_raw` | "Same document class, margins, fonts" as the resume; still pre-scanned before compile |
| 2026-12-05 | Template mode: education `ExtractedEntry.title` = degree, `organization` = school | ExtractedEntry has one generic shape for all kinds |
| 2026-12-05 | `\section` / `\resumeItem` tokens not followed by `{` are ignored by the parser | e.g. `\titleformat{\section}` mentions the macro without using it |
| 2026-12-06 | SSRF guard also blocks every address where `ip.is_global` is false (e.g. CGNAT `100.64.0.0/10`) and unwraps IPv4-mapped IPv6 | Stricter than the LLD list; covers the same intent |
| 2026-12-06 | Known limit: DNS is re-resolved by `requests` after the check (rebinding window) | Accepted for v1; Cloud Run egress has no internal services besides metadata, which needs a header we never send |
| 2026-12-06 | Code check "new tech" is per bullet: a skill fails if it is not in *that bullet's* original text | CLAUDE.md hard rule is per bullet (LLD wording is resume-wide); the resume-wide version is `resume_skill_violations()` for the eval column |
| 2026-12-06 | Numbers compared as tokens (digits + unit `% k m b x`, commas dropped); `50K+` equals `50K` | Keeps "4K" vs "4,000" strict but ignores a trailing plus |
| 2026-12-06 | Dropped ambiguous aliases `node`, `py`, `tf` | Would flag ordinary words ("a single node") as new tech |
| 2026-12-06 | Node `config` params are annotated `config: RunnableConfig = None` (not `RunnableConfig \| None`) | With `from __future__ import annotations` LangGraph only injects config when the annotation string is exactly `RunnableConfig`; otherwise `llm_factory` / `api_key` silently vanish |
| 2026-12-06 | Prompt files have `## System` and `## User` sections with `{{var}}` placeholders, filled by plain replace | User text may contain braces; `str.format` would break or be injectable |
| 2026-12-06 | Untrusted text is wrapped by `data_block(tag, text)`, which neutralises a closing tag inside the text | Stops a resume or JD from "closing" its data block |
| 2026-12-06 | Checkpointer is `MemorySaver` with a msgpack allow-list of exactly our `copilot.schemas` models | LangGraph warns that unregistered types will be blocked; an explicit list is the safe option |
| 2026-12-06 | A Jake-format .tex that fails the pre-scan is parsed by code and switched to template mode (`to_template_mode`), never compiled as-is and no LLM call | Keeps exact text, removes the unsafe file from the pipeline |
| 2026-12-06 | `copilot/fake_llm.py` ships in the package (not only in tests) | Used by tests and by `run_headless.py --fake` for offline runs |
| 2026-12-06 | Writer always rewrites from `original_text`; a failed bullet is reset to its original before the retry, so "no new edit" means the original stands | "Rewrite each bullet only from its own original text" |
| 2026-12-06 | Writer has a `full` mode (may reorder) and a `retry` mode (orders ignored) | A retry should only touch the failed bullets |
| 2026-12-06 | Fact checker: a pair with no verdict from the model counts as a failure | Never ship an unverified claim |
| 2026-12-06 | `config["configurable"]["compiler"]` can inject a fake compiler (tests only), like `llm_factory` | Lets graph tests reach render without pdflatex |
| 2026-12-06 | Render node catches "pdflatex not available" and records it in `errors` / `render_notes` instead of crashing the graph | The run can still reach Review; the UI shows the note |
| 2026-12-06 | On approve, `human_review` re-renders the resume (plain function, no agent) if the user edited, hid or unhid anything | The downloaded PDF must show the user's own edits |
| 2026-12-06 | `after_review` routes on `revision_instruction` (set on revise, cleared on approve) | No new state key needed |
| 2026-12-06 | Revise with a blank instruction uses a default ("Tailor the bullets more closely to the job's must-have skills.") | UI should require one; the graph stays safe if it doesn't |
| 2026-12-06 | Output limits enforced in code: interview prep ≤ 450 words (list caps, then trim longest lists), recruiter body ≤ 120 words (cut at a sentence end), stories only for real bullet ids | Prompts ask for it; code guarantees it |
| 2026-12-06 | Cover letter and recruiter message see only visible, approved bullets as plain text | Hidden bullets are not claims the user chose to make |
| 2026-12-06 | Theme colours (cream background, black primary) live in `.streamlit/config.toml`; `ui/styles.css` only adds the LLD's hero/mark/card/pill/tile classes and targets widgets via `.st-key-*` | Streamlit's recommended pattern; no private class names |
| 2026-12-06 | Shared key = `GEMINI_FALLBACK_KEY`, else `GEMINI_API_KEY_DEV` (local only) | Lets the owner run the UI locally without pasting a key; production sets only the fallback key |
| 2026-12-06 | `COPILOT_FAKE_LLM=1` runs the UI on the fake LLM (no key, no network) | Offline demos and AppTest UI tests |
| 2026-12-06 | Each "Tailor my resume" click starts a fresh `thread_id`; a failed run after Review offers "Try again", which resumes from the last checkpoint | No half-finished state leaks between runs |
| 2026-12-06 | Review widgets are keyed by review round (`txt_<id>_<round>`) | After an agent revise the boxes must show the new text, not stale widget state |
| 2026-12-06 | User key is validated once per session (sha256 of the key kept, not a second copy) | One tiny call per new key, not per run |
| 2026-12-06 | **Owner decision:** both tiers use `gemini-3.5-flash-lite` | `gemini-2.5-*` are closed to new keys; `gemini-3.5-flash` timed out and `gemini-3.8-flash` took ~58 s per call |
| 2026-12-06 | `analyze_jd` code cleanup: split "A and B" skills, move phrases > 4 words or containing experience/skills/knowledge/years to keywords | Flash-Lite ignored the prompt on these; the score must only count matchable skills |
| 2026-12-06 | Writer edits that differ only by whitespace, a trailing period or apostrophe style are discarded; a trailing period is dropped when the original had none | Flash-Lite added a period to every bullet, flagging all 20 as "changed" |
| 2026-12-06 | **Owner decision (option C):** keep the match score unchanged and add a deterministic *skill prominence* score (`prominence_before/after` in state). Per JD skill: 1st/2nd/3rd visible bullet of an entry = 1.0/0.8/0.6, later bullet 0.4, project tech 0.6, skills section only 0.3, absent or hidden 0; weighted 2:1 must/nice | The match score can't rise without adding skills, which the honesty rules forbid; prominence measures what tailoring actually changes |
| 2026-12-06 | Docker binary is also looked up in Docker Desktop's install folders | Terminals opened before the install don't have it on PATH |
| 2026-12-06 | Tracing masks with our own `hide_inputs/hide_outputs` functions (every string → `[masked]`, numbers kept) instead of LangSmith's all-or-nothing hide | Keeps token counts, node names and scores visible while no resume/JD text leaves the process |
| 2026-12-06 | Run numbers are attached as LangSmith feedback scores on the root run (`score_*`, `prominence_*`, `retries_total`, `reverted_count`, `page_count`, `compile_ok`) | Feedback is the supported way to attach numbers after a run; one root run per graph call (pause/resume = 2 roots) |
| 2026-12-06 | Tokens for the report are counted locally (`UsageMetadataCallbackHandler`), not read back from LangSmith | Works with tracing off; same numbers |
| 2026-12-06 | `run_evals.py` pauses 45 s between cases | Gemini free tier allows 15 requests/min per model |
| 2026-12-06 | When the writer sends no valid bullet order for an entry, bullets are stably sorted by the writer's relevance (full passes only, never in an entry with user-edited bullets) | Flash-Lite rarely returns orders; reordering within a role is allowed by the LLD |
| 2026-12-06 | Warnings silenced: "fixed sampling defaults" (temperature ignored by new Gemini models), deprecated `get_run_url`; feedback now passes `project_id` | Noise only; behaviour unchanged |
| 2026-12-06 | Dockerfile sets `openin_any=p openout_any=p shell_escape=f` **after** the TeX Live apt step (LLD had it before) | With paranoid mode on, `fmtutil` can't write formats to `/var/lib/texmf` and the install fails; runtime protection is identical |
| 2026-12-06 | `CMD ["sh","-c","exec streamlit ..."]` plus `--server.fileWatcherType=none` | JSON form + exec so Streamlit gets Cloud Run's SIGTERM; no file watching in production |
| 2026-12-06 | `.dockerignore` excludes `.env*` (except the example), `.git`, `.venv`, `.claude`, `out`, `evals`, `docs`, `docker` | No secrets or local state in the image; verified `.env` absent inside |
| 2026-12-06 | Image is ~1.7 GB, not ~500 MB as the HLD estimated | `texlive-latex-extra` pulls many packages; trimming is possible later by installing only the packages Jake's template needs |
| 2026-12-06 | **Owner decision: gap skills.** On Review the user can tick missing JD skills they genuinely have; only those are added, to one `Additional` skills line (`SkillLine.added_by_user`), only from the job's missing list, escaped. The AI still never adds skills (writer + checks unchanged). `ReviewDecision.add_skills` added | Owner wanted missing skills on the resume; HLD trusts user-provided facts, so the user (not the AI) adds them |
| 2026-12-06 | **Owner decision: learning plan.** `InterviewPrep.learning_plan` (`LearningItem`): one item per remaining gap, must-haves first, max 5, ≤ 350 words, after the ≤ 450-word brief. On approve `matched`/`missing` are recomputed so added skills get no plan | Prepare for the skills the job wants before the interview, without claiming them |
| 2026-12-07 | **Owner decisions for deploy:** `--min-instances 0` (LLD said 1), shared fallback key = owner's dev key, public URL (`--allow-unauthenticated`), region asia-south1 | Near-zero idle cost; switch to 1 before demos |
| 2026-12-07 | Secrets created by piping values from settings into `gcloud secrets create --data-file=-` | Keys never printed or written to disk |
| 2026-12-06 | Native mode inserts the Additional line after the last skills line's `{: ...}` group (` \\` + new `\textbf{Additional}{: ...}`); a resume with no skills section gets no line (known gap) | Keeps the user's file intact otherwise |
