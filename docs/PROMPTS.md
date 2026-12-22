# Prompts

The prompt lives in [src/nlqa/prompts.py](../src/nlqa/prompts.py). Every eval run
records `PROMPT_VERSION`, so the pass-rate history in `eval/history.csv` can be tied
to the prompt that produced it. **Bump the version on any change to the system prompt
or output schema, and add an entry below with the eval run IDs before and after.**

## Structure (v1)

1. **Role and grounding rule:** use only tables, columns, codes and definitions present
   in the retrieved context. When something is missing, report it as an ambiguity
   instead of guessing.
2. **Hard rules** for the recurring failure modes:
   * patients vs rows (`COUNT(DISTINCT PATIENT)`);
   * half-open date ranges on the correct date column (never `BETWEEN` on timestamps);
   * join clinical tables to ENCOUNTERS on the encounter id, not on patient plus dates;
   * `TRY_CAST(VALUE AS FLOAT)` on observations;
   * coded filters over description text;
   * minimal columns, with no names or addresses unless asked.
3. **Confidence instructions:** define confidence as the probability that the SQL
   answers the question *as a careful analyst would read it*, and say what should lower it.
4. **Structured output** (JSON schema enforced by the API): `sql`, `explanation`,
   `tables_used`, `ambiguities`, `confidence`.

The user turn is the retrieved dictionary context followed by the question.

## Reusable pattern

Use the same pattern for any NL-to-SQL tool over a documented schema:

* Put business definitions **in the retrieved corpus**, not in the prompt. The prompt
  stays short and stable, and each definition is fixed in one place.
* Ask for the explanation and the ambiguities **alongside** the SQL. The explanation is
  what a non-technical user checks. The ambiguities feed the review step.
* Keep the rules in the prompt for failure modes that cut across tables. Put
  table-specific facts in the dictionary.

## Change log

| Version | Change | Eval run before → after | Pass rate before → after |
|---|---|---|---|
| v1 | Initial prompt | — | (fill in from `eval/history.csv`) |
