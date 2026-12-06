"""K1: potok AI zapisuje wynik w backendzie (z tokenem agenta) i sam rusza po rozmowie i po SMS."""
import pytest

from ai.backend_io import auth_headers, process_incident, send_evaluation
from ai.pipeline import Pipeline
from ai.worker import Worker

from .conftest import llm_json
from .test_backend_io import REPLY, backend_db  # noqa: F401


@pytest.fixture
def api(backend_db):  # noqa: F811
    from fastapi.testclient import TestClient
    from backend.app.main import app
    return TestClient(app)


def pipe(make_cleaner, reply=REPLY):
    cleaner, client = make_cleaner([reply])
    return Pipeline(cleaner=cleaner), client


def new_call(api, *texts):
    iid = None
    for t in texts:
        iid = api.post("/ingest/transcript", json={"text": t, "incident_id": iid}).json()["incident_id"]
    return iid


def test_result_is_saved_in_backend(api, make_cleaner):
    iid = new_call(api, "halo sąsiad leży", "długa dwanaście")
    p, _ = pipe(make_cleaner)
    res, out = process_incident(iid, p, http=api)
    inc = api.get(f"/incidents/{iid}").json()
    assert inc["summary"] == "Mężczyzna leży na klatce, Długa 12." and inc["address"] == "Długa 12" and inc["victims"] == "1"
    assert inc["lat"] is not None                                       # geokoder zadziałał na zapisanym adresie
    assert res.fields.address.value == "Długa 12" and out["version"] >= 1


def test_http_error_is_not_swallowed(api, make_cleaner):
    iid = new_call(api, "halo")
    p, _ = pipe(make_cleaner)
    res = p.on_transcript(iid, "halo", "call")
    api.post(f"/incidents/{iid}/cancel", json={"reason": "test"})
    with pytest.raises(Exception):
        send_evaluation(iid, res, http=api)


def test_agent_token_is_sent(monkeypatch):
    monkeypatch.delenv("BHL_AGENT_TOKEN", raising=False)
    assert auth_headers() == {"X-Role": "agent"}
    monkeypatch.setenv("BHL_AGENT_TOKEN", "ag-secret")
    assert auth_headers() == {"X-Role": "agent", "X-Token": "ag-secret"}


def test_with_tokens_enabled_pipeline_needs_token(api, make_cleaner, monkeypatch):
    monkeypatch.setenv("BHL_OPERATOR_TOKEN", "op-secret")
    monkeypatch.setenv("BHL_AGENT_TOKEN", "ag-secret")
    iid = None
    iid = api.post("/ingest/transcript", json={"text": "halo sąsiad leży"}, headers={"X-Role": "agent", "X-Token": "ag-secret"}).json()["incident_id"]
    p, _ = pipe(make_cleaner)
    api.headers.clear()                                                   # klient bez tokenu: 401 (stan przed poprawką)
    with pytest.raises(Exception):
        process_incident(iid, p, http=api)
    api.headers.update(auth_headers())                                    # z tokenem agenta z env: przechodzi
    process_incident(iid, p, http=api)
    assert api.get(f"/incidents/{iid}").json()["summary"]
    api.headers.update({"X-Role": "agent", "X-Token": "zly"})
    with pytest.raises(Exception):
        process_incident(iid, p, http=api)


def test_worker_processes_sms_after_quiet_cycle(api, make_cleaner):
    r = api.post("/sms/inbound", json={"od": "+48500100200", "tekst": "Zalało piwnicę Długa 12", "kanal": "obywatel"})
    assert r.status_code == 200, r.text
    iid = next(i["id"] for i in api.get("/incidents").json() if i["source"] == "sms" and not i["summary"])
    p, client = pipe(make_cleaner)
    w = Worker(api, p)
    assert w.tick() == [] and not api.get(f"/incidents/{iid}").json()["summary"]      # pierwszy cykl: czekamy aż ucichnie
    assert iid in w.tick()
    assert api.get(f"/incidents/{iid}").json()["summary"] == "Mężczyzna leży na klatce, Długa 12."
    calls = len(client.calls)
    w.tick(); w.tick()
    assert len(client.calls) == calls                                      # bez nowej treści nie liczy ponownie


def test_worker_reprocesses_when_call_grows_and_skips_closed(api, make_cleaner):
    iid = new_call(api, "halo sąsiad leży")
    p, client = pipe(make_cleaner)
    w = Worker(api, p)
    w.tick(); assert iid in w.tick()
    new_call_id = api.post("/ingest/transcript", json={"text": "i jeszcze długa dwanaście", "incident_id": iid}).json()["incident_id"]
    assert new_call_id == iid
    w.tick()
    assert iid in w.tick() and len(client.calls) == 2
    api.post(f"/incidents/{iid}/cancel", json={"reason": "test"})
    api.post("/ingest/transcript", json={"text": "dopisek", "incident_id": iid})
    w.tick(); w.tick()
    assert len(client.calls) == 2


def test_worker_survives_failure_and_retries(api, make_cleaner):
    iid = new_call(api, "halo sąsiad leży")
    p, _ = pipe(make_cleaner)
    calls = []

    def flaky(i, pipeline, http=None):
        calls.append(i)
        if len(calls) == 1:
            raise RuntimeError("ollama niedostępna")
        return process_incident(i, pipeline, http=http)

    w = Worker(api, p, process=flaky)
    w.tick(); w.tick()                                                    # pierwsza próba pada, worker żyje
    assert not api.get(f"/incidents/{iid}").json()["summary"]
    assert iid in w.tick() and api.get(f"/incidents/{iid}").json()["summary"]


def test_worker_does_not_redo_incidents_already_summarised(api, make_cleaner):
    iid = new_call(api, "halo sąsiad leży")
    api.post(f"/incidents/{iid}/evaluate", json={"summary": "Już opisane.", "fields": {}, "labels": {}})
    p, client = pipe(make_cleaner)
    w = Worker(api, p)
    w.tick(); w.tick()
    assert client.calls == []


def test_worker_skips_cancelled_incident_never_processed(api, make_cleaner):
    iid = new_call(api, "halo sąsiad leży")
    api.post(f"/incidents/{iid}/cancel", json={"reason": "test"})
    p, client = pipe(make_cleaner)
    w = Worker(api, p)
    w.tick(); w.tick(); w.tick()
    assert client.calls == []
