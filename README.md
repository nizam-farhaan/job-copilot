# Tailor. — Job Application Copilot

Tailors your LaTeX resume to one job without inventing experience, then writes a matching cover letter, a one-page interview prep brief and a recruiter message.

A LangGraph multi-agent pipeline (Gemini) rewrites only what is already true, fact-checks every changed bullet (code checks plus an LLM checker, up to 2 retries per bullet, then it reverts to your original), keeps the resume on one A4 page, and pauses so you can review and edit before anything is final.

- **Input:** resume as `.tex` (Jake's Resume template edited in place; other `.tex` files converted), PDF or TXT, plus a job URL or pasted job description.
- **Output:** tailored 1-page resume (PDF + `.tex`), cover letter (PDF), interview prep brief and recruiter message (text).
- **Privacy:** nothing is stored. Traces are masked: no resume or JD text leaves the app.

Design docs: [docs/HLD.md](docs/HLD.md) (why) and [docs/LLD.md](docs/LLD.md) (build spec). Choices made during the build: [docs/DECISIONS.md](docs/DECISIONS.md). Status: [docs/PROGRESS.md](docs/PROGRESS.md).

## Run locally

Needs Python 3.12 and a LaTeX compiler: TeX Live's `pdflatex`, or Docker (the app then compiles inside a small TeX Live image).

```bash
python -m venv .venv && .venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                    # then set GEMINI_API_KEY_DEV
docker build -t job-copilot-tex - < docker/tex.Dockerfile   # only if pdflatex is not installed

streamlit run app.py                                    # http://localhost:8501
```

Without a key, `COPILOT_FAKE_LLM=1 streamlit run app.py` runs the whole flow offline on a deterministic fake model.

## Commands

```bash
pytest -q                                          # all tests (no network)
python scripts/run_headless.py samples/case1       # graph without UI (add --fake for offline)
python scripts/run_headless.py samples/case2 --revise "More on Kafka" --out out/case2
python scripts/run_evals.py                        # real-model evals -> evals/report.md
```

## Evals (gemini-3.5-flash-lite, 3 sample cases)

| Metric | Target | Result |
| --- | --- | --- |
| PDF compiles, exactly 1 A4 page | 100% | 3/3 |
| Fact-check pass rate after retries | ≥ 95% | 100% |
| New skills not in the original resume | 0 | 0 |
| Time per run | < 90 s | ≤ 17 s |

Skill *coverage* can't rise without adding skills, which the honesty rules forbid; the app also reports skill *prominence* (how early and precisely the job's skills appear), which tailoring can move. See `evals/report.md` after running the evals.

## Deploy

One container on Google Cloud Run (TeX Live inside, Secret Manager for keys). See [docs/LLD.md → Docker and Cloud Run](docs/LLD.md).

## Security

Uploaded `.tex` is pre-scanned (no `\write18`, `\input` of other files, `\catcode`, …) and compiled with `-no-shell-escape`, `openin_any=p openout_any=p`, a timeout and an isolated temp folder. Job URLs go through an SSRF guard (http/https only, public IPs only, redirects re-checked, size and time limits). The LLM never writes LaTeX.

Resume template: [Jake's Resume](https://github.com/jakegut/resume) (MIT).
