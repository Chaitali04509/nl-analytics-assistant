from nlqa.config import get_settings
from nlqa.dictionary import build_chunks, load_dictionary
from nlqa.retriever import BM25Retriever


def retriever():
    return BM25Retriever(build_chunks(load_dictionary(get_settings().dictionary_path)))


def ids(question, k=8):
    return [h.chunk.id for h in retriever().search(question, k)]


def test_diabetes_question_finds_definition_and_conditions():
    found = ids("How many diabetic patients are there?")
    assert "definition:diabetic patient" in found
    assert any(i.startswith("column:CONDITIONS") for i in found)


def test_er_maps_to_encounterclass():
    assert "column:ENCOUNTERS.ENCOUNTERCLASS" in ids("How many ER visits in 2022?")


def test_flu_shot_maps_to_immunizations():
    found = ids("How many patients got a flu shot?")
    assert "definition:flu shot" in found


def test_context_includes_table_summary_and_joins():
    context, _ = retriever().context_for("average BMI of obese patients")
    assert "Table OBSERVATIONS" in context
    assert "Join path" in context


def test_deterministic():
    assert ids("readmissions within 30 days") == ids("readmissions within 30 days")


def test_year_pulls_in_date_range_definition():
    assert "definition:visit / encounter in a period" in ids("How many ER visits were there in 2022?")
