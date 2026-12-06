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
| Real-model pass | Done | 238 passed, 0 skipped | Docker `job-copilot-tex` image built; all compile/fit tests run for real (Jake sample → 1 A4 page). All 3 cases run end to end with real Gemini in 9–17 s, 1-page PDFs + cover letter PDF. Fixes from real runs: model ids, JD skill cleanup, punctuation-only rewrites ignored, meaning-change rules, relevance ordering. Owner chose option C: added skill prominence score |
| 8. Tracing and evals | Done | 238 passed | `copilot/tracing.py` (masked LangSmith client: every string → `[masked]`, numbers kept; run numbers attached as feedback; local token counts), wired into UI, headless and evals. `scripts/run_evals.py` → `evals/report.md` + `results.json`. Verified: 146 traced runs, 0 contain resume/JD text, all LLM runs keep token counts |

| 9. Docker and deploy | Deployed; owner browser smoke test pending | 250 passed | Live at https://job-copilot-855635360641.asia-south1.run.app (asia-south1, min 0 / max 3 instances, 2 vCPU / 2 GiB, concurrency 10, session affinity, public). Secrets in Secret Manager (`gemini-fallback-key` = owner dev key, `langsmith-key`), readable only by the Cloud Run service account. `.gcloudignore` keeps `.env` out of the upload. Health OK, agent API blocked (403), clean startup logs |
| Gap skills + learning plan (owner request) | Code + tests done; not yet tried in the browser or with real Gemini | 249 passed | Review page: tick missing skills you have → `Additional` skills line (user only, never the AI). Interview prep: learning plan for remaining gaps (study, practice task, honest line to say). Results: "Added by you" / "To learn" chips |

## Next steps

1. Owner smoke test on the live URL: run case1 (or own resume), review preview, approve, download both PDFs.
2. Check the LangSmith trace from that run has no resume text.
3. Optional: rerun `python scripts/run_evals.py` with `LANGSMITH_TRACING=true` for an updated report including gap-skill changes.
4. Before demos: `gcloud run services update job-copilot --region asia-south1 --min-instances 1`; set back to 0 afterwards. Add a billing budget alert.

## Eval results (2026-12-06, gemini-3.5-flash-lite for both tiers)

3/3 compile to exactly 1 A4 page · fact pass 100% (4/4 changed bullets) · 0 new-skill violations · coverage lift +0.0 (by design) · prominence lift +0.5 avg (+3.8 / −2.4 / 0.0) · ≤ 10.4 s per case · 9–12k tokens per case. An earlier run had 75% (one bullet reverted after 2 retries: the safety net working).

## Open issues

- **Flash-Lite is a timid writer**: in 2 of 3 cases it changed no bullets, so prominence barely moves. A stronger strong-tier model would tailor more; `gemini-3.8-flash` works but took ~58 s per call (re-test later).
- Relevance ordering uses the writer's own relevance scores, which can disagree with the skill-match metric (case 2: −2.4).
- Free tier is 15 requests/min per model: evals pause 45 s between cases; two quick UI runs in a row can hit 429 (UI shows "Your Gemini key hit its limit").
- Mild stretches seen in generated letters ("over 3 years of experience" derived from dates).
