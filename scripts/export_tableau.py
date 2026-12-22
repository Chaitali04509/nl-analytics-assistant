"""Build flat CSVs for the Tableau dashboard (see tableau/README.md).

    python scripts/export_tableau.py

Outputs in tableau/exports/:
  eval_history.csv   one row per eval run   -> pass-rate trend
  eval_results.csv   one row per question per run -> pass rate by category / failure type
  usage.csv          one row per question asked -> usage volume, review rate, latency
"""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tableau" / "exports"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    history = ROOT / "eval" / "history.csv"
    if history.exists():
        shutil.copy(history, OUT / "eval_history.csv")

    runs = sorted((ROOT / "eval" / "runs").glob("*/results.csv"))
    n = 0
    if runs:
        with open(OUT / "eval_results.csv", "w", newline="") as out:
            writer = None
            for run in runs:
                with open(run) as f:
                    for row in csv.DictReader(f):
                        row = {k: v for k, v in row.items() if k not in ("generated_sql", "reference_sql")}
                        row["passed_int"] = 1 if row["passed"].lower() == "true" else 0
                        if writer is None:
                            writer = csv.DictWriter(out, fieldnames=list(row))
                            writer.writeheader()
                        writer.writerow(row)
                        n += 1

    usage = ROOT / "logs" / "usage.csv"
    if usage.exists():
        shutil.copy(usage, OUT / "usage.csv")
    print(f"eval runs: {len(runs)}  result rows: {n}  usage log: {'yes' if usage.exists() else 'none yet'}")
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
