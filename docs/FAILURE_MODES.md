# Failure modes, triage and lessons

## Taxonomy

The eval runner assigns each failing question a **failure type**:

| failure_type | Meaning | Usual fix |
|---|---|---|
| `result_mismatch` | Ran, but returned a different answer | Usually a definition or a wrong date range. Check the explanation. |
| `empty_result` | Ran, returned nothing | Wrong code or literal (e.g. `'Emergency'` vs `'emergency'`), or a date range that excludes the data |
| `execution_error` | Warehouse rejected it | Hallucinated column, dialect issue, type mismatch on `VALUE` |
| `guard_rejected` | Unsafe or unknown table | Model went outside the dictionary |
| `generation_error` | No usable model output | API error, refusal or truncated JSON |
| `declined` | Model said the question isn't answerable | Fine if it really isn't. Otherwise the dictionary is missing something |

Triage then assigns a **root cause** by hand (the Jira label added during triage):

| Root cause | Typical example | Fix in |
|---|---|---|
| `ambiguous-definition` | "current hypertension" read as ever-diagnosed; age by calendar year instead of birthday | `definitions:` in the data dictionary |
| `date-range-join` | `YEAR(START) = 2023` on the wrong table; `BETWEEN` dropping the last day; conditions joined to encounters on patient + overlapping dates | dictionary definition plus prompt rule |
| `vocabulary` | "ER", "flu shot", "facility" not mapped to schema terms | retriever `SYNONYMS` or column descriptions |
| `count-grain` | `COUNT(*)` on a clinical table when the question asks for patients | prompt rule |
| `latest-value` | averaging every BMI reading when the question asks for the current one | dictionary definition |
| `retrieval-miss` | the needed definition was not in the top-k (check with `nlqa context "..."`) | synonyms, k, or definition wording |
| `reference-bug` | the reference SQL itself was wrong | `eval/questions.yaml`, then re-run everything |

## Workflow

1. `make eval LABEL="..."`, then `make regression` to compare against the baseline.
2. `make jira` writes one importable issue per failing question.
3. For each issue, run `nlqa context "<question>"` to check whether retrieval surfaced
   what was needed, then assign a root cause.
4. Fix in the order dictionary → retrieval → prompt. Dictionary fixes are the
   cheapest and the least likely to cause regressions elsewhere.
5. Re-run. Promote the run to baseline only if `make regression` shows no regressions.

## Lessons log

Add an entry each time a fix changes the pass rate. Copy the numbers from
`eval/history.csv`.

| Date | Run IDs | Root cause | Change | Questions fixed | Regressions |
|---|---|---|---|---|---|
| 2026-12-22 | reference self-check on a real Synthea export (1,136 patients, seed 42) | `reference-bug` | Prediabetes is SNOMED 714628002 in current Synthea, not 15777000. The old code made Q22 return 0 on real data while passing on the fixture. Fixed in the dictionary, Q22 and the fixture | Q22 (reference) | none |
| 2026-12-22 | same | `ambiguous-definition` | Real CONDITIONS rows include social and administrative entries ('Medication review due (situation)', employment findings) that top any "most common conditions" ranking. Added a definition (rank only `(disorder)` rows) and updated Q20 | Q20 (reference) | none |
| 2026-12-22 | same | data loading | Real export has 4 extra encounter classes (virtual, home, snf, hospice), codes inferred as integers and timestamps shifted to local time. Dictionary updated; loader keeps codes as text and the DuckDB session uses UTC | — | none |

Lesson from these: a fixture built from my own assumptions agrees with my own
assumptions. Check reference SQL against a real export before trusting it.
