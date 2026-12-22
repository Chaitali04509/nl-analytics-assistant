import pytest

from nlqa.guard import UnsafeSQLError, check_sql

TABLES = {"PATIENTS", "ENCOUNTERS", "CONDITIONS"}


def test_simple_select_gets_row_cap():
    r = check_sql("SELECT GENDER, COUNT(*) FROM PATIENTS GROUP BY GENDER", TABLES, max_rows=50)
    assert "LIMIT 50" in r.sql
    assert r.tables == ["PATIENTS"]


def test_existing_limit_kept():
    r = check_sql("SELECT ID FROM PATIENTS LIMIT 5", TABLES)
    assert "LIMIT 5" in r.sql and "LIMIT 1000" not in r.sql


def test_cte_names_are_not_tables():
    sql = "WITH d AS (SELECT PATIENT FROM CONDITIONS) SELECT COUNT(*) FROM d"
    assert check_sql(sql, TABLES).tables == ["CONDITIONS"]


@pytest.mark.parametrize("sql", [
    "DELETE FROM PATIENTS",
    "DROP TABLE PATIENTS",
    "UPDATE PATIENTS SET GENDER = 'M'",
    "INSERT INTO PATIENTS SELECT * FROM PATIENTS",
    "SELECT 1; DROP TABLE PATIENTS",
    "CREATE TABLE X AS SELECT * FROM PATIENTS",
])
def test_rejects_writes_and_multiple_statements(sql):
    with pytest.raises(UnsafeSQLError):
        check_sql(sql, TABLES)


def test_rejects_unknown_table():
    with pytest.raises(UnsafeSQLError, match="unknown table"):
        check_sql("SELECT * FROM INFORMATION_SCHEMA.TABLES", TABLES)


def test_select_star_on_patients_warns():
    r = check_sql("SELECT * FROM PATIENTS", TABLES)
    assert any("PATIENTS" in w for w in r.warnings)
