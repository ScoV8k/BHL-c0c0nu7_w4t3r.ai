"""Kontrakt A -> backend: słownictwo klasyfikatora (basal/classify.py) i backendu musi być identyczne,
inaczej /evaluate odrzuci wynik kodem 422 (znalezisko I1). Te testy padną, gdy ktoś zmieni nazwę po jednej stronie."""
import pytest
from basal import classify as bc
from backend.app import repo


def _answer(q, choice=None, value=True):
    if q["type"] == "noul":
        p = 0.9 if value else 0.1
        return {"type": "noul", "noul": p, "confidence": 0.9, "probabilities": {"true": p, "false": round(1 - p, 4)}}
    return {"type": "choice", "choice": choice, "confidence": 0.9, "probabilities": {choice: 0.9}}


def test_axes_and_values_are_identical():
    """Klasyfikator nadaje 6 osi; backend zna 14 (reszta to osie z labels.yaml, których nadawcą jest LLM/operator).
    Każda oś klasyfikatora musi istnieć w backendzie z IDENTYCZNYMI wartościami."""
    assert set(bc.QUESTIONS) <= set(repo.LABEL_AXES)
    assert list(bc.EVENT_TYPES) == repo.KINDS
    assert list(bc.VICTIMS) == list(repo.VICTIMS)
    assert list(bc.HANDS) == repo.LABEL_VALUES["hands_demand"]
    for axis, q in bc.QUESTIONS.items():
        expected = [True, False] if q["type"] == "noul" else list(q["criteria"])
        assert repo.LABEL_VALUES[axis] == expected, axis


def test_classifier_output_goes_straight_into_rules_engine():
    """Wynik klasyfikatora (wszystkie osie, wszystkie wartości) przechodzi przez silnik reguł bez mapowania nazw."""
    from backend.app import rules
    for kind in bc.EVENT_TYPES:
        labels = {axis: bc._label(_answer(q, choice=next(iter(q.get("criteria", {})), None))) for axis, q in bc.QUESTIONS.items()}
        labels["event_type"] = bc._label(_answer(bc.QUESTIONS["event_type"], choice=kind))
        r = rules.evaluate(labels, eta={"services_min": 20, "volunteer_min": 5})
        assert r["priority"] in rules.PRIORITIES and r["scenario"] in (1, 2, 3, 4)


def test_new_axes_are_validated_in_backend_too(client):
    iid = client.post("/ingest/transcript", json={"text": "Test."}).json()["incident_id"]
    ok = {"trapped": {"value": True, "confidence": 0.9}, "extra_hazard": {"value": "electricity", "confidence": 0.9}}
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": ok}).status_code == 200
    for bad in ({"extra_hazard": {"value": "prad", "confidence": 0.9}}, {"trapped": {"value": "tak", "confidence": 0.9}}):
        assert client.post(f"/incidents/{iid}/evaluate", json={"labels": bad}).status_code == 422


@pytest.mark.parametrize("kind", list(bc.EVENT_TYPES))
def test_every_event_type_is_accepted_and_sets_kind(client, kind):
    labels = {axis: bc._label(_answer(q, choice=next(iter(q.get("criteria", {})), None)))
              for axis, q in bc.QUESTIONS.items()}
    labels["event_type"] = bc._label(_answer(bc.QUESTIONS["event_type"], choice=kind))
    iid = client.post("/ingest/transcript", json={"text": "Test."}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/evaluate", json={"labels": labels})
    assert r.status_code == 200, r.text
    inc = client.get(f"/incidents/{iid}").json()
    assert inc["fields"]["kind"]["value"] == kind and set(inc["labels"]) == set(bc.QUESTIONS)


@pytest.mark.parametrize("axis", [a for a, q in bc.QUESTIONS.items() if q["type"] == "choice"])
def test_every_choice_value_is_accepted(client, axis):
    iid = client.post("/ingest/transcript", json={"text": "Test."}).json()["incident_id"]
    for option in bc.QUESTIONS[axis]["criteria"]:
        labels = {axis: bc._label(_answer(bc.QUESTIONS[axis], choice=option))}
        assert client.post(f"/incidents/{iid}/evaluate", json={"labels": labels}).status_code == 200, (axis, option)


@pytest.mark.parametrize("axis", [a for a, q in bc.QUESTIONS.items() if q["type"] == "noul"])
@pytest.mark.parametrize("value", [True, False])
def test_every_yes_no_value_is_accepted(client, axis, value):
    iid = client.post("/ingest/transcript", json={"text": "Test."}).json()["incident_id"]
    labels = {axis: bc._label(_answer(bc.QUESTIONS[axis], value=value))}
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": labels}).status_code == 200


def test_old_polish_vocabulary_is_rejected_loudly(client):
    iid = client.post("/ingest/transcript", json={"text": "Test."}).json()["incident_id"]
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": {"rodzaj_zdarzenia": {"value": "medyczne", "confidence": 0.9}}}).status_code == 422
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": {"event_type": {"value": "medyczne", "confidence": 0.9}}}).status_code == 422
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": {"life_danger": {"value": "tak", "confidence": 0.9}}}).status_code == 422
    assert client.post(f"/incidents/{iid}/evaluate", json={"labels": {"hands_demand": {"value": "dużo", "confidence": 0.9}}}).status_code == 422
