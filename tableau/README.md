# Tableau dashboard: pass rate and usage

`make tableau` (`scripts/export_tableau.py`) writes three flat extracts to
`tableau/exports/`. Connect Tableau to them as text-file data sources.

| File | Grain | Source |
|---|---|---|
| `eval_history.csv` | one row per eval run | `eval/history.csv` |
| `eval_results.csv` | one row per question per run | `eval/runs/*/results.csv` |
| `usage.csv` | one row per question asked | `logs/usage.csv` |

## Sheets

1. **Pass-rate trend:** `eval_history`, x = `timestamp` (exact date), y = `pass_rate`
   (format as %). Label with `prompt_version`, with `label` in the tooltip. Add a
   reference line at the target.
2. **Pass rate by category:** `eval_results`, filtered to the latest `run_id`. Rows =
   `category`, measure = AVG(`passed_int`). Sort descending.
3. **Failure types:** `eval_results`, latest run, `passed_int = 0`. Bars of
   COUNT by `failure_type`, coloured by `category`.
4. **Review effectiveness:** `eval_history`, stacked bars per run of
   `failed_and_flagged` vs `failed_unflagged`.
5. **Usage volume:** `usage`, COUNT per week of `timestamp`, filter `source = cli`
   (exclude eval traffic).
6. **Review rate and latency:** `usage`, AVG(`needs_review`) per week, and the median of
   `latency_s`.

## Dashboard layout

KPI row: latest pass rate, questions asked (last 30 days), % flagged for review,
median latency. Below it: sheet 1 full width, then sheets 2 and 3 side by side, then
sheets 4 to 6.

Save the workbook as `tableau/nlqa_dashboard.twbx` once it is built against real
eval and usage data.
