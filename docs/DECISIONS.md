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
