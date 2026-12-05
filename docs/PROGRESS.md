# Progress

| Phase | Status | Tests | Notes |
| --- | --- | --- | --- |
| 1. Scaffold | Done | 10 passed | Package tree, `config.py`, `schemas.py`, `state.py`, pinned `requirements.txt`, pytest config, `make_sample_pdf.py` → `samples/case2/resume.pdf` |
| 2. LaTeX core | Code done; real compile pending | 96 passed, 3 skipped (need pdflatex) | parser, escape, inject, compile (pre-scan + paranoid mode + Docker dev runner), convert + Jake/cover templates, render_resume fit/recover loop, PNG preview. Fit logic tested with a fake compiler. **To verify:** run the 3 skipped tests once the `job-copilot-tex` image is built |
| 3. Services | Done | 159 passed, 3 skipped (all phases) | safe_fetch (SSRF guard, manual redirects, byte cap, HTML cleanup), deterministic match_score with aliases, code checks (numbers, new tech per bullet, length, empty) |
| 4. Analysis nodes | Code done; real-model run pending key | 182 passed, 3 skipped | `llm.py` (factory, prompt loader, data blocks), prompts, `fetch_jd`, `analyze_jd`, `parse_resume` (native / template / unsafe-native→template), `gap_finder`, graph to `gap_finder`, `run_headless.py` (`--fake` works for all 3 cases), fake LLM. **To verify:** `python scripts/run_headless.py samples/case1` with `GEMINI_API_KEY_DEV` |
| 5. Tailoring loop | Code done; real PDF pending pdflatex + key | 195 passed, 3 skipped | `tailor_writer` (prompt, payloads, 5 validation rules, retry mode), `fact_checker` (code checks then fast model, per-bullet retry ≤ 2 then revert), `render` node, graph through render. Graph test proves only failed ids are retried and a bullet reverts after 2 retries. `run_headless.py --out` writes outputs |
| 6. Review and outputs | Code done; real-model run pending key | 210 passed, 3 skipped | `human_review` (interrupt, edits/hide/unhide, approve re-renders when the user changed anything, revise loops to writer with retry counts reset), parallel `cover_letter` / `interview_prep` / `recruiter_message`, prompts, word limits. `tests/test_graph.py` covers join, retry/revert, approve → 3 outputs, revise keeps user edits, cover-letter revision outside the graph. `run_headless.py --revise "..."` works with `--fake` |
| 7. Streamlit UI | Done with fake LLM; real walkthrough pending key + pdflatex | 224 passed, 3 skipped | `app.py` router, `ui/components.py` (upload with pre-flight + paste fallback, live agent panel, review editor with tags/hide/re-render/revise/approve, results with score, gaps, 4 cards, downloads, cover-letter revision), `ui/styles.css`, `.streamlit/config.toml` theme, `services/keys.py` (session + daily fallback caps, key check, friendly 429 messages). AppTest covers the full flow for all 3 samples, revise keeps edits, hide, start over. Agent API check: page renders, no console warnings. `COPILOT_FAKE_LLM=1 streamlit run app.py` runs offline |

## Open issues

- `pdflatex` not installed on the dev machine (Windows). Owner is installing Docker Desktop; compile checks will run inside the TeX Live image (see DECISIONS.md).
- `.env` not created yet; Gemini key needed from Phase 4.
