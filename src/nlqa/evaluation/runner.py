"""Run the evaluation set.

    python -m nlqa.evaluation.runner                       # full run with the LLM
    python -m nlqa.evaluation.runner --mode reference      # harness self-check, no LLM
    python -m nlqa.evaluation.runner --ids Q12 Q44 --label "date-range fix"

Writes eval/runs/<run_id>/results.csv and summary.json, and appends a line to
eval/history.csv (the source for the pass-rate trend in the Tableau dashboard).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import yaml

from nlqa.config import REPO_ROOT, get_settings
from nlqa.db import DuckDBBackend, get_backend
from nlqa.evaluation.compare import compare
from nlqa.prompts import PROMPT_VERSION

QUESTIONS_PATH = REPO_ROOT / "eval" / "questions.yaml"
RUNS_DIR = REPO_ROOT / "eval" / "runs"
HISTORY_PATH = REPO_ROOT / "eval" / "history.csv"

RESULT_FIELDS = [
    "run_id", "question_id", "category", "question", "passed", "failure_type", "detail",
    "confidence", "needs_review", "latency_s", "generated_sql", "reference_sql", "risk",
]
HISTORY_FIELDS = [
    "run_id", "timestamp", "label", "mode", "backend", "model", "prompt_version",
    "n_questions", "n_passed", "pass_rate", "flagged", "failed_and_flagged", "failed_unflagged",
]


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict]:
    with open(path) as f:
        return yaml.safe_load(f)["questions"]


def classify_error(error: str) -> str:
    if error.startswith("generation"):
        return "generation_error"
    if error.startswith("guard"):
        return "guard_rejected"
    if error.startswith("model declined"):
        return "declined"
    return "execution_error"


def run(mode: str, ids: list[str] | None, label: str, db: str | None) -> dict:
    settings = get_settings()
    if db:
        settings = replace(settings, backend="duckdb", duckdb_path=Path(db).resolve())
    backend = get_backend(settings)
    questions = [q for q in load_questions() if not ids or q["id"] in ids]

    assistant = None
    if mode == "generated":
        from nlqa.assistant import Assistant

        assistant = Assistant(settings, backend)

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rows: list[dict] = []
    for q in questions:
        rec = {
            "run_id": run_id, "question_id": q["id"], "category": q["category"], "question": q["question"],
            "passed": False, "failure_type": "", "detail": "", "confidence": "", "needs_review": "",
            "latency_s": "", "generated_sql": "", "reference_sql": q["reference_sql"].strip(), "risk": q.get("risk", ""),
        }
        try:
            ref = backend.run(q["reference_sql"])
        except Exception as e:
            rec.update(failure_type="reference_error", detail=str(e).splitlines()[0][:300])
            rows.append(rec)
            print(f"{q['id']}  REFERENCE ERROR  {rec['detail']}")
            continue

        if mode == "reference":
            gen_result, error = backend.run(q["reference_sql"]), None
            rec.update(generated_sql=rec["reference_sql"], confidence=1.0, needs_review=False, latency_s=0)
        else:
            a = assistant.ask(q["question"], source="eval", enqueue_review=False)
            gen_result, error = a.result, a.error
            rec.update(generated_sql=a.sql, confidence=a.confidence.score,
                       needs_review=a.confidence.needs_review, latency_s=a.latency_s)

        if error:
            rec.update(failure_type=classify_error(error), detail=error[:300])
        else:
            ok, detail = compare(ref, gen_result, q.get("match", "unordered"), float(q.get("tolerance", 0.01)))
            failure = "" if ok else ("empty_result" if not gen_result.rows else "result_mismatch")
            rec.update(passed=ok, failure_type=failure, detail=detail)
        rows.append(rec)
        flag = " [review]" if rec["needs_review"] is True else ""
        print(f"{q['id']}  {'PASS' if rec['passed'] else 'FAIL':4s}  {rec['failure_type'] or ''}{flag}  {rec['detail'] if not rec['passed'] else ''}")

    return _write(run_id, rows, mode, label, settings, backend.name)


def _write(run_id: str, rows: list[dict], mode: str, label: str, settings, backend_name: str) -> dict:
    out = RUNS_DIR / run_id
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RESULT_FIELDS)
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    passed = sum(1 for r in rows if r["passed"])
    flagged = [r for r in rows if r["needs_review"] is True]
    failed = [r for r in rows if not r["passed"]]
    by_cat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        by_cat[r["category"]][0] += int(bool(r["passed"]))
        by_cat[r["category"]][1] += 1
    summary = {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "label": label,
        "mode": mode,
        "backend": backend_name,
        "model": settings.model if mode == "generated" else "reference",
        "prompt_version": PROMPT_VERSION,
        "n_questions": n,
        "n_passed": passed,
        "pass_rate": round(passed / n, 4) if n else 0.0,
        "flagged": len(flagged),
        # how well the review step catches bad answers
        "failed_and_flagged": sum(1 for r in failed if r["needs_review"] is True),
        "failed_unflagged": sum(1 for r in failed if r["needs_review"] is not True),
        "by_category": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_cat.items())},
        "failure_types": dict(Counter(r["failure_type"] for r in failed)),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))

    new = not HISTORY_PATH.exists()
    with open(HISTORY_PATH, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HISTORY_FIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(summary)

    print(f"\npass rate {passed}/{n} = {summary['pass_rate']:.1%}   flagged for review: {len(flagged)}")
    print(f"failures caught by review: {summary['failed_and_flagged']}/{len(failed)}")
    print(f"by category: {summary['by_category']}")
    print(f"results: {out / 'results.csv'}")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["generated", "reference"], default="generated")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--label", default="")
    ap.add_argument("--db", help="DuckDB file to run against (overrides NLQA_BACKEND)")
    args = ap.parse_args(argv)
    summary = run(args.mode, args.ids, args.label, args.db)
    return 0 if summary["n_passed"] == summary["n_questions"] or args.mode == "generated" else 1


if __name__ == "__main__":
    sys.exit(main())
