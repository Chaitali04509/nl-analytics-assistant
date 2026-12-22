from nlqa.review import ReviewQueue, score_confidence

BASE = dict(ambiguities=[], sql_tables=["PATIENTS"], retrieved_tables={"PATIENTS"}, row_count=3,
            execution_error=None, guard_warnings=["row cap LIMIT 1000 added"], served_by_fallback=False, threshold=0.7)


def test_confident_answer_not_flagged():
    r = score_confidence(model_confidence=0.92, **BASE)
    assert not r.needs_review and r.score == 0.92


def test_ambiguities_and_ungrounded_tables_lower_score():
    r = score_confidence(model_confidence=0.9, **{**BASE, "ambiguities": ["a", "b"], "sql_tables": ["PATIENTS", "ENCOUNTERS"]})
    assert r.needs_review
    assert any("not found by retrieval" in x for x in r.reasons)


def test_execution_error_forces_review():
    r = score_confidence(model_confidence=0.99, **{**BASE, "execution_error": "bad column"})
    assert r.score == 0 and r.needs_review


def test_empty_result_penalized():
    assert score_confidence(model_confidence=0.85, **{**BASE, "row_count": 0}).needs_review


def test_queue_roundtrip(tmp_path):
    q = ReviewQueue(tmp_path / "q.jsonl")
    report = score_confidence(model_confidence=0.4, **BASE)
    item = q.add("question?", "SELECT 1", "expl", report)
    assert [i.id for i in q.pending()] == [item.id]
    q.resolve(item.id, "corrected", note="use COUNT DISTINCT", corrected_sql="SELECT 2")
    assert q.pending() == []
    assert q.items()[item.id].corrected_sql == "SELECT 2"
