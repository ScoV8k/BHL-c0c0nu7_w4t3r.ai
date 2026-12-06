import pytest

from ai.backend_io import clean_incident, evaluate_payload, load_llm_input
from ai.pipeline import Pipeline
from ai.schemas import Label

from .conftest import llm_json

REPLY = llm_json(address="Długa 12", quote="długa 12", victims="1", vquote="sąsiad leży",
                 clean_text="Sąsiad leży na klatce. Ul. Długa 12.", summary="Mężczyzna leży na klatce, Długa 12.")


@pytest.fixture
def backend_db(tmp_path, monkeypatch):
    from backend.app import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init()
    return db


def _incident_with_chunks(chunks):
    from backend.app import repo
    incident_id = None
    for text in chunks:
        incident_id = repo.ingest_transcript(text, incident_id, source="call", actor="whisper")["incident_id"]
    return incident_id


def test_on_transcript_single_pass(make_cleaner):
    cleaner, client = make_cleaner([REPLY])
    r = Pipeline(cleaner=cleaner).on_transcript(14, "halo halo sąsiad leży długa dwanaście", seq=3)
    assert r.incident_id == 14 and r.seq == 3 and r.revision == 1 and len(client.calls) == 1
    assert r.transcript.raw == "halo sąsiad leży długa 12"
    assert r.fields.address.status == "ok"


def test_clean_incident_reads_backend(backend_db, make_cleaner):
    incident_id = _incident_with_chunks(["halo sąsiad leży na klatce", "długa dwanaście drugie piętro"])
    assert load_llm_input(incident_id)["chunks"] == 2
    cleaner, client = make_cleaner([REPLY])
    r = clean_incident(incident_id, Pipeline(cleaner=cleaner))
    assert r.incident_id == incident_id and r.seq == 2 and r.source == "call"
    assert "długa 12 drugie piętro" in client.calls[0]["messages"][1]["content"]


def test_evaluate_payload_is_accepted_by_backend(backend_db, make_cleaner):
    from backend.app import repo
    incident_id = _incident_with_chunks(["sąsiad leży na klatce długa dwanaście"])

    class Basal:
        def classify(self, inp):
            return {"zagrozenie_zycia": Label(value=True, confidence=0.87)}

    cleaner, _ = make_cleaner([REPLY])
    payload = evaluate_payload(clean_incident(incident_id, Pipeline(cleaner=cleaner, classifier=Basal())))
    assert payload == {"summary": "Mężczyzna leży na klatce, Długa 12.",
                       "fields": {"address": "Długa 12", "victims": "1"},
                       "labels": {"zagrozenie_zycia": {"value": True, "confidence": 0.87, "probabilities": {}}}}
    repo.evaluate_incident(incident_id, **payload)       # walidacja backendu (victims 0|1|2-5|6+) przechodzi
    inc = repo.get_incident(incident_id)
    assert inc["address"] == "Długa 12" and inc["victims"] == "1"


def test_evaluate_payload_unknown_victims_is_null(make_cleaner):
    cleaner, _ = make_cleaner([llm_json(summary="Coś się stało.")])
    payload = evaluate_payload(Pipeline(cleaner=cleaner).on_transcript(1, "coś się stało"))
    assert payload["fields"] == {"address": None, "victims": None}
