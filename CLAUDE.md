# CLAUDE.md — Job Application Copilot

You are building **Job Application Copilot** ("Tailor."): a LangGraph multi-agent app that tailors a LaTeX resume to one job, fact-checks every change, pauses for human review, then writes a cover letter, interview prep brief and recruiter message. Streamlit UI, Gemini models, deployed on Cloud Run.

## Source of truth

- `docs/LLD.md` is the build spec. `docs/HLD.md` explains the why.
- Build exactly what the LLD says. Ask the owner before changing a schema, the graph shape, or any security control.
- If the LLD is ambiguous, pick the simplest option that keeps every test in the LLD passable, note the choice in `docs/DECISIONS.md`, and keep going.

## How to work (autonomous mode)

- Work through the 9 phases in `docs/LLD.md` → "Build phases", in order, without waiting for approval between phases.
- For each phase: write the code, write its tests, run `pytest -q`, fix until green, then `git add -A && git commit -m "Phase N: <name>"`.
- Never skip, weaken or delete a failing test to make it pass. Fix the code.
- Keep a running log in `docs/PROGRESS.md`: phase, what was built, test count, open issues.
- After Phase 7, start the app with `streamlit run app.py` and walk the full flow with all 3 samples before moving on.

## Stop and ask the owner ONLY for these

1. **Gemini API key** (needed from Phase 4). Ask the owner to put `GEMINI_API_KEY_DEV=...` in `.env`; never ask them to paste it in chat. Until then, build and test everything with the fake LLM.
2. **Gemini model ids**, if the defaults in `.env.example` are rejected by the API.
3. **LangSmith API key** (Phase 8), in `.env`.
4. **Google Cloud**: project id, billing enabled, `gcloud auth login` done (Phase 9).
5. **Before any deploy, or anything that costs money or is public**: show the exact command and wait for a yes.

Everything else, decide and continue.

## Hard rules

- The LLM never writes LaTeX. It returns plain text by bullet id; code escapes and injects.
- The writer never changes locked fields: name, contact, titles, companies, dates, numbers, education.
- No new skill, tool, metric or number may appear in a bullet unless it is in that bullet's original text.
- Untrusted input: uploaded .tex is pre-scanned and compiled with `-no-shell-escape` and `openin_any=p openout_any=p`; job URLs go through the SSRF guard. Do not loosen these.
- No secrets in code, logs, traces, commits or test fixtures. `.env` is git-ignored.
- No network in unit tests; inject a fake LLM via `config["configurable"]["llm_factory"]`.
- Prompts live in `copilot/prompts/*.md`, not inline in Python.
- Paper size is A4 for every PDF.

## Commands

```bash
pip install -r requirements.txt     # inside a venv
pytest -q                            # all tests
python scripts/run_headless.py samples/case1   # graph without UI
streamlit run app.py                 # UI on http://localhost:8501
python scripts/run_evals.py          # real-model evals -> evals/report.md
```

System dependency: TeX Live with `pdflatex` (macOS: MacTeX or BasicTeX + `tlmgr install titlesec marvosym enumitem fancyhdr preprint babel-english`; Ubuntu: `texlive-latex-base texlive-latex-extra texlive-fonts-recommended`).
