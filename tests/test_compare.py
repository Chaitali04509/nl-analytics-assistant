from datetime import datetime

from nlqa.db import QueryResult
from nlqa.evaluation.compare import compare


def R(cols, rows):
    return QueryResult(cols, rows)


def test_scalar_matches_any_column_of_first_row():
    ok, _ = compare(R(["city"], [("Boston",)]), R(["CITY", "N"], [("boston", 46)]), "scalar")
    assert ok


def test_scalar_tolerance():
    assert compare(R(["x"], [(46.38,)]), R(["x"], [(46.3812,)]), "scalar")[0]
    assert not compare(R(["x"], [(46.38,)]), R(["x"], [(48.0,)]), "scalar")[0]


def test_unordered_ignores_column_order_names_and_extra_columns():
    ref = R(["gender", "n"], [("F", 149), ("M", 151)])
    gen = R(["N", "PCT", "SEX"], [(151, 50.3, "M"), (149, 49.7, "F")])
    assert compare(ref, gen, "unordered")[0]


def test_unordered_detects_wrong_values():
    ref = R(["g", "n"], [("F", 149), ("M", 151)])
    gen = R(["g", "n"], [("F", 150), ("M", 150)])
    assert not compare(ref, gen, "unordered")[0]


def test_row_count_mismatch():
    ok, detail = compare(R(["a"], [(1,), (2,)]), R(["a"], [(1,)]), "unordered")
    assert not ok and "row count" in detail


def test_ordered_and_date_normalization():
    ref = R(["m", "n"], [(datetime(2024, 1, 1), 3), (datetime(2024, 2, 1), 5)])
    gen = R(["m", "n"], [("2024-01-01", 3), ("2024-02-01", 5)])
    assert compare(ref, gen, "ordered")[0]
    assert not compare(ref, R(["m", "n"], list(reversed(gen.rows))), "ordered")[0]
