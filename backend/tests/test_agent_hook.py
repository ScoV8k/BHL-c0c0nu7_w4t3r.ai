"""Agent w przebiegu zgłoszenia (backend/app/agent_hook.py). LLM agenta jest atrapą, narzędzia wołają prawdziwe API
(TestClient) na bazie z seed=42. Groźne akcje: agent proponuje, wykonanie zawsze odrzucone (deny_all)."""
import pytest
from fastapi.testclient import TestClient

from agent import api
from ai.health import ModelUnavailable
from backend.app import agent_hook, repo, simulation as sim
from backend.app.main import app


class FakeLLM:
    def __init__(self, *script):
        self.script, self.requests = list(script), []

    def chat(self, messages, tools):
        self.requests.append([dict(m) for m in messages])
        return self.script.pop(0)


def call(name, **args):
    return {"content": "", "tool_calls": [{"name": name, "arguments": args}]}


@pytest.fixture
def tools_api(client):
    api.set_client(client)
    yield client
    api.set_client(None)


@pytest.fixture
def agent_on(monkeypatch):
    monkeypatch.setenv("BHL_AGENT", "1")


def briefing(iid):
    return [a for a in repo.list_audit(200) if a["action"] == "agent_briefing" and a["args"]["incident_id"] == iid]


def test_briefing_uses_tools_and_only_proposes_dispatch(tools_api):
    units_before = repo.get_incident(6)["units"]
    llm = FakeLLM(call("get_incident", incident_id=6), call("dispatch_units", incident_id=6, unit_type="karetka", count=1),
                  {"content": "P1, luka 18 min. Proponuję karetkę i wolontariusza z pierwszą pomocą.", "tool_calls": []})
    out = agent_hook.run(6, llm=llm)
    event = llm.requests[0][-1]["content"]
    assert "New incident #6" in event and "priority=P1" in event and "gap_minutes=18" in event
    assert out["reply"].startswith("P1") and out["tools"] == ["get_incident", "dispatch_units"]
    assert out["proposed"] == [{"tool": "dispatch_units", "arguments": {"incident_id": 6, "unit_type": "karetka", "count": 1}}]
    assert repo.get_incident(6)["units"] == units_before                   # bez zgody człowieka nic nie pojechało
    [b] = briefing(6)
    assert b["actor"] == "agent" and b["result"]["reply"] == out["reply"]
    calls = [a for a in repo.list_audit(200) if a["action"] == "agent_tool"]
    assert {(a["args"]["tool"], a["result"]["status"]) for a in calls} == {("get_incident", "ok"), ("dispatch_units", "denied")}


def test_missing_agent_model_is_logged_with_message(seeded_db, monkeypatch):
    def missing():
        raise ModelUnavailable("Nie znaleziono modelu qwen3:8b w Ollamie; Uruchom: ollama pull qwen3:8b")
    monkeypatch.setattr(agent_hook, "require_agent_model", missing)
    out = agent_hook.run(7)
    assert "Nie znaleziono modelu" in out["error"]
    [b] = briefing(7)
    assert b["reason"] == "błąd" and "ollama pull" in b["result"]["error"]


def test_evaluate_from_pipeline_starts_briefing_but_not_from_operator(client, agent_on, monkeypatch):
    started = []
    monkeypatch.setattr(agent_hook, "brief", lambda iid, wait=False: started.append(iid))
    iid = client.post("/ingest/transcript", json={"text": "Zalało piwnicę, Wał Miedzeszyński 45."}).json()["incident_id"]
    labels = {"event_type": {"value": "aftermath_of_natural_disaster", "confidence": 0.9},
              "life_danger": {"value": False, "confidence": 0.9}}
    assert client.post(f"/incidents/{iid}/evaluate", json={"summary": "Zalana piwnica", "labels": labels,
                                                          "actor": "ai:basal"}).status_code == 200
    assert client.post(f"/incidents/{iid}/evaluate", json={"summary": "x", "labels": labels,
                                                          "actor": "operator"}).status_code == 200
    assert started == [iid]


def test_brief_disabled(seeded_db, monkeypatch):
    monkeypatch.setenv("BHL_AGENT", "0")
    assert agent_hook.brief(7, wait=True) is None and briefing(7) == []


def test_call_needs_agent_model_too(client, agent_on, monkeypatch):
    monkeypatch.setattr(sim, "require_model", lambda: None)

    def missing():
        raise ModelUnavailable("Nie znaleziono modelu Qwen-9B-uncensored:latest w Ollamie")
    monkeypatch.setattr(agent_hook, "require_agent_model", missing)
    iid = client.post("/ingest/transcript", json={"text": "Pomocy."}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/analyze")
    assert r.status_code == 503 and "Qwen-9B" in r.json()["detail"]


def test_analyze_in_worker_mode_leaves_it_to_worker(client, monkeypatch):
    monkeypatch.setenv("BHL_SIM_AI", "worker")
    monkeypatch.setattr(sim, "require_model", lambda: None)
    iid = client.post("/ingest/transcript", json={"text": "Pomocy."}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/analyze")
    assert r.status_code == 200 and r.json()["state"] == "done" and "ai.worker" in r.json()["step"]
    assert repo.get_incident(iid)["status"] == "nowe"


def test_inline_analysis_ends_with_briefing(client, agent_on, monkeypatch, tools_api):
    """Cały przebieg: rozmowa -> potok AI (atrapa) -> reguły -> odprawa agenta w dzienniku."""
    monkeypatch.setattr(sim, "require_model", lambda: None)
    monkeypatch.setattr(agent_hook, "require_agent_model", lambda: None)
    monkeypatch.setattr(sim, "_spawn", lambda job, fn, *a: (fn(job, *a), job.update(state="done"), dict(job))[-1])
    labels = {"event_type": {"value": "aftermath_of_natural_disaster", "confidence": 0.5, "probabilities": {}}}
    monkeypatch.setattr(sim, "_ai", lambda iid: ({"summary": "Zalana piwnica", "fields": {"address": "Wał Miedzeszyński 45"},
                                                  "labels": labels, "short": "Zalana piwnica"}, "ai:llm"))
    llm = FakeLLM({"content": "Zalana piwnica, etykieta do sprawdzenia.", "tool_calls": []})
    monkeypatch.setattr(agent_hook, "brief", lambda iid, wait=False: agent_hook.run(iid, llm=llm))
    iid = client.post("/ingest/transcript", json={"text": "Zalało piwnicę."}).json()["incident_id"]
    job = client.post(f"/incidents/{iid}/analyze").json()
    assert job["state"] == "done" and "agent" in job["step"]
    assert briefing(iid)[0]["result"]["reply"] == "Zalana piwnica, etykieta do sprawdzenia."


def test_briefing_cannot_cancel_incident(tools_api):
    """B1: anulowanie zwalnia jednostki i odwołuje wolontariuszy, więc w odprawie jest tylko propozycją."""
    before = repo.get_incident(6)["status"]
    llm = FakeLLM(call("cancel_incident", incident_id=6, reason="duplikat"), {"content": "Proponuję anulować.", "tool_calls": []})
    out = agent_hook.run(6, llm=llm)
    assert out["proposed"] == [{"tool": "cancel_incident", "arguments": {"incident_id": 6, "reason": "duplikat"}}]
    assert repo.get_incident(6)["status"] == before != "anulowane"
