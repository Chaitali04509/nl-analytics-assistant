"""Result-set comparison: does the generated query return the same answer as the
reference query? Column names and order are ignored; values are compared with a
relative tolerance for numbers and case-insensitively for text."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from itertools import permutations

from nlqa.db import QueryResult


def normalize(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.isoformat(sep=" ")
    if isinstance(v, date):
        return v.isoformat()
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        return s.lower()


def values_equal(a, b, tol: float) -> bool:
    a, b = normalize(a), normalize(b)
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and isinstance(b, float):
        if a.is_integer() and b.is_integer():  # counts must match exactly
            return a == b
        diff = abs(a - b)
        return diff <= 0.005 or diff <= tol * max(abs(a), abs(b))
    return a == b


def _sort_key(v):
    v = normalize(v)
    if v is None:
        return (0, 0.0, "")
    if isinstance(v, float):
        return (1, round(v, 2), "")
    return (2, 0.0, v)


def _columns_match(ref_col: list, gen_col: list, tol: float) -> bool:
    if len(ref_col) != len(gen_col):
        return False
    return all(values_equal(a, b, tol) for a, b in zip(sorted(ref_col, key=_sort_key), sorted(gen_col, key=_sort_key)))


def _rows_match(ref_rows: list[tuple], gen_rows: list[tuple], tol: float, ordered: bool) -> bool:
    if len(ref_rows) != len(gen_rows):
        return False
    if not ordered:
        ref_rows = sorted(ref_rows, key=lambda r: tuple(map(_sort_key, r)))
        gen_rows = sorted(gen_rows, key=lambda r: tuple(map(_sort_key, r)))
    return all(
        all(values_equal(a, b, tol) for a, b in zip(r, g)) for r, g in zip(ref_rows, gen_rows)
    )


def compare(ref: QueryResult, gen: QueryResult, match: str = "unordered", tol: float = 0.01) -> tuple[bool, str]:
    if match == "scalar":
        if not ref.rows:
            return (not gen.rows, "reference returned no rows")
        if not gen.rows:
            return False, "generated query returned no rows"
        target = ref.rows[0][0]
        # accept the answer in any column of the first row: "which city has the most
        # patients" answered with (city, count) is still correct
        if any(values_equal(target, v, tol) for v in gen.rows[0]):
            if len(gen.rows) > 1 and len(ref.rows) == 1:
                return True, f"ok (generated returned {len(gen.rows)} rows; first row matches)"
            return True, "ok"
        return False, f"expected {normalize(target)!r}, got {[normalize(v) for v in gen.rows[0]]!r}"

    ordered = match == "ordered"
    n_ref = len(ref.columns)
    if len(gen.columns) < n_ref:
        return False, f"generated has {len(gen.columns)} columns, reference has {n_ref}"
    if len(gen.rows) != len(ref.rows):
        return False, f"row count {len(gen.rows)} != reference {len(ref.rows)}"

    # map each reference column to a generated column with the same multiset of values
    ref_cols = [[r[j] for r in ref.rows] for j in range(n_ref)]
    gen_cols = [[r[i] for r in gen.rows] for i in range(len(gen.columns))]
    candidates = [[i for i, gc in enumerate(gen_cols) if _columns_match(rc, gc, tol)] for rc in ref_cols]
    if any(not c for c in candidates):
        missing = [ref.columns[j] for j, c in enumerate(candidates) if not c]
        return False, f"no generated column matches reference column(s) {missing}"
    if len(gen.columns) <= 6:
        options = (p for p in permutations(range(len(gen.columns)), n_ref) if all(p[j] in candidates[j] for j in range(n_ref)))
    else:
        options = iter([tuple(c[0] for c in candidates)])
    for proj in options:
        projected = [tuple(r[i] for i in proj) for r in gen.rows]
        if _rows_match(ref.rows, projected, tol, ordered):
            return True, "ok"
    return False, "columns match individually but rows do not line up" + (" (or order differs)" if ordered else "")
