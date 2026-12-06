import pytest

from ai.backend_io import clean_incident, evaluate_payload
from ai.basal import BasalOmni
from ai.pipeline import Pipeline
from ai.schemas import BasalInput

from .conftest import llm_json
from .test_backend_io import REPLY, _incident_with_chunks, backend_db  # noqa: F401


def basal_reply(event="medical", injured="1", hands="low"):
    """Odpowiedź w formacie basal/classify.py."""
    noul = lambda v, c: {"value": v, "confidence": c, "probabilities": {"true": c if v else 1 - c, "false": 1 - c if v else c}}
    return {"model": "basal-omni", "labels": {
        "event_type": {"value": event, "confidence": 0.93, "probabilities": {event: 0.93, "other": 0.07}},
        "life_danger": noul(True, 0.81),
        "critical_time": noul(True, 0.55),
        "injured_people": {"value": injured, "confidence": 0.7, "probabilities": {injured: 0.7}},
        "safe_for_volunteers": noul(False, 0.9),
        "hands_demand": {"value": hands, "confidence": 0.88, "probabilities": {"low": 0.88, "high": 0.12}},
    }}


def inp(text="Sąsiad leży na klatce. Ul. Długa 12."):
    return BasalInput(incident_id=1, seq=1, source="call", text=text, summary="", fields={})


def test_axes_and_values_pass_through_unchanged():
    from backend.app.repo import LABEL_AXES, LABEL_VALUES
    sent = []
    labels = BasalOmni(lambda t: sent.append(t) or basal_reply()).classify(inp())
    assert sent == ["Sąsiad leży na klatce. Ul. Długa 12."]           # do basala idzie clean_text
    assert list(labels) == ["event_type", "life_danger", "critical_time", "injured_people",
                            "safe_for_volunteers", "hands_demand"]
    assert labels["event_type"].value == "medical" and labels["event_type"].probabilities["medical"] == 0.93
    assert labels["hands_demand"].value == "low" and labels["hands_demand"].probabilities == {"low": 0.88, "high": 0.12}
    assert labels["life_danger"].value is True and labels["critical_time"].confidence == 0.55
    for axis, lab in labels.items():                                   # nazwy i wartości = słownik backendu
        assert axis in LABEL_AXES and lab.value in LABEL_VALUES[axis]


def test_unknown_axis_is_dropped_and_empty_text_skips_basal():
    calls = []
    labels = BasalOmni(lambda t: {"labels": {"severity": {"value": 3, "confidence": 0.5}}}).classify(inp())
    assert labels == {}
    assert BasalOmni(lambda t: calls.append(t)).classify(inp("  ")) == {} and calls == []


def test_victims_mismatch_is_flagged_not_changed(make_cleaner):
    cleaner, _ = make_cleaner([REPLY])  # cleaner: victims "1"
    r = Pipeline(cleaner=cleaner, classifier=BasalOmni(lambda t: basal_reply(injured="2-5"))).on_transcript(
        1, "halo sąsiad leży długa dwanaście")
    assert r.fields.victims.value == "1" and r.labels["injured_people"].value == "2-5"
    assert "victims_basal_mismatch" in r.flags


def test_basal_server_down_keeps_pipeline_running(make_cleaner):
    def down(text):
        raise ValueError("basal-omni unavailable: ConnectError")
    cleaner, _ = make_cleaner([REPLY])
    r = Pipeline(cleaner=cleaner, classifier=BasalOmni(down)).on_transcript(1, "halo sąsiad leży długa dwanaście")
    assert r.labels == {} and "basal_error" in r.flags and r.fields.address.value == "Długa 12"


def test_basal_labels_are_accepted_by_backend(backend_db, make_cleaner):  # noqa: F811
    from backend.app import repo
    incident_id = _incident_with_chunks(["sąsiad leży na klatce długa dwanaście"])
    cleaner, _ = make_cleaner([REPLY])
    pipe = Pipeline(cleaner=cleaner, classifier=BasalOmni(lambda t: basal_reply(event="accident")))
    repo.evaluate_incident(incident_id, **evaluate_payload(clean_incident(incident_id, pipe)))
    inc = repo.get_incident(incident_id)
    assert inc["fields"]["kind"]["value"] == "accident"
    assert inc["labels"]["critical_time"]["review"] is True            # 0.55 < próg 0.6 backendu
    assert inc["labels"]["hands_demand"]["value"] == "low"
