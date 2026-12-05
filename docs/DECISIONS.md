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
