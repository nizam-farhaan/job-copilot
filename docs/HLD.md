# Job Application Copilot – High-Level Design

Dec 5, 2026 · Farhaan · Status: Approved

## Overview

Job Application Copilot turns one default resume and one job URL into a complete, honest application package: a tailored 1-page LaTeX resume, a matching cover letter, a 1-page interview prep brief and a recruiter message.

**Problem.** Students and job seekers send one generic resume to every role. Tailoring by hand takes 1–2 hours per job, and AI tools that do it often invent experience.

**Solution.** A LangGraph multi-agent system that rewrites only what is already true, proves it with a fact-check loop, and lets the user review and edit before anything is final.

**Goals**

- Tailor a resume to one job in under 2 minutes
- Never add a skill, title, date or number the original resume does not contain
- Keep the resume on 1 page and in the user's own LaTeX template where possible
- Give the user full control through a review step before outputs are generated

**Success criteria**

| Metric | Target |
| --- | --- |
| PDF compiles on first or retried attempt | 100% of eval cases |
| Fact-check pass rate after retries | ≥ 95% of bullets |
| Match score lift (before → after) | +15 points on average |
| End-to-end time to review step | < 90 seconds |

## Scope

v1 handles one job per run, end to end, with no accounts and no stored data.

| In scope (v1) | Out of scope (later) |
| --- | --- |
| One job URL per run, with pasted-JD fallback | Ranking several jobs at once |
| Resume input as .tex (Jake's template), PDF or TXT | DOCX input, other LaTeX templates beyond best-effort |
| Tailored resume as LaTeX → PDF, 1 page | Multi-page CVs |
| Cover letter as LaTeX → PDF | Cover letter line-by-line editing |
| Interview prep brief and recruiter message as text cards | Mock interview, voice |
| Bullet editing and "ask the agent" revisions | Raw LaTeX editor |
| Bring-your-own Gemini key, fallback key with daily cap | Login, saved history, payments |

## User flow

The user moves through three steps shown in the sidebar; the graph pauses once, at Review.

1. **Upload.** Drop a resume (.tex, PDF or TXT), paste a job URL, optionally paste the JD text, recruiter name and tone. Enter a Gemini key or use the shared one. The app fetches the job page first and shows the detected role and company; if the fetch fails, the JD paste box opens before the run starts. Click **Tailor my resume**.
   - The right panel shows each agent finishing live.
2. **Review.** The graph pauses. Left: every bullet in an editable box, tagged *changed*, *fact-checked*, *hidden* or *edited by you*. Right: live PDF preview.
   - Edit a bullet and click **Re-render**, or type an instruction and click **Ask agent to revise** (loops back through writer and fact-checker; bullets you edited stay frozen).
   - Click **Approve** to continue.
3. **Results.** Score before → after, gap list, and four cards: Resume (PDF), Cover Letter (PDF, revisable by instruction), Interview Prep (text, copy) and Recruiter Message (text, copy). Downloads appear only here.

## System architecture

Everything runs in one container, so the UI, the agent graph and the compiler share one session's memory.

```
User's browser --WebSocket (session affinity)--> [ Cloud Run container ]
                                                   Streamlit UI (3-step, custom CSS)
                                                        |
                                                   LangGraph agent graph
                                                   (11 nodes, parallel branches, loops,
                                                    in-memory checkpointer per session)
                                                        |
                                                   LaTeX compiler (pdflatex, per-session temp dir)
Outbound from the graph: Gemini API · job sites (JD fetch) · LangSmith (masked traces)
Keys injected at startup from Secret Manager.
```

## Agent graph

The graph runs two branches in parallel, checks its own work, then pauses for the user before fanning out to the three remaining outputs.

```
                 Resume + job URL
                  /            \
            Fetch JD        Resume Parser      (in parallel)
               |                 |
          JD Analyzer            |
                  \             /
                   Gap Finder              (waits for both)
                       |
                 Tailor Writer  <-------------------------------+
                       |                                        |
                 Fact Checker --fail: only failed bullets, ---->+ (max 2, else keep original)
                       | pass
               Render and compile  (1-page + compile check, max 3 passes)
                       |
              Human review (pause) --"ask agent to revise"----> Tailor Writer
                       | approve
        +--------------+---------------+
   Cover Letter   Interview Prep   Recruiter Message   (in parallel)
        +--------------+---------------+
                  Results page
```

Gap Finder waits for both branches. The fact-check loop and the 1-page/compile check run automatically; "ask agent to revise" loops back from the review step to the writer, then through both checks again.

## Agents and responsibilities

Eleven nodes: four are plain code, seven call Gemini with structured (Pydantic) output.

| Node | Type | Model tier | Does | Output |
| --- | --- | --- | --- | --- |
| Fetch JD | Code | – | Runs as a pre-flight check on the Upload step; safe fetch of the job URL, falls back to pasted JD if fetch fails or text < 300 chars | JD text |
| JD Analyzer | LLM | Fast | Extracts role, seniority, must-have and nice-to-have skills, keywords | JD analysis |
| Resume Parser | Code + LLM | Fast | Detects format, parses .tex into a resume model with IDs per bullet; uses LLM only for PDF/TXT | Resume model |
| Gap Finder | Code | – | Matches skills, lists gaps, computes score before | Gaps, score |
| Tailor Writer | LLM | Strong | Rewords, reorders, hides bullets; reorders skills. Returns plain text by bullet ID. Never touches bullets the user edited | Edit plan |
| Fact Checker | LLM | Fast | Checks each changed bullet traces back to its original; only failing bullets go back to the writer | Pass / issues |
| Render & Compile | Code | – | Escapes, injects, compiles with pdflatex, counts pages | PDF |
| Human Review | Interrupt | – | Pauses for edits, revision instruction or approval | Approved resume |
| Cover Letter | LLM | Strong | Writes ~250 words from approved resume + JD, rendered in matching template; later revisions from the Results page call this node alone, not the whole graph | PDF |
| Interview Prep | LLM | Strong | 1-page brief: topics, keywords, stories mapped to bullets, gaps, questions to ask | Markdown |
| Recruiter Message | LLM | Fast | ~120-word message in chosen tone | Text |

**Rule:** the writer never outputs LaTeX and never edits locked fields (name, contact, titles, companies, dates, numbers). Retries are per bullet: only failing bullets return to the writer, at most 2 times each, and a bullet that still fails reverts to its original. Retry counts reset on every user revision.

## LaTeX pipeline

The agent edits words; code owns the layout. Jake's Resume is the reference template and the fallback for every input. Paper size is A4: `letterpaper` is replaced with `a4paper` for every resume and cover letter.

**Input routing**

| Input | Path |
| --- | --- |
| .tex using Jake's macros (`\resumeItem`, `\resumeSubheading`, `\resumeProjectHeading`) | Parse the user's own file; keep its preamble and layout |
| .tex with unknown macros | Extract text, convert to our Jake's template |
| PDF / TXT | Extract text, structure with LLM, fill our Jake's template |

**What can change**

| Element | Rule |
| --- | --- |
| Header (name, contact), education | Locked |
| `\resumeSubheading` args | Locked. Arg order is section-aware: Education = School, Location, Degree, Dates; Experience = Title, Dates, Company, Location |
| `\resumeItem` bullets | Reword, reorder within its role, hide (commented out with `%`) |
| Project heading | Name and dates locked; tech list may be reordered |
| Technical Skills lines | Reorder only; nothing added |
| Summary section | None (pure Jake's template) |
| Inline formatting in a rewritten bullet | Dropped to plain text (accepted) |

**Render steps**

1. Parse the .tex with a brace-aware parser; give each bullet a stable ID (e.g. `exp1_b3`).
2. Writer returns an edit plan: `{id: new_text}`, order per role, hidden IDs, skills order.
3. Escape special characters (`& % $ # _ { } ~ ^ \`) in all new text.
4. Inject text back into the original file at each bullet's position.
5. Compile with `pdflatex` (TeX Live, required for `\pdfgentounicode` / ATS-readable PDFs). Timeout 20 s.
6. Count pages. Over 1 page → hide the least relevant bullet and recompile (max 3 passes).
7. Compile error → identify the offending bullet from the log, fall back to its original text, recompile.

**Cover letter** uses a new matching template: same header, font, margins and section style as the resume, with only the body paragraphs written by the agent.

**Render is a plain function**, not only a graph node: the Render and compile node calls it, and so does the Review page's Re-render button while the graph is paused. Re-render never re-runs any agent.

## UI design

Streamlit with custom CSS, styled after Jellykit's warm, card-based look (style only, no branding). App name: **Tailor.** Headline: "Land the job. With your *real* experience." with "real" highlighted.

**Layout:** left sidebar with the 3 steps and score; main column for the current step; right panel for live agent activity (step, status, retries).

**Style tokens**

| Token | Value |
| --- | --- |
| Background | Warm cream `#f4f0e8` |
| Cards | White, 1 px light border, ~12 px radius, no heavy shadow |
| Headline | Very large, bold, tight letter spacing, near-black |
| Highlight | Yellow marker behind one word |
| Primary button | Black fill, white text |
| Accent button | Soft yellow (Download) |
| Icon tiles | Pastel per output: lavender Resume, pink Interview, green Cover Letter, yellow Message |
| Small details | Format pills (`PDF` `TEX` `TXT`), green status dot "Never invents experience" |

**Screens**

| Step | Main column | Right panel |
| --- | --- | --- |
| Upload | Hero, drop zone, job URL, collapsible JD paste, options, Tailor button | Idle checklist of agents |
| Review | Bullet editor with tags + revise box, live PDF preview, Approve | Agent activity, retries |
| Results | Score before → after, gaps, 4 output cards with copy / download | Run summary and trace link |

Known limits: drop-zone styling is approximate and there are no entry or hover animations.

## State, data and privacy

All state lives in memory for one browser session; nothing is written to a database or bucket.

- **Graph state:** one typed state object per run (inputs, JD analysis, resume model, edit plan, fact-check results, retry counts, rendered artifacts, outputs, errors). Final field list is defined in the LLD.
- **Checkpointing:** LangGraph in-memory checkpointer keyed by a per-session `thread_id`, so the graph can pause at Review and resume.
- **Files:** LaTeX builds run in a per-session temp folder, deleted after compile and on session end.
- **Keys:** a user's Gemini key is held only in session memory, never logged or traced.
- **Tracing redaction:** LangSmith receives node names, timings, token counts and scores; resume and JD text are masked.
- **Privacy note in UI:** "Your resume is processed for this session only and never stored."

## Deployment

One Docker container on Google Cloud Run, chosen because the app needs a full LaTeX toolchain that Streamlit Community Cloud cannot install easily.

| Setting | Value | Why |
| --- | --- | --- |
| Image | Python slim + TeX Live (latex-base, latex-extra, fonts-recommended) | `pdflatex` and Jake's packages; ~500 MB |
| Region | asia-south1 (Mumbai), changeable | Close to the main user base |
| Session affinity | On | Streamlit and the checkpointer keep each session in one instance's memory; affinity is best effort |
| Min instances | 1 | Avoid cold starts mid-demo |
| Max instances | 3 | Caps cost and the fallback key's spend |
| Request timeout | 3600 s | Streamlit keeps a long-lived WebSocket |
| Secrets | Secret Manager: fallback Gemini key, LangSmith key | Never in code or image |
| Logs | Cloud Logging, no resume text | Privacy |

**Sizing:** 2 vCPU and 2 GiB per instance with a low concurrency (about 10), because pdflatex compiles are CPU-bound. Final values are tuned after a load test.

**Gemini key strategy**

- The user pastes their own key (free tier works); it is used for that session only.
- No key → the shared fallback key, limited to a few runs per session and a daily cap per instance.
- Cap reached → a clear message asking for the user's own key.

**Accepted limits:** a session is lost if its instance restarts or scales in; the daily cap is per instance, not global.

## Security

Uploaded .tex files and job URLs come from strangers, so both are treated as untrusted input.

| Threat | Control |
| --- | --- |
| Malicious .tex runs shell commands (`\write18`) | `pdflatex -no-shell-escape`, `-interaction=nonstopmode`, 20 s timeout |
| .tex reads server files (`\input{/etc/passwd}`) | `openin_any=p` and `openout_any=p` (paranoid mode); compile in an isolated temp folder; reject `\input`/`\include` of absolute or parent paths before compile |
| Job URL used to reach internal services (SSRF, e.g. the Cloud Run metadata server) | http/https only; resolve the host and block private, loopback and link-local IPs; no redirects to blocked hosts; 5 s timeout; 2 MB cap |
| Oversized uploads | Resume file ≤ 2 MB; pasted JD ≤ 20,000 characters |
| Container compromise | Run as a non-root user; no credentials in the image |
| Prompt injection in JD or resume | Text passed as data; structured outputs only; no tools given to the LLM |

## Observability and evals

Every run is traced in LangSmith, and a 3-case eval set produces the numbers quoted in interviews.

**Tracing:** one trace per run, one span per node; records model, latency, tokens, retries, fact-check result and compile result. Resume and JD text are masked.

**Eval set:** 3 resume + JD pairs in `samples/` (one .tex in Jake's format, one PDF, one TXT), run by a script, not the UI.

| Metric | How it is measured |
| --- | --- |
| Compile success | PDF produced, exactly 1 page |
| Fact-check pass rate | Passed bullets ÷ changed bullets |
| Hallucination check | No skill in output that is absent from input (code check, independent of the LLM checker) |
| Match score lift | Deterministic keyword coverage after minus before |
| Latency and cost | From LangSmith per run |

**Match score** is deterministic: share of JD must-have and nice-to-have skills found in the resume text, weighted 2:1. No LLM in scoring, so the number is repeatable.

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Agent invents experience | Writer sees only parsed facts; LLM fact-checker + code check for new skills; failing bullet reverts to original after 2 retries |
| LaTeX fails to compile | Writer never outputs LaTeX; code escapes text; compile log maps error to a bullet, which reverts |
| Resume overflows 1 page | Page count after compile; hide least relevant bullet, max 3 passes |
| Job site blocks fetching (LinkedIn) | Pasted-JD fallback, shown when fetch fails or text is too short |
| Unknown .tex structure | Convert to our Jake's template instead of editing in place |
| Prompt injection in JD or resume text | Treated as data in prompts; structured outputs only; no tools exposed to the LLM |
| Fallback key abuse | Per-session run limit, daily cap, max 3 instances |
| Lost session on Cloud Run | Session affinity, min 1 instance; accepted for v1 |
| Gemini latency or rate limits | Fast model for most nodes, parallel branches, retry with backoff |

## Decisions log

All decided on 5 Dec 2026.

| Decision | Choice | Reason |
| --- | --- | --- |
| Orchestration | LangGraph | Parallel branches, loops, interrupts, checkpointing built in |
| LLM | Gemini, fast and strong tiers, swappable via config | Free tier for users; cost control |
| UI | Streamlit + custom CSS, Jellykit-style | Fits the build time; ~80% of the target look |
| Flow | 3 steps: Upload → Review → Results | One clear pause for the human |
| Resume format | LaTeX (Jake's Resume) → PDF | Professional, ATS-readable, predictable structure; A4 paper for India, UAE and Europe |
| Compiler | pdflatex (TeX Live), not Tectonic | Jake's template needs `\pdfgentounicode` |
| Editing | Bullet edits + "ask agent to revise"; no raw LaTeX | Simplest safe option |
| User edits | Trusted, tagged "edited by you" | User owns their facts |
| Fact-check failure | Keep original bullet after 2 retries | Never ship an unverified claim |
| Summary section | None | Keep the template pure |
| Inline formatting | Dropped in rewritten bullets | Simpler, safer escaping |
| Interview prep | 1-page brief of topics, keywords, stories, gaps, questions | Easier to read than a Q&A list |
| Outputs | Resume + cover letter as PDF; prep + message as text cards | Matches how each is used |
| Hosting | Docker on Cloud Run | Full TeX Live; sharable link |
| Keys | Bring your own, capped fallback | Protects quota |
| Storage | None; session memory only | Privacy |
| Tracing and evals | LangSmith + 3-case eval set | Hard numbers for interviews |
