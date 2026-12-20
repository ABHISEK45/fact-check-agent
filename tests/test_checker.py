"""Gemini and Tavily are faked and the database is in-memory SQLite: no real API calls."""
import io

import pypdfium2
import pytest
from streamlit.testing.v1 import AppTest

import checker
import db

CLAIMS = [
    {"id": 1, "claim": "Water boils at 100 C at sea level", "search_query": "boiling point water"},
    {"id": 2, "claim": "The Eiffel Tower is 500 m tall", "search_query": "eiffel tower height"},
    {"id": 3, "claim": "Unfindable claim", "search_query": "nothing"},
]
EVIDENCE = {
    "boiling point water": [{"title": "t", "snippet": "s", "url": "https://a.example/water"}],
    "eiffel tower height": [{"title": "t", "snippet": "s", "url": "https://b.example/eiffel"}],
    "nothing": [],
}


@pytest.fixture
def fake_apis(monkeypatch):
    """Fake both Gemini calls and Tavily; record every Gemini prompt."""
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("TAVILY_API_KEY", "test")
    calls = []
    verdicts = [  # deliberately in reverse order, with one made-up source
        {"id": 2, "verdict": "False", "confidence": "High", "correct_fact": "It is about 330 m tall.",
         "explanation": "e2", "sources_used": ["https://b.example/eiffel", "https://never-searched.example"]},
        {"id": 1, "verdict": "Verified", "confidence": "Medium", "correct_fact": "",
         "explanation": "e1", "sources_used": ["https://a.example/water"]},
    ]

    def fake_ask(prompt, schema):
        calls.append(prompt)
        return (CLAIMS if schema is checker.ExtractedClaim else verdicts), 10

    monkeypatch.setattr(checker, "ask_gemini", fake_ask)
    monkeypatch.setattr(checker, "search_web", lambda q: EVIDENCE[q])
    return calls


def test_verdicts_are_matched_by_id_not_position(fake_apis):
    results = {r["id"]: r for r in checker.check_document("text")["results"]}
    assert results[1]["claim"] == CLAIMS[0]["claim"] and results[1]["verdict"] == "Verified"
    assert results[2]["claim"] == CLAIMS[1]["claim"] and results[2]["verdict"] == "False"


def test_only_sources_from_the_claims_evidence_are_kept(fake_apis):
    results = {r["id"]: r for r in checker.check_document("text")["results"]}
    assert results[2]["sources"] == ["https://b.example/eiffel"]


def test_claim_without_evidence_is_not_sent_to_gemini(fake_apis):
    results = {r["id"]: r for r in checker.check_document("text")["results"]}
    assert len(fake_apis) == 2  # one extract call, one verify call
    assert "Unfindable claim" not in fake_apis[1]
    assert results[3]["verdict"] == "Insufficient Evidence" and results[3]["sources"] == []


def test_empty_pdf_shows_error_and_makes_no_gemini_call(fake_apis, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    pdf = pypdfium2.PdfDocument.new()
    pdf.new_page(612, 792)  # a page with no text layer, like a scanned PDF
    buffer = io.BytesIO()
    pdf.save(buffer)

    app = AppTest.from_file("../app.py").run()
    app.file_uploader[0].set_value(("scan.pdf", buffer.getvalue(), "application/pdf")).run()
    assert "No text found" in app.error[0].value
    assert not app.button  # no "verify" button, so no way to reach Gemini
    assert fake_apis == []


def test_quota_error_gives_a_clear_message(monkeypatch):
    def quota_exceeded(*args, **kwargs):
        raise checker.errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(checker.genai.models.Models, "generate_content", quota_exceeded)
    with pytest.raises(checker.CheckError, match="Daily Gemini limit reached"):
        checker.extract_claims("text")


def test_report_is_saved_and_read_back(fake_apis):
    results = checker.check_document("text")["results"]
    engine = db.connect("sqlite://")
    report_id = db.save_report(engine, "doc.pdf", "test-model", results)

    [report] = db.list_reports(engine)
    assert (report["id"], report["filename"], report["model"]) == (report_id, "doc.pdf", "test-model")
    assert db.load_results(engine, report_id) == results
