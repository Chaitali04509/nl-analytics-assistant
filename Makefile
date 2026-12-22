PY ?= .venv/bin/python

.PHONY: install fixture test selfcheck eval regression baseline jira tableau

install:
	python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'

fixture:            ## small synthetic DB for tests and offline demos
	$(PY) scripts/make_fixture.py --out data/fixture.duckdb

test:
	$(PY) -m pytest -q

selfcheck: fixture  ## reference SQL vs itself: proves the harness, not the model
	$(PY) -m nlqa.evaluation.runner --mode reference --db data/fixture.duckdb

eval:               ## full run with the LLM against NLQA_BACKEND
	$(PY) -m nlqa.evaluation.runner --label "$(LABEL)"

regression:         ## latest run vs eval/baseline.csv; exits 1 on regressions
	$(PY) -m nlqa.evaluation.regression

baseline:           ## accept the latest run as the new baseline
	$(PY) -m nlqa.evaluation.regression --promote

jira:               ## failures of the latest run -> Jira CSV import
	$(PY) scripts/jira_export.py

tableau:            ## eval history + usage log -> tableau/exports/*.csv
	$(PY) scripts/export_tableau.py
