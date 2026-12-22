"""Every reference query must pass the guard, transpile to DuckDB and return rows."""
import pytest

from nlqa.db import DuckDBBackend
from nlqa.dictionary import load_dictionary, table_names
from nlqa.config import get_settings
from nlqa.evaluation.runner import load_questions
from nlqa.guard import check_sql

QUESTIONS = load_questions()
TABLES = set(table_names(load_dictionary(get_settings().dictionary_path)))


def test_question_set_shape():
    assert len(QUESTIONS) == 45
    assert len({q["id"] for q in QUESTIONS}) == 45
    for q in QUESTIONS:
        assert q["match"] in {"scalar", "unordered", "ordered"}
        assert q["question"].strip() and q["reference_sql"].strip()


@pytest.mark.parametrize("q", QUESTIONS, ids=[q["id"] for q in QUESTIONS])
def test_reference_sql_runs(q, fixture_db):
    check_sql(q["reference_sql"], TABLES)
    result = DuckDBBackend(fixture_db).run(q["reference_sql"])
    assert result.rows, f"{q['id']} returned no rows on the fixture"
