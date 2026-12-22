# Natural-Language Analytics Assistant (Synthea + Snowflake) with an Evaluation Suite

Ask questions about patient data in plain English ("How many ER visits were there in
2022?"). The assistant writes Snowflake SQL, runs it, and returns the answer with a
confidence score. Low-confidence answers are flagged and sent to a human review queue
instead of being presented as fact.

The data is **[Synthea](https://github.com/synthetichealth/synthea) synthetic patient
data**, so no real patient information is used at any point (see
[Privacy and data](#privacy-and-data)).

```
question ─► retrieve from data dictionary (BM25 RAG) ─► Claude writes SQL + confidence
        ─► SQL guard (read-only, known tables, row cap) ─► Snowflake / DuckDB
        ─► confidence scoring ─► answer  ─or─►  "needs review" + review queue
                                    │
                                    └─► usage log ─► Tableau dashboard
```

## What's in the repo

| Path | What it is |
|---|---|
| [config/data_dictionary.yaml](config/data_dictionary.yaml) | Tables, columns, join paths and **business definitions** (age, "active", "diabetic", date ranges, readmission). This is the retrieval corpus. |
| [src/nlqa/retriever.py](src/nlqa/retriever.py) | Dependency-free BM25 over dictionary chunks, plus a synonym map ("ER" → `emergency`, "flu shot" → CVX 140). Deterministic, so eval runs are reproducible. |
| [src/nlqa/generator.py](src/nlqa/generator.py) | Claude call: structured JSON output (`sql`, `explanation`, `ambiguities`, `confidence`), adaptive thinking, server-side refusal fallback. |
| [src/nlqa/guard.py](src/nlqa/guard.py) | Parses SQL with sqlglot: exactly one SELECT, no DDL/DML, only dictionary tables, row cap. |
| [src/nlqa/review.py](src/nlqa/review.py) | Combines the model's confidence with checks the system can verify, and keeps the review queue. |
| [src/nlqa/db.py](src/nlqa/db.py) | Snowflake backend (read-only role), and a DuckDB backend that transpiles the same Snowflake SQL for local runs and CI. |
| [eval/questions.yaml](eval/questions.yaml) | **45 test questions** with reference SQL, a pass criterion and the failure mode each one probes. |
| [src/nlqa/evaluation/](src/nlqa/evaluation/) | Runner (executes generated and reference SQL against the same data and compares result sets), regression check against a baseline. |
| [scripts/jira_export.py](scripts/jira_export.py) | Eval failures → CSV for Jira's importer, labelled by failure type and category. |
| [scripts/export_tableau.py](scripts/export_tableau.py), [tableau/](tableau/) | Flat extracts and the dashboard spec for pass rate and usage. |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | One-page guide for analysts. |
| [docs/PROMPTS.md](docs/PROMPTS.md), [docs/FAILURE_MODES.md](docs/FAILURE_MODES.md) | Prompt record and the failure taxonomy / lessons log. |

## Quick start

```bash
make install                         # venv + package
make test                            # unit tests + all 45 reference queries on a fixture DB
make selfcheck                       # harness self-check: reference SQL vs itself = 45/45
```

Credentials for Claude: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`

The default model is `claude-opus-5-6` (set `NLQA_MODEL` to change it). That model
requires 30-day data retention on the API organization. Only synthetic data and the
data dictionary are sent.

### Local data (DuckDB)

```bash
# generate Synthea data (Java): ./run_synthea -p 1000 --exporter.csv.export true Massachusetts
python scripts/load_synthea.py duckdb --csv-dir ~/synthea/output/csv
cp .env.example .env                 # NLQA_BACKEND=duckdb
nlqa ask "How many patients currently have hypertension?"
```

No Synthea export yet? `make fixture` builds a 300-patient synthetic DB with the same
schema (set `NLQA_DUCKDB_PATH=data/fixture.duckdb`).

### Snowflake

1. Run [sql/snowflake_setup.sql](sql/snowflake_setup.sql) as an admin. It creates `SYNTHEA.RAW`, a warehouse and the `NLQA_READONLY` role.
2. `pip install -e '.[snowflake]'` and `python scripts/load_synthea.py snowflake --csv-dir ...`
3. Set `NLQA_BACKEND=snowflake` and the `SNOWFLAKE_*` variables in `.env`.

## Using it

```bash
nlqa ask "What is the average length of stay for inpatient encounters?"
nlqa context "How many ER visits in 2022?"      # what retrieval feeds the model (no LLM call)
nlqa review list                                 # pending low-confidence answers
nlqa review corrected <id> --sql "SELECT ..." --note "needs COUNT(DISTINCT PATIENT)"
nlqa review approved <id>
```

## Human review step

Each answer gets a confidence score built from:

* the model's own probability that its SQL answers the question as written;
* −0.1 for each ambiguity the model lists (max −0.3);
* −0.15 if the SQL uses a table that retrieval never surfaced (the model went off the dictionary);
* −0.2 if the query returns no rows, and a score of 0 if it errors or the guard rejects it;
* −0.1 if a fallback model answered.

Below `NLQA_REVIEW_THRESHOLD` (default 0.7), the CLI shows a **NEEDS REVIEW** banner
and the answer goes to `logs/review_queue.jsonl`. An analyst approves it, corrects it
or rejects it. The eval summary reports how many failed answers were flagged
(`failed_and_flagged`) and how many slipped through unflagged (`failed_unflagged`).
That second number is the one to drive down.

## Evaluation

Each of the 45 questions in [eval/questions.yaml](eval/questions.yaml) has:

* **reference SQL**, checked against the source data: the test suite runs every query
  on the fixture DB, and the runner re-runs it against the live data on every eval;
* a **pass criterion**: `scalar` (the first-row answer matches), `unordered` (same
  multiset of rows, with column names/order ignored and extra columns allowed), or
  `ordered`. Numbers use a relative tolerance and counts must match exactly;
* a **risk** tag naming the failure mode the question targets, such as date range,
  definition, distinct patients vs rows, latest value per patient, or join on encounter id.

```bash
make eval LABEL="baseline"       # writes eval/runs/<id>/results.csv + summary.json, appends eval/history.csv
make baseline                    # accept it
# ... change the prompt or the data dictionary ...
make eval LABEL="half-open date ranges in dictionary"
make regression                  # fixed / regressed questions; exit 1 on any regression
make jira                        # failures -> tableau/exports/jira_import.csv
make tableau                     # extracts for the dashboard
```

Results are written to `eval/history.csv` by the runner. Report pass rates from that
file, not by hand.

## Privacy and data

* **Synthetic data only.** Synthea generates realistic but fictional patients. The
  assistant has never been connected to real PHI, and this README is not evidence that
  it is safe to connect to real PHI.
* **What leaves the warehouse:** the data dictionary excerpt and the question go to
  the LLM. Query *results* are not sent to the model.
* **Least privilege:** the Snowflake role is read-only on one schema, with a statement
  timeout. The SQL guard rejects anything except a single SELECT on known tables.
* The prompt tells the model not to return names or addresses unless asked, and the
  guard warns on `SELECT *` from PATIENTS.

## Limitations

* **Synthetic ≠ real.** Synthea's disease models, costs and coding are simplified. A
  pass rate here says nothing about accuracy on real EHR data, which has messier coding,
  missing values and local conventions.
* **45 questions is a small test set.** It covers the failure modes listed above, not
  the full space of questions people will ask. A high pass rate on it does not mean the
  tool is reliable in general.
* **Definitions are choices.** "Age as of 2025-01-01", "active = STOP IS NULL" and the
  30-day readmission rule are conventions written in the dictionary. Someone with a
  different definition will get a different answer, correctly computed.
* **Confidence is heuristic.** Model self-confidence is not calibrated. The extra
  checks catch some wrong answers, but a confident wrong answer can still get through.
  That is why the eval tracks `failed_unflagged`.
* **Retrieval is lexical.** BM25 plus synonyms misses paraphrases that share no words
  with the dictionary. Add synonyms or definitions when that happens.
* **The fixture DB is for testing the harness only.** Its values are random and not
  clinically meaningful.

## Bias risks

* Synthea's population mirrors US census distributions for the simulated state.
  Subgroup counts can be small, so per-race or per-county averages can be unstable.
  Report the denominator with any subgroup comparison.
* Race and ethnicity in Synthea are simulated attributes. Differences between groups
  reflect the simulator's modules, not real disparities, and must not be presented as
  findings about real populations.
* The LLM may default to a particular reading of words like "men/women" (mapped to the
  `GENDER` field, recorded as M/F) or "Hispanic". The dictionary pins these down
  explicitly. Check the explanation shown with every answer.
* The eval set was written by one person. Questions reflect one analyst's phrasing and
  priorities. Add questions from other users before trusting the pass rate.

## Escalation path

1. **Answer flagged NEEDS REVIEW:** treat it as a draft. Don't share it until an analyst
   approves or corrects it in the review queue.
2. **Answer looks wrong but was not flagged:** don't use it. Record the question, SQL
   and expected answer in the review queue (`nlqa review corrected ...`) and add the
   question to `eval/questions.yaml` so the eval covers it.
3. **Repeated failures on a topic:** open a Jira issue (`make jira` produces the
   import file). Triage the root cause into dictionary, prompt, retrieval or data, and
   fix the data dictionary first.
4. **Anything that looks like real patient data, or a query that tries to write or
   read outside `SYNTHEA.RAW`:** stop and notify the data owner. The role and the guard
   should make both impossible, so either one means something is misconfigured.
5. **Decisions with clinical, financial or policy consequences:** the assistant is an
   exploration aid. Results must be reproduced by an analyst with reviewed SQL.

## Tests

`make test` runs 78 tests with no API key or warehouse. They cover the SQL guard,
retrieval, result comparison, confidence scoring and the review queue, plus an
end-to-end pipeline run with a stub LLM, and run every reference query against a
freshly generated fixture DB. CI runs them on every push.
