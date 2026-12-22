"""Turn eval failures into a CSV for Jira's CSV importer (System > External system import > CSV).

    python scripts/jira_export.py                       # latest run
    python scripts/jira_export.py --run eval/runs/<id>/results.csv --out failures.csv

One issue per failing question. Labels carry the failure type and category so the
board can be grouped by root cause; set the Root cause field by hand after triage
(e.g. ambiguous-definition, date-range-join, vocabulary, cohort-logic).
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nlqa.evaluation.regression import latest_run  # noqa: E402

PRIORITY = {"execution_error": "High", "guard_rejected": "High", "result_mismatch": "Medium",
            "empty_result": "Medium", "generation_error": "Medium", "declined": "Low", "reference_error": "Highest"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path)
    ap.add_argument("--out", type=Path, default=Path("tableau/exports/jira_import.csv"))
    ap.add_argument("--project", default="NLQA")
    a = ap.parse_args()
    run = a.run or latest_run()
    with open(run) as f:
        failures = [r for r in csv.DictReader(f) if r["passed"].lower() != "true"]

    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Project Key", "Issue Type", "Summary", "Priority", "Labels", "Labels", "Labels", "Description"])
        for r in failures:
            desc = (
                f"*Question* ({r['question_id']}): {r['question']}\n\n"
                f"*Failure:* {r['failure_type']} — {r['detail']}\n"
                f"*Designed risk:* {r['risk'] or 'n/a'}\n"
                f"*Confidence:* {r['confidence']}  *Flagged for review:* {r['needs_review']}\n\n"
                f"*Generated SQL*\n{{code:sql}}\n{r['generated_sql']}\n{{code}}\n\n"
                f"*Reference SQL*\n{{code:sql}}\n{r['reference_sql']}\n{{code}}\n\n"
                f"Run: {r['run_id']}"
            )
            w.writerow([a.project, "Bug", f"[{r['question_id']}] {r['question'][:90]}",
                        PRIORITY.get(r["failure_type"], "Medium"), "nlqa-eval",
                        r["failure_type"] or "unknown", r["category"], desc])
    print(f"{len(failures)} issues -> {a.out}")


if __name__ == "__main__":
    main()
