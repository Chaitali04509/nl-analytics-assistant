"""Build a small, deterministic, Synthea-shaped DuckDB database.

Used by the test suite (to check every reference query runs) and for offline demos
when the full Synthea export is not loaded. Column names and code systems match the
Synthea CSV export; the values are generated here and are NOT clinically realistic.

    python scripts/make_fixture.py [--out data/fixture.duckdb] [--patients 300]
"""

from __future__ import annotations

import argparse
import random
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb

CITIES = [
    ("Boston", "Suffolk County"), ("Cambridge", "Middlesex County"), ("Worcester", "Worcester County"),
    ("Springfield", "Hampden County"), ("Lowell", "Middlesex County"), ("Quincy", "Norfolk County"),
    ("Salem", "Essex County"), ("Brockton", "Plymouth County"),
]
SPECIALITIES = ["GENERAL PRACTICE"] * 6 + ["CARDIOLOGY", "ENDOCRINOLOGY", "PEDIATRICS", "EMERGENCY MEDICINE"]
ENC_CLASSES = [("wellness", 0.30), ("ambulatory", 0.32), ("outpatient", 0.15),
               ("emergency", 0.10), ("urgentcare", 0.07), ("inpatient", 0.06)]
ENC_CODES = {
    "wellness": ("410620009", "Well child visit (procedure)", "162673000", "General examination of patient (procedure)"),
    "ambulatory": ("185345009", "Encounter for symptom (procedure)"),
    "outpatient": ("185349003", "Encounter for check up (procedure)"),
    "emergency": ("50849002", "Emergency room admission (procedure)"),
    "urgentcare": ("702927004", "Urgent care clinic (environment)"),
    "inpatient": ("32485007", "Hospital admission (procedure)"),
}
CHRONIC = [  # code, description, probability, min_age
    ("44054006", "Diabetes mellitus type 2 (disorder)", 0.12, 30),
    ("714628002", "Prediabetes (finding)", 0.18, 25),
    ("59621000", "Essential hypertension (disorder)", 0.25, 30),
    ("162864005", "Body mass index 30+ - obesity (finding)", 0.18, 18),
    ("233678006", "Childhood asthma (disorder)", 0.10, 0),
    ("40055000", "Chronic sinusitis (disorder)", 0.06, 18),
]
ACUTE = [
    ("195662009", "Acute viral pharyngitis (disorder)"),
    ("444814009", "Viral sinusitis (disorder)"),
    ("10509002", "Acute bronchitis (disorder)"),
]
MEDS = {
    "44054006": ("860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", 3.5),
    "59621000": ("314076", "lisinopril 10 MG Oral Tablet", 2.1),
    "233678006": ("895994", "120 ACTUAT Fluticasone propionate 0.044 MG/ACTUAT Metered Dose Inhaler", 45.0),
    "acute": ("308182", "Amoxicillin 250 MG Oral Capsule", 6.4),
}
PROCEDURES = [
    ("430193006", "Medication reconciliation (procedure)", 420.0),
    ("171207006", "Depression screening (procedure)", 430.0),
    ("710824005", "Assessment of health and social care needs (procedure)", 430.0),
    ("399208008", "Plain chest X-ray (procedure)", 600.0),
]
VACCINES = [("140", "Influenza  seasonal  injectable  preservative free", 140.52),
            ("208", "SARS-COV-2 (COVID-19) vaccine  mRNA  spike protein  LNP  preservative free  30 mcg/0.3mL dose", 136.0),
            ("113", "Td (adult) preservative free", 136.0)]

START, END = datetime(2015, 1, 1), datetime(2024, 12, 31)
SNAPSHOT = date(2025, 1, 1)


def uid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128)))


def rand_dt(rng: random.Random, lo: datetime, hi: datetime) -> datetime:
    return lo + timedelta(seconds=rng.randint(0, int((hi - lo).total_seconds())))


