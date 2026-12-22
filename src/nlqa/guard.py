"""Static checks on generated SQL before it touches the warehouse.

The Snowflake role is read-only as a first line of defence; this guard is the
second: exactly one SELECT statement, only known tables, a row cap.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

FORBIDDEN = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
    exp.Merge, exp.Command, exp.TruncateTable, exp.Grant,
)


class UnsafeSQLError(ValueError):
    pass


@dataclass
class GuardResult:
    sql: str                         # possibly rewritten (row cap added)
    tables: list[str]
    warnings: list[str] = field(default_factory=list)


def check_sql(sql: str, allowed_tables: set[str], max_rows: int = 1000) -> GuardResult:
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQLError("empty SQL")
    try:
        statements = sqlglot.parse(sql, read="snowflake")
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQLError(f"could not parse SQL: {e}") from e
    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        raise UnsafeSQLError(f"expected exactly one statement, got {len(statements)}")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)) and not (
        isinstance(tree, exp.Query)
    ):
        raise UnsafeSQLError(f"only SELECT queries are allowed (got {tree.key})")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQLError(f"forbidden operation: {node.key}")

    cte_names = {c.alias_or_name.upper() for c in tree.find_all(exp.CTE)}
    tables = sorted({t.name.upper() for t in tree.find_all(exp.Table)} - cte_names)
    unknown = [t for t in tables if t not in allowed_tables]
    if unknown:
        raise UnsafeSQLError(f"unknown table(s): {', '.join(unknown)}")

    warnings: list[str] = []
    if any(isinstance(s, exp.Star) for s in tree.find_all(exp.Star)) and "PATIENTS" in tables:
        warnings.append("SELECT * on PATIENTS returns name/address columns; select only what is needed")
    if tree.args.get("limit") is None and isinstance(tree, exp.Select):
        tree = tree.limit(max_rows)
        warnings.append(f"row cap LIMIT {max_rows} added")
    return GuardResult(sql=tree.sql(dialect="snowflake"), tables=tables, warnings=warnings)
