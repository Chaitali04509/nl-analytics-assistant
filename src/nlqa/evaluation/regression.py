"""Regression check: compare a run against the accepted baseline.

    python -m nlqa.evaluation.regression                 # latest run vs eval/baseline.csv
    python -m nlqa.evaluation.regression --promote       # accept latest run as new baseline

Exits 1 if any question that passed in the baseline now fails, so it can gate a
prompt or dictionary change in CI.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from pathlib import Path

from nlqa.config import REPO_ROOT

RUNS_DIR = REPO_ROOT / "eval" / "runs"
BASELINE = REPO_ROOT / "eval" / "baseline.csv"


def latest_run() -> Path:
    runs = sorted(p for p in RUNS_DIR.iterdir() if (p / "results.csv").exists())
    if not runs:
        sys.exit("no eval runs found; run `python -m nlqa.evaluation.runner` first")
    return runs[-1] / "results.csv"


def load(path: Path) -> dict[str, dict]:
    with open(path) as f:
        return {r["question_id"]: r for r in csv.DictReader(f)}


def passed(r: dict | None) -> bool:
    return bool(r) and str(r["passed"]).lower() == "true"


def diff(baseline: dict[str, dict], current: dict[str, dict]) -> tuple[list[str], list[str]]:
    regressions = [q for q in baseline if passed(baseline[q]) and q in current and not passed(current[q])]
    fixes = [q for q in current if passed(current[q]) and not passed(baseline.get(q))]
    return sorted(regressions), sorted(fixes)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, help="results.csv to check (default: latest run)")
    ap.add_argument("--baseline", type=Path, default=BASELINE)
    ap.add_argument("--promote", action="store_true", help="copy the run to the baseline")
    args = ap.parse_args(argv)
    run_path = args.run or latest_run()

    if args.promote:
        shutil.copy(run_path, args.baseline)
        print(f"baseline <- {run_path}")
        return 0
    if not args.baseline.exists():
        print("no baseline yet; promote a run with --promote")
        return 0

    base, cur = load(args.baseline), load(run_path)
    regressions, fixes = diff(base, cur)
    b_rate = sum(map(passed, base.values())) / max(len(base), 1)
    c_rate = sum(map(passed, cur.values())) / max(len(cur), 1)
    print(f"baseline {b_rate:.1%}  ->  current {c_rate:.1%}")
    print(f"fixed ({len(fixes)}): {' '.join(fixes) or '-'}")
    print(f"regressed ({len(regressions)}): {' '.join(regressions) or '-'}")
    for q in regressions:
        print(f"  {q}: {cur[q]['failure_type']} — {cur[q]['detail']}")
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