def build(out: Path, n_patients: int = 300, seed: int = 7) -> Path:
    rng = random.Random(seed)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    orgs = []
    for i in range(8):
        city, _ = CITIES[i % len(CITIES)]
        orgs.append((uid(rng), f"{city} {'Hospital' if i < 4 else 'Health Center'}", city, "Massachusetts", 0.0, 0))
    providers = []
    for i in range(25):
        providers.append((uid(rng), rng.choice(orgs)[0], f"Dr. Provider{i:02d}", rng.choice("MF"),
                          SPECIALITIES[i % len(SPECIALITIES)], "Massachusetts"))
    gp = [p for p in providers if p[4] in ("GENERAL PRACTICE", "PEDIATRICS")]
    er = [p for p in providers if p[4] == "EMERGENCY MEDICINE"]

    patients, encounters, conditions, meds, obs, procs, imms = [], [], [], [], [], [], []
    for _ in range(n_patients):
        pid = uid(rng)
        birth = date(1935, 1, 1) + timedelta(days=rng.randint(0, (date(2022, 12, 31) - date(1935, 1, 1)).days))
        age_now = (SNAPSHOT - birth).days / 365.25
        death = None
        if age_now > 60 and rng.random() < 0.15:
            death = (datetime(2016, 1, 1) + timedelta(days=rng.randint(0, 3200))).date()
        city, county = rng.choice(CITIES)
        gender = rng.choice("MF")
        race = rng.choices(["white", "black", "asian", "hispanic_other", "native"], [0.68, 0.12, 0.10, 0.08, 0.02])[0]
        race = "other" if race == "hispanic_other" else race
        ethnicity = "hispanic" if rng.random() < 0.12 else "nonhispanic"
        marital = None if age_now < 18 else rng.choice("MSDW" if age_now > 65 else "MSSD")
        income = rng.randint(15000, 180000)
        patients.append([pid, birth, death, f"First{len(patients):03d}", f"Last{len(patients):03d}", marital,
                         race, ethnicity, gender, city, "Massachusetts", county, f"0{rng.randint(1000, 2799)}",
                         0.0, 0.0, income])

        last_day = datetime.combine(death, datetime.min.time()) if death else END
        first_day = max(START, datetime.combine(birth, datetime.min.time()))
        if last_day <= first_day:
            continue
        n_enc = rng.randint(3, 20)
        pat_encs = []
        for _ in range(n_enc):
            cls = rng.choices([c for c, _ in ENC_CLASSES], [w for _, w in ENC_CLASSES])[0]
            st = rand_dt(rng, first_day, last_day)
            dur = timedelta(days=rng.randint(1, 10), hours=rng.randint(0, 12)) if cls == "inpatient" \
                else timedelta(minutes=rng.choice([15, 30, 45, 60, 120]))
            prov = rng.choice(er if cls in ("emergency", "urgentcare") else gp)
            codes = ENC_CODES[cls]
            code, desc = (codes[0], codes[1]) if (cls != "wellness" or age_now - (END - st).days / 365.25 < 18) else (codes[2], codes[3])
            base = {"inpatient": 4000, "emergency": 1200, "urgentcare": 300}.get(cls, 130)
            total = round(base * rng.uniform(0.8, 2.5), 2)
            covered = round(total * rng.uniform(0.0, 0.95), 2)
            eid = uid(rng)
            pat_encs.append((eid, st, st + dur, cls))
            encounters.append([eid, st, st + dur, pid, prov[1], prov[0], cls, code, desc, base, total, covered, None, None])
        pat_encs.sort(key=lambda e: e[1])

        # chronic conditions, diagnosed at a random encounter
        chronic_codes: set[str] = set()
        for code, desc, p, min_age in CHRONIC:
            if age_now >= min_age and rng.random() < p:
                if code == "233678006" and age_now > 25:
                    continue
                e = rng.choice(pat_encs)
                stop = None
                if code in ("714628002", "233678006") and rng.random() < 0.3:
                    stop = (e[1] + timedelta(days=rng.randint(200, 1500))).date()
                conditions.append([e[1].date(), stop, pid, e[0], code, desc])
                chronic_codes.add(code)
                if code in MEDS and rng.random() < 0.75:
                    rx, rdesc, cost = MEDS[code]
                    disp = rng.randint(6, 60)
                    mstop = None if rng.random() < 0.7 else e[1] + timedelta(days=disp * 30)
                    meds.append([e[1], mstop, pid, e[0], rx, rdesc, cost, disp, round(cost * disp, 2), code, desc])
        # social / administrative entries, as in real Synthea exports
        if age_now >= 18:
            e = rng.choice(pat_encs)
            conditions.append([e[1].date(), None, pid, e[0], "314529007", "Medication review due (situation)"])
        # acute conditions on ambulatory / urgent care visits
        for e in pat_encs:
            if e[3] in ("ambulatory", "urgentcare", "emergency") and rng.random() < 0.5:
                code, desc = rng.choice(ACUTE)
                conditions.append([e[1].date(), (e[1] + timedelta(days=rng.randint(7, 21))).date(), pid, e[0], code, desc])
                if rng.random() < 0.4:
                    rx, rdesc, cost = MEDS["acute"]
                    meds.append([e[1], e[1] + timedelta(days=10), pid, e[0], rx, rdesc, cost, 1, cost, code, desc])

        is_diabetic = "44054006" in chronic_codes
        obese = "162864005" in chronic_codes
        hyper = "59621000" in chronic_codes
        for e in pat_encs:
            if e[3] == "wellness":
                h = rng.uniform(150, 190) if age_now > 18 else rng.uniform(80, 160)
                bmi = rng.uniform(30, 40) if obese else rng.uniform(18, 29.5)
                w = bmi * (h / 100) ** 2
                sbp = rng.randint(130, 165) if hyper else rng.randint(100, 129)
                dbp = rng.randint(80, 100) if hyper else rng.randint(60, 84)
                for code, desc, val, unit in [
                    ("8302-2", "Body Height", round(h, 1), "cm"), ("29463-7", "Body Weight", round(w, 1), "kg"),
                    ("39156-5", "Body mass index (BMI) [Ratio]", round(bmi, 1), "kg/m2"),
                    ("8480-6", "Systolic Blood Pressure", sbp, "mm[Hg]"), ("8462-4", "Diastolic Blood Pressure", dbp, "mm[Hg]"),
                ]:
                    obs.append([e[1], pid, e[0], "vital-signs", code, desc, str(val), unit, "numeric"])
                if is_diabetic:
                    obs.append([e[1], pid, e[0], "laboratory", "4548-4",
                                "Hemoglobin A1c/Hemoglobin.total in Blood", str(round(rng.uniform(6.2, 9.8), 1)), "%", "numeric"])
                if rng.random() < 0.6:
                    v = VACCINES[0]
                    imms.append([e[1], pid, e[0], v[0], v[1], v[2]])
                if e[1].year >= 2021 and rng.random() < 0.4:
                    v = VACCINES[1]
                    imms.append([e[1], pid, e[0], v[0], v[1], v[2]])
                if age_now > 18 and rng.random() < 0.1:
                    v = VACCINES[2]
                    imms.append([e[1], pid, e[0], v[0], v[1], v[2]])
            if rng.random() < 0.35:
                code, desc, cost = rng.choice(PROCEDURES)
                procs.append([e[1], e[1] + timedelta(minutes=15), pid, e[0], code, desc, cost, None, None])

    # roll costs up to patients / organizations like Synthea does
    pat_idx = {p[0]: p for p in patients}
    org_idx = {o[0]: list(o) for o in orgs}
    for e in encounters:
        pat_idx[e[3]][13] = round(pat_idx[e[3]][13] + (e[10] - e[11]), 2)
        pat_idx[e[3]][14] = round(pat_idx[e[3]][14] + e[11], 2)
        org_idx[e[4]][4] = round(org_idx[e[4]][4] + e[10], 2)
        org_idx[e[4]][5] += 1

    con = duckdb.connect(str(out))
    ddl = {
        "PATIENTS": "ID VARCHAR, BIRTHDATE DATE, DEATHDATE DATE, FIRST VARCHAR, LAST VARCHAR, MARITAL VARCHAR, RACE VARCHAR, ETHNICITY VARCHAR, GENDER VARCHAR, CITY VARCHAR, STATE VARCHAR, COUNTY VARCHAR, ZIP VARCHAR, HEALTHCARE_EXPENSES DOUBLE, HEALTHCARE_COVERAGE DOUBLE, INCOME BIGINT",
        "ENCOUNTERS": "ID VARCHAR, START TIMESTAMP, STOP TIMESTAMP, PATIENT VARCHAR, ORGANIZATION VARCHAR, PROVIDER VARCHAR, ENCOUNTERCLASS VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR, BASE_ENCOUNTER_COST DOUBLE, TOTAL_CLAIM_COST DOUBLE, PAYER_COVERAGE DOUBLE, REASONCODE VARCHAR, REASONDESCRIPTION VARCHAR",
        "CONDITIONS": "START DATE, STOP DATE, PATIENT VARCHAR, ENCOUNTER VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR",
        "MEDICATIONS": "START TIMESTAMP, STOP TIMESTAMP, PATIENT VARCHAR, ENCOUNTER VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR, BASE_COST DOUBLE, DISPENSES INTEGER, TOTALCOST DOUBLE, REASONCODE VARCHAR, REASONDESCRIPTION VARCHAR",
        "OBSERVATIONS": "DATE TIMESTAMP, PATIENT VARCHAR, ENCOUNTER VARCHAR, CATEGORY VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR, VALUE VARCHAR, UNITS VARCHAR, TYPE VARCHAR",
        "PROCEDURES": "START TIMESTAMP, STOP TIMESTAMP, PATIENT VARCHAR, ENCOUNTER VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR, BASE_COST DOUBLE, REASONCODE VARCHAR, REASONDESCRIPTION VARCHAR",
        "IMMUNIZATIONS": "DATE TIMESTAMP, PATIENT VARCHAR, ENCOUNTER VARCHAR, CODE VARCHAR, DESCRIPTION VARCHAR, BASE_COST DOUBLE",
        "PROVIDERS": "ID VARCHAR, ORGANIZATION VARCHAR, NAME VARCHAR, GENDER VARCHAR, SPECIALITY VARCHAR, STATE VARCHAR",
        "ORGANIZATIONS": "ID VARCHAR, NAME VARCHAR, CITY VARCHAR, STATE VARCHAR, REVENUE DOUBLE, UTILIZATION INTEGER",
    }
    data = {
        "PATIENTS": patients, "ENCOUNTERS": encounters, "CONDITIONS": conditions, "MEDICATIONS": meds,
        "OBSERVATIONS": obs, "PROCEDURES": procs, "IMMUNIZATIONS": imms, "PROVIDERS": providers,
        "ORGANIZATIONS": list(org_idx.values()),
    }
    for table, cols in ddl.items():
        con.execute(f"CREATE TABLE {table} ({cols})")
        rows = data[table]
        if rows:
            ph = ",".join("?" * len(rows[0]))
            con.executemany(f"INSERT INTO {table} VALUES ({ph})", rows)
    con.close()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/fixture.duckdb")
    ap.add_argument("--patients", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    path = build(Path(a.out), a.patients, a.seed)
    con = duckdb.connect(str(path), read_only=True)
    for (t,) in con.execute("SELECT table_name FROM information_schema.tables ORDER BY 1").fetchall():
        print(f"{t:15s} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>7,}")
