"""Query backends. SQL is always written in Snowflake dialect.

* SnowflakeBackend runs it as-is through a read-only role.
* DuckDBBackend transpiles it with sqlglot and runs it against a local copy of the
  same Synthea CSVs, so the assistant and the eval suite run without a warehouse.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Protocol

import sqlglot

from nlqa.config import Settings


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[tuple]


class Backend(Protocol):
    name: str

    def run(self, sql: str) -> QueryResult: ...


class DuckDBBackend:
    name = "duckdb"

    def __init__(self, path: str, read_only: bool = True):
        import duckdb

        self.con = duckdb.connect(str(path), read_only=read_only)
        self.con.execute("SET TimeZone = 'UTC'")

    @staticmethod
    def to_duckdb(sql: str) -> str:
        return sqlglot.transpile(sql, read="snowflake", write="duckdb")[0]

    def run(self, sql: str) -> QueryResult:
        cur = self.con.execute(self.to_duckdb(sql))
        return QueryResult([d[0] for d in cur.description], cur.fetchall())


class SnowflakeBackend:
    name = "snowflake"

    def __init__(self):
        import snowflake.connector  # optional dependency: pip install '.[snowflake]'

        self.con = snowflake.connector.connect(
            account=os.environ["SNOWFLAKE_ACCOUNT"],
            user=os.environ["SNOWFLAKE_USER"],
            password=os.environ["SNOWFLAKE_PASSWORD"],
            role=os.getenv("SNOWFLAKE_ROLE", "NLQA_READONLY"),
            warehouse=os.getenv("SNOWFLAKE_WAREHOUSE"),
            database=os.getenv("SNOWFLAKE_DATABASE", "SYNTHEA"),
            schema=os.getenv("SNOWFLAKE_SCHEMA", "RAW"),
            session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 60, "QUERY_TAG": "nlqa"},
        )

    def run(self, sql: str) -> QueryResult:
        cur = self.con.cursor()
        try:
            cur.execute(sql)
            return QueryResult([d[0] for d in cur.description], cur.fetchall())
        finally:
            cur.close()


def get_backend(settings: Settings) -> Backend:
    if settings.backend == "snowflake":
        return SnowflakeBackend()
    if not settings.duckdb_path.exists():
        raise FileNotFoundError(
            f"{settings.duckdb_path} not found. Load Synthea CSVs with "
            "`python scripts/load_synthea.py duckdb --csv-dir <dir>` or build the test "
            "fixture with `python scripts/make_fixture.py`."
        )
    return DuckDBBackend(settings.duckdb_path)
