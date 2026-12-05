"""Real-model evals over samples/ -> evals/report.md.

    python scripts/run_evals.py                 # all cases, real Gemini (GEMINI_API_KEY_DEV)
    python scripts/run_evals.py --cases 1 3     # a subset
    python scripts/run_evals.py --pause 60      # seconds between cases (free tier: 15 req/min)

Each case runs headless with auto-approve. Columns follow docs/LLD.md 'Eval set', plus
skill prominence (owner decision, option C). The key is never printed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langgraph.types import Command  # noqa: E402

from copilot import tracing  # noqa: E402
from copilot.config import settings  # noqa: E402
from copilot.graph import build_graph  # noqa: E402
from copilot.services.checks import resume_skill_violations  # noqa: E402
from copilot.services.keys import friendly_error  # noqa: E402
from scripts.run_headless import load_case  # noqa: E402

APPROVE = {"action": "approve", "edits": {}, "hide": [], "unhide": [], "instruction": None}
CASES = {1: "Jake .tex + backend/data platform", 2: "PDF + payments backend",
         3: "TXT + data analyst"}


def run_case(n: int, fake: bool = False) -> dict:
    case_dir = ROOT / "samples" / f"case{n}"
    inputs = load_case(case_dir)
    graph = build_graph()
    thread = str(uuid.uuid4())
    configurable: dict = {"thread_id": thread}
    if fake:
        from copilot.fake_llm import fake_factory
        configurable["llm_factory"] = fake_factory()[0]
    else:
        configurable["api_key"] = settings.dev_key
    kind = Path(inputs["resume_filename"]).suffix.lstrip(".")
    trackers: list[tracing.RunTracking] = []
    t0 = time.perf_counter()
    payload: object = inputs
    error = None
    try:
        for _ in range(3):                         # first run, then resume after the pause
            tr = tracing.RunTracking(thread, "dev", kind)
            trackers.append(tr)
            paused = False
            for chunk in graph.stream(payload, tr.config(configurable), stream_mode="updates"):
                if "__interrupt__" in chunk:
                    paused = True
                    break
            if not paused:
                break
            payload = Command(resume=APPROVE)
    except Exception as exc:  # noqa: BLE001 - record and continue with the next case
        error = friendly_error(exc, "user")
    seconds = time.perf_counter() - t0
    values = graph.get_state({"configurable": {"thread_id": thread}}).values

    resume = values.get("resume")
    bullets = resume.all_bullets() if resume else []
    attempted = [b for b in bullets if b.fact_status in ("passed", "reverted")
                 and not b.edited_by_user]
    passed = [b for b in attempted if b.fact_status == "passed"]
    violations = (resume_skill_violations(resume.full_original_text(), resume.visible_text(),
                                          values.get("jd")) if resume else [])
    tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    for tr in trackers:
        for k, v in tr.tokens().items():
            tokens[k] += v
    numbers = tracing.run_numbers(values)
    row = {
        "case": n, "label": CASES.get(n, ""), "mode": resume.mode if resume else "-",
        "compile_ok": bool(numbers["compile_ok"]), "pages": int(numbers["page_count"]),
        "changed": len(attempted), "passed": len(passed),
        "fact_pass_rate": (len(passed) / len(attempted)) if attempted else None,
        "reverted": int(numbers["reverted_count"]), "retries": int(numbers["retries_total"]),
        "new_skill_violations": len(violations), "violations": violations,
        "score_before": numbers["score_before"], "score_after": numbers["score_after"],
        "prominence_before": numbers["prominence_before"],
        "prominence_after": numbers["prominence_after"],
        "seconds": round(seconds, 1), "tokens": tokens["total_tokens"],
        "outputs_ok": bool(values.get("cover_letter") and values.get("interview_prep_md")
                           and values.get("recruiter_message")),
        "error": error, "trace_url": trackers[-1].trace_url() if trackers else None,
    }
    if trackers:
        tracing.attach_numbers(trackers[-1].run_id, values,
                               {"new_skill_violations": float(len(violations)),
                                "seconds": float(seconds)})
    return row


def fmt(v, pct=False) -> str:
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "yes" if v else "**no**"
    if pct:
        return f"{100 * v:.0f}%"
    return f"{v:.1f}" if isinstance(v, float) else str(v)


def report(rows: list[dict], fake: bool) -> str:
    when = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    model = "fake LLM" if fake else f"{settings.fast_model} (fast) / {settings.strong_model} (strong)"
    lines = [
        "# Eval report", "",
        f"{when} · {model} · {len(rows)} case(s) · auto-approve, no user edits", "",
        "| Case | Input | Compile ok | Pages | Fact pass rate | Reverted | Retries | New-skill violations "
        "| Coverage before → after | Prominence before → after (lift) | Seconds | Tokens | All outputs |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lift = r["prominence_after"] - r["prominence_before"]
        lines.append(
            f"| {r['case']} | {r['label']} ({r['mode']}) | {fmt(r['compile_ok'])} | {r['pages']} "
            f"| {fmt(r['fact_pass_rate'], pct=True)} ({r['passed']}/{r['changed']}) | {r['reverted']} "
            f"| {r['retries']} | {r['new_skill_violations']} "
            f"| {r['score_before']:.1f} → {r['score_after']:.1f} "
            f"| {r['prominence_before']:.1f} → {r['prominence_after']:.1f} ({lift:+.1f}) "
            f"| {r['seconds']:.1f} | {r['tokens']} | {fmt(r['outputs_ok'])} |")
    ok = [r for r in rows if not r["error"]]
    if ok:
        rates = [r["fact_pass_rate"] for r in ok if r["fact_pass_rate"] is not None]
        changed = sum(r["changed"] for r in ok)
        passed = sum(r["passed"] for r in ok)
        lines += ["", "## Summary vs HLD targets", "",
                  "| Metric | Target | Result |", "| --- | --- | --- |",
                  f"| PDF compiles, exactly 1 page | 100% | "
                  f"{sum(r['compile_ok'] for r in ok)}/{len(ok)} |",
                  f"| Fact-check pass rate after retries | ≥ 95% of bullets | "
                  f"{(100 * passed / changed):.0f}% ({passed}/{changed} changed bullets) |"
                  if changed else "| Fact-check pass rate after retries | ≥ 95% | n/a |",
                  f"| New-skill violations (code check) | 0 | "
                  f"{sum(r['new_skill_violations'] for r in ok)} |",
                  f"| Skill prominence lift | replaces '+15 match lift' (option C) | "
                  f"{sum(r['prominence_after'] - r['prominence_before'] for r in ok) / len(ok):+.1f} avg |",
                  f"| Coverage (match score) lift | n/a by design | "
                  f"{sum(r['score_after'] - r['score_before'] for r in ok) / len(ok):+.1f} avg |",
                  f"| End-to-end time (incl. outputs) | < 90 s to review | "
                  f"{max(r['seconds'] for r in ok):.1f} s max |"]
        _ = rates
    errs = [r for r in rows if r["error"]]
    if errs:
        lines += ["", "## Errors", ""] + [f"- case {r['case']}: {r['error']}" for r in errs]
    viol = [r for r in rows if r["violations"]]
    if viol:
        lines += ["", "## New-skill violations", ""] + [
            f"- case {r['case']}: {', '.join(r['violations'])}" for r in viol]
    traces = [r for r in rows if r.get("trace_url")]
    if traces:
        lines += ["", "## Traces (text masked)", ""] + [
            f"- case {r['case']}: {r['trace_url']}" for r in traces]
    lines += ["", "Notes: fact pass rate = bullets that passed ÷ bullets the writer changed "
              "(reverted ones count as failures). Coverage can't rise without adding skills, which "
              "the honesty rules forbid; prominence measures what tailoring changes (bullet order "
              "and exact wording). Tokens are counted locally from model usage metadata.", ""]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, nargs="*", default=[1, 2, 3])
    ap.add_argument("--pause", type=float, default=45.0, help="seconds between cases")
    ap.add_argument("--fake", action="store_true", help="offline fake LLM (pipeline check only)")
    ap.add_argument("--out", type=Path, default=ROOT / "evals" / "report.md")
    args = ap.parse_args()
    if not args.fake and not settings.dev_key:
        raise SystemExit("GEMINI_API_KEY_DEV is not set in .env (or use --fake)")
    print(f"tracing: {'on' if tracing.tracing_enabled() else 'off'}")
    rows = []
    for i, n in enumerate(args.cases):
        if i and not args.fake:
            print(f"  pausing {args.pause:.0f}s for the rate limit")
            time.sleep(args.pause)
        print(f"case {n} ...", flush=True)
        row = run_case(n, fake=args.fake)
        print(f"  {json.dumps({k: row[k] for k in ('compile_ok', 'pages', 'fact_pass_rate', 'reverted', 'new_skill_violations', 'score_before', 'score_after', 'prominence_before', 'prominence_after', 'seconds', 'tokens', 'error')})}")
        rows.append(row)
    tracing.flush()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(rows, args.fake), encoding="utf-8")
    (args.out.parent / "results.json").write_text(json.dumps(rows, indent=1, default=str),
                                                  encoding="utf-8")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
