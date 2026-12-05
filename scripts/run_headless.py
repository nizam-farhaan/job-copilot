"""Run the graph without the UI.

    python scripts/run_headless.py samples/case1            # real Gemini (GEMINI_API_KEY_DEV)
    python scripts/run_headless.py samples/case2 --fake     # offline fake LLM
    python scripts/run_headless.py samples/case1 --out out/case1

The key is read from settings and passed in config; it is never printed.
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from copilot import tracing  # noqa: E402
from copilot.config import settings  # noqa: E402
from copilot.graph import build_graph  # noqa: E402
from langgraph.types import Command  # noqa: E402

RESUME_NAMES = ("resume.tex", "resume.pdf", "resume.txt")


def load_case(case_dir: Path) -> dict:
    resume = next((case_dir / n for n in RESUME_NAMES if (case_dir / n).exists()), None)
    if resume is None:
        raise SystemExit(f"no resume.(tex|pdf|txt) in {case_dir}")
    return {
        "resume_bytes": resume.read_bytes(),
        "resume_filename": resume.name,
        "job_url": None,
        "jd_text": (case_dir / "jd.txt").read_text(encoding="utf-8"),
        "recruiter_name": None,
        "tone": "formal",
    }


def make_config(fake: bool) -> dict:
    cfg: dict = {"thread_id": str(uuid.uuid4())}
    if fake:
        from copilot.fake_llm import fake_factory
        cfg["llm_factory"] = fake_factory()[0]
    else:
        if not settings.dev_key:
            raise SystemExit("GEMINI_API_KEY_DEV is not set in .env (or use --fake)")
        cfg["api_key"] = settings.dev_key
    return {"configurable": cfg}


def print_summary(values: dict) -> None:
    jd, resume = values.get("jd"), values.get("resume")
    if jd:
        print(f"\n== JD: {jd.role} @ {jd.company or '?'} ({jd.seniority or 'n/a'})")
        print(f"   must have:    {', '.join(jd.must_have)}")
        print(f"   nice to have: {', '.join(jd.nice_to_have)}")
    if resume:
        print(f"\n== Resume ({resume.mode} mode): {resume.header.get('name', '?')}")
        for e in resume.entries:
            label = " | ".join(v for v in e.heading.values() if v)
            print(f"   [{e.id}] {label}")
            for b in e.bullets:
                flags = "".join([
                    "H" if b.hidden else "-", "C" if b.changed else "-",
                    {"passed": "P", "failed": "F", "reverted": "R"}.get(b.fact_status, "-")])
                print(f"      {flags} {b.id}: {b.text}")
        for s in resume.skills:
            print(f"   {s.category}: {', '.join(s.items)}")
    if "score_before" in values:
        print(f"\n== Score before: {values['score_before']}"
              + (f"  after: {values['score_after']}" if "score_after" in values else ""))
        print(f"   matched: {', '.join(values.get('matched', []))}")
        print(f"   missing: {', '.join(values.get('missing', []))}")
    for err in values.get("errors", []):
        print(f"   ! {err}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("case_dir", type=Path)
    ap.add_argument("--fake", action="store_true", help="use the offline fake LLM")
    ap.add_argument("--out", type=Path, help="write outputs (tex/pdf/md) here")
    ap.add_argument("--revise", metavar="INSTRUCTION",
                    help="at the review pause, ask for one revision first, then approve")
    ap.add_argument("--stop-at-review", action="store_true",
                    help="stop at the review pause instead of auto-approving")
    args = ap.parse_args()

    graph = build_graph()
    config = make_config(args.fake)
    t0 = time.perf_counter()
    revised = False
    payload = load_case(args.case_dir)
    kind = Path(payload["resume_filename"]).suffix.lstrip(".")
    while True:
        tracker = tracing.RunTracking(config["configurable"]["thread_id"], "dev", kind)
        paused = stream(graph, payload, tracker.config(config["configurable"]), t0)
        if not paused:
            tracing.attach_numbers(tracker.run_id, graph.get_state(config).values)
            tok = tracker.tokens()
            print(f"  tokens (last leg): {tok['total_tokens']}")
        if not paused or args.stop_at_review:
            break
        if args.revise and not revised:
            print(f"  review: revise -> {args.revise!r}")
            payload = Command(resume={"action": "revise", "edits": {}, "hide": [], "unhide": [],
                                      "instruction": args.revise})
            revised = True
        else:
            print("  review: approve")
            payload = Command(resume={"action": "approve", "edits": {}, "hide": [], "unhide": [],
                                      "instruction": None})
    values = graph.get_state(config).values
    if values.get("interview_prep_md"):
        print("\n" + values["interview_prep_md"])
    if values.get("recruiter_message"):
        m = values["recruiter_message"]
        print(f"== Recruiter message\nSubject: {m.subject}\n{m.body}\n")
    if values.get("cover_letter"):
        cl = values["cover_letter"]
        print("== Cover letter\n" + cl.greeting + "\n\n" + "\n\n".join(cl.paragraphs) + "\n")
    print_summary(values)
    for note in values.get("render_notes", []):
        print(f"   render: {note}")
    if values.get("page_count"):
        print(f"   pages: {values['page_count']}")
    if args.out:
        write_outputs(values, args.out)
    print(f"\nTotal {time.perf_counter() - t0:.1f}s")
    tracing.flush()


def stream(graph, payload, config, t0) -> bool:
    """Run until the graph ends or pauses. Returns True when paused at review."""
    for chunk in graph.stream(payload, config, stream_mode="updates"):
        if "__interrupt__" in chunk:
            print(f"  paused: review  ({time.perf_counter() - t0:.1f}s)")
            return True
        for node in chunk:
            print(f"  done: {node}  ({time.perf_counter() - t0:.1f}s)")
    return False


def write_outputs(values: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    files = {"resume.tex": values.get("tex"), "resume.pdf": values.get("pdf"),
             "cover_letter.pdf": values.get("cover_pdf"),
             "interview_prep.md": values.get("interview_prep_md")}
    msg = values.get("recruiter_message")
    if msg:
        files["recruiter_message.txt"] = f"Subject: {msg.subject}\n\n{msg.body}\n"
    for name, data in files.items():
        if not data:
            continue
        path = out / name
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_text(data, encoding="utf-8")
        print(f"   wrote {path}")


if __name__ == "__main__":
    main()
