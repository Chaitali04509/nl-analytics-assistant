# User guide: asking questions about the Synthea data

**What it is:** type a question in plain English and get an answer computed from the
synthetic patient dataset, along with the SQL that produced it.

## Ask

```bash
nlqa ask "How many patients got a flu shot in 2024?"
```

You get back a **confidence score**, a **one-line explanation** of how the question was
interpreted, the **SQL**, and the **result table**.

## Read the answer

* **Check the explanation first.** It tells you how your words were interpreted, for
  example "living patients = no death date" or "2024 = Jan 1 to Dec 31". If that's not
  what you meant, rephrase.
* **⚠ NEEDS REVIEW** means the system isn't confident. The reasons are listed under
  the banner. Treat the answer as a draft until an analyst approves it (`nlqa review list`).
* An answer without the banner can still be wrong. For anything you'll share, read the SQL
  or ask an analyst.

## Ask good questions

| Do | Instead of |
|---|---|
| "How many **patients** had an ER visit in 2023?" | "How many ER visits?" when you mean patients |
| "Patients **currently** diagnosed with hypertension" | "Hypertension patients" (current or ever?) |
| "Average **most recent** BMI" | "Average BMI" (every reading, or each patient's latest?) |
| Name a time period: "in 2023", "since 2020" | Leaving it open, which means all time |
| One question at a time | "Count diabetics and their costs and their meds" |

Built-in definitions: **age** is computed as of 2025-01-01. **Active/current** means the
condition or medication has no stop date. **Diabetic** means type 2 diabetes
(prediabetes is not included). **Readmission** means an inpatient stay starting within
30 days of a previous one. The full list is in `config/data_dictionary.yaml`.

## What it can't do

* Anything outside the tables listed in the data dictionary, such as claims line items,
  notes or imaging.
* Real patients. The data is synthetic, so don't draw conclusions about real
  populations from it.
* Change data. It only reads.

## When something's wrong

Run `nlqa review corrected <id> --sql "..." --note "..."` if you know the fix, or send the
question and the answer you expected to the project owner. Wrong answers become new
test questions, so the same mistake gets caught next time.
