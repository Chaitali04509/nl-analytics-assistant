"""Load a Synthea CSV export into DuckDB (local) or Snowflake.

Generate data with Synthea (https://github.com/synthetichealth/synthea):
    ./run_synthea -p 1000 --exporter.csv.export true Massachusetts
then:
    python scripts/load_synthea.py duckdb    --csv-dir ~/synthea/output/csv
    python scripts/load_synthea.py snowflake --csv-dir ~/synthea/output/csv   # needs SNOWFLAKE_* env vars
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from nlqa.config import get_settings  # noqa: E402

TABLES = ["patients", "encounters", "conditions", "medications", "observations",
          "procedures", "immunizations", "providers", "organizations"]


def load_duckdb(csv_dir: Path, out: Path) -> None:
    import duckdb

    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(out))
    con.execute("SET TimeZone = 'UTC'")  # Synthea timestamps are UTC ('...Z')
    for t in TABLES:
        f = csv_dir / f"{t}.csv"
        if not f.exists():
            print(f"skip {t}: {f} not found")
            continue
        con.execute(f"CREATE OR REPLACE TABLE {t.upper()} AS SELECT * FROM read_csv_auto(?, header=true)", [str(f)])
        # codes are identifiers, not numbers: keep them text, as the dictionary says
        cols = {r[0] for r in con.execute(f"DESCRIBE {t.upper()}").fetchall()}
        for c in ("CODE", "REASONCODE"):
            if c in cols:
                con.execute(f"ALTER TABLE {t.upper()} ALTER {c} TYPE VARCHAR")
        print(f"{t.upper():15s} {con.execute(f'SELECT COUNT(*) FROM {t.upper()}').fetchone()[0]:>10,}")
    con.close()


def load_snowflake(csv_dir: Path) -> None:
    import snowflake.connector

    con = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"], user=os.environ["SNOWFLAKE_USER"],
        password=os.environ["SNOWFLAKE_PASSWORD"], role=os.getenv("SNOWFLAKE_LOADER_ROLE", "SYSADMIN"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE", "NLQA_WH"),
        database=os.getenv("SNOWFLAKE_DATABASE", "SYNTHEA"), schema=os.getenv("SNOWFLAKE_SCHEMA", "RAW"),
    )
    cur = con.cursor()
    cur.execute("""CREATE FILE FORMAT IF NOT EXISTS SYNTHEA_CSV TYPE = CSV PARSE_HEADER = TRUE
                   FIELD_OPTIONALLY_ENCLOSED_BY = '"' EMPTY_FIELD_AS_NULL = TRUE""")
    cur.execute("CREATE STAGE IF NOT EXISTS SYNTHEA_STAGE FILE_FORMAT = SYNTHEA_CSV")
    for t in TABLES:
        f = csv_dir / f"{t}.csv"
        if not f.exists():
            print(f"skip {t}")
            continue
        cur.execute(f"PUT 'file://{f.resolve()}' @SYNTHEA_STAGE AUTO_COMPRESS=TRUE OVERWRITE=TRUE")
        loc = f"@SYNTHEA_STAGE/{t}.csv.gz"
        cur.execute(f"""CREATE OR REPLACE TABLE {t.upper()} USING TEMPLATE (
            SELECT ARRAY_AGG(OBJECT_CONSTRUCT(*)) WITHIN GROUP (ORDER BY ORDER_ID)
            FROM TABLE(INFER_SCHEMA(LOCATION => '{loc}', FILE_FORMAT => 'SYNTHEA_CSV')))""")
        cur.execute(f"""COPY INTO {t.upper()} FROM {loc} FILE_FORMAT = (FORMAT_NAME = 'SYNTHEA_CSV')
                        MATCH_BY_COLUMN_NAME = CASE_INSENSITIVE""")
        print(f"{t.upper():15s} {cur.execute(f'SELECT COUNT(*) FROM {t.upper()}').fetchone()[0]:>10,}")
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("target", choices=["duckdb", "snowflake"])
    ap.add_argument("--csv-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=None, help="DuckDB file (default NLQA_DUCKDB_PATH)")
    a = ap.parse_args()
    if a.target == "duckdb":
        load_duckdb(a.csv_dir, a.out or get_settings().duckdb_path)
    else:
        load_snowflake(a.csv_dir)
