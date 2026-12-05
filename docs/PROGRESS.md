# Progress

| Phase | Status | Tests | Notes |
| --- | --- | --- | --- |
| 1. Scaffold | Done | 10 passed | Package tree, `config.py`, `schemas.py`, `state.py`, pinned `requirements.txt`, pytest config, `make_sample_pdf.py` → `samples/case2/resume.pdf` |
| 2. LaTeX core | Code done; real compile pending | 96 passed, 3 skipped (need pdflatex) | parser, escape, inject, compile (pre-scan + paranoid mode + Docker dev runner), convert + Jake/cover templates, render_resume fit/recover loop, PNG preview. Fit logic tested with a fake compiler. **To verify:** run the 3 skipped tests once the `job-copilot-tex` image is built |
| 3. Services | Done | 159 passed, 3 skipped (all phases) | safe_fetch (SSRF guard, manual redirects, byte cap, HTML cleanup), deterministic match_score with aliases, code checks (numbers, new tech per bullet, length, empty) |

## Open issues

- `pdflatex` not installed on the dev machine (Windows). Owner is installing Docker Desktop; compile checks will run inside the TeX Live image (see DECISIONS.md).
- `.env` not created yet; Gemini key needed from Phase 4.
