# Progress

| Phase | Status | Tests | Notes |
| --- | --- | --- | --- |
| 1. Scaffold | Done | 10 passed | Package tree, `config.py`, `schemas.py`, `state.py`, pinned `requirements.txt`, pytest config, `make_sample_pdf.py` → `samples/case2/resume.pdf` |

## Open issues

- `pdflatex` not installed on the dev machine (Windows). Owner is installing Docker Desktop; compile checks will run inside the TeX Live image (see DECISIONS.md).
- `.env` not created yet; Gemini key needed from Phase 4.
