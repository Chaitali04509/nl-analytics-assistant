"""End-to-end pipeline with a stub generator (no API call)."""
from dataclasses import replace

from nlqa.assistant import Assistant
from nlqa.config import get_settings
from nlqa.db import DuckDBBackend
from nlqa.generator import Generation


class StubGenerator:
    def __init__(self, sql, confidence=0.9, ambiguities=()):
        self.sql, self.confidence, self.ambiguities = sql, confidence, list(ambiguities)
        self.last_context = None

    def generate(self, question, context):
        self.last_context = context
        return Generation(sql=self.sql, explanation="stub", tables_used=["PATIENTS"],
                          ambiguities=self.ambiguities, model_confidence=self.confidence, model="stub")


def make(tmp_path, fixture_db, gen):
    settings = replace(get_settings(), log_dir=tmp_path, duckdb_path=fixture_db)
    return Assistant(settings, DuckDBBackend(fixture_db), generator=gen)


def test_confident_answer(tmp_path, fixture_db):
    gen = StubGenerator("SELECT COUNT(*) FROM PATIENTS WHERE DEATHDATE IS NULL")
    a = make(tmp_path, fixture_db, gen).ask("How many living patients?")
    assert a.error is None and a.result.rows[0][0] > 0
    assert not a.confidence.needs_review and a.review_id is None
    assert "DEATHDATE" in gen.last_context
    assert (tmp_path / "usage.csv").read_text().count("\n") == 2


def test_low_confidence_goes_to_review_queue(tmp_path, fixture_db):
    gen = StubGenerator("SELECT COUNT(*) FROM PATIENTS", confidence=0.5, ambiguities=["alive or all?"])
    asst = make(tmp_path, fixture_db, gen)
    a = asst.ask("How many patients are there?")
    assert a.confidence.needs_review and a.review_id
    assert [i.id for i in asst.review_queue.pending()] == [a.review_id]


def test_unsafe_sql_blocked(tmp_path, fixture_db):
    a = make(tmp_path, fixture_db, StubGenerator("DELETE FROM PATIENTS")).ask("delete everyone")
    assert a.error.startswith("guard") and a.confidence.score == 0
    assert DuckDBBackend(fixture_db).run("SELECT COUNT(*) FROM PATIENTS").rows[0][0] == 300


def test_bad_column_is_execution_error(tmp_path, fixture_db):
    a = make(tmp_path, fixture_db, StubGenerator("SELECT AGE FROM PATIENTS")).ask("ages")
    assert a.error.startswith("execution") and a.confidence.needs_review
