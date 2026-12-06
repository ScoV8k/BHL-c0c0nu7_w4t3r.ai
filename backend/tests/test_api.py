"""Test przez HTTP: kontrakty z dokumentacji (ten sam przebieg co w prawdziwym użyciu)."""

PATCH = lambda f, v, src, ver, author="operator:ala": {"pole": f, "wartosc": v, "zrodlo": src, "wersja": ver, "author": author}


def test_list_and_get_incident(client):
    items = client.get("/incidents").json()
    assert len(items) == 12
    ranks = [i["fields"].get("priority", {}).get("value") for i in items]
    assert ranks == sorted(ranks, key=lambda p: (p is None, p))               # priorytet rosnąco, brak na końcu
    one = client.get(f"/incidents/{items[0]['id']}").json()
    assert {"transcript", "assignments", "units", "labels", "evaluation", "version"} <= set(one)
    assert client.get("/incidents/9999").status_code == 404


def test_resources_counts_come_from_db(client):
    r = client.get("/resources").json()
    assert r["counts"]["karetka"]["wolna"] == 3 and len(r["units"]) == 14


def test_pipeline_flow_ingest_to_evaluate_to_patch(client):
    r = client.post("/ingest/transcript", json={"text": "Woda w piwnicy.", "source": "call"}).json()
    iid = r["incident_id"]
    client.post("/ingest/transcript", json={"text": "Okopowa 3.", "incident_id": iid})
    assert client.get(f"/incidents/{iid}/llm_input").json()["transcript"] == "Woda w piwnicy. Okopowa 3."
    ev = {"summary": "Woda w piwnicy.", "fields": {"address": "Okopowa 3", "victims": "1"},
          "labels": {"event_type": {"value": "aftermath_of_natural_disaster", "confidence": 0.9}},
          "result": {"priority": "P3", "scenario": 1, "volunteers_needed": 1, "skills_required": [], "reasons": ["x"]}}
    assert client.post(f"/incidents/{iid}/evaluate", json=ev).status_code == 200
    inc = client.get(f"/incidents/{iid}").json()
    assert inc["status"] == "ocenione" and inc["fields"]["priority"]["value"] == "P3"
    ok = client.patch(f"/incidents/{iid}", json=PATCH("priority", "P2", "operator", inc["version"])).json()
    assert ok["applied"] and ok["version"] == inc["version"] + 1
    stale = client.patch(f"/incidents/{iid}", json=PATCH("priority", "P1", "operator", inc["version"]))
    assert stale.status_code == 409


def test_http_error_mapping(client):
    assert client.post("/ingest/transcript", json={"text": "  "}).status_code == 422
    assert client.post("/incidents/1/dispatch", json={"unit_ids": [1]}).status_code == 403     # brak zgody
    assert client.post("/incidents/9999/cancel", json={"reason": "x"}).status_code == 404
    assert client.post("/sms/inbound", json={"od": "+48", "tekst": "x", "kanal": "faks"}).status_code == 422


def test_dispatch_with_approval(client):
    iid = client.get("/incidents").json()[-1]["id"]                           # zgłoszenie bez oceny
    free = client.get("/resources").json()["counts"]["straz"]["wolna"]
    unit = [u for u in client.get("/resources").json()["units"] if u["type"] == "straz"][0]["id"]
    assert client.post(f"/incidents/{iid}/dispatch", json={"unit_ids": [unit], "approved_by": "operator:ala"}).status_code == 200
    assert client.get("/resources").json()["counts"]["straz"]["wolna"] == free - 1


def test_sms_inbound_both_channels(client):
    n = len(client.get("/incidents").json())
    out = client.post("/sms/inbound", json={"od": "+48999", "tekst": "TAK", "kanal": "wolontariusz"}).json()
    assert out == {"changed": False} and len(client.get("/incidents").json()) == n
    out = client.post("/sms/inbound", json={"od": "+48998", "tekst": "pożar kosza", "kanal": "obywatel"}).json()
    assert out["created"] and len(client.get("/incidents").json()) == n + 1


def test_notify_endpoint_respects_scenario(client):
    scen4 = next(i for i in client.get("/incidents").json() if i["fields"].get("scenario", {}).get("value") == 4)
    assert client.post(f"/incidents/{scen4['id']}/volunteers/notify", json={}).status_code == 422


def test_audit_and_tool_call_logging(client):
    client.post("/audit", json={"actor": "agent", "action": "queue_summary", "args": {}, "result": "3 zdania"})
    assert client.get("/audit", params={"action": "queue_summary"}).json()[0]["actor"] == "agent"


def test_websocket_streams_new_audit_rows(client):
    with client.websocket_connect("/ws") as ws:
        client.post("/audit", json={"actor": "agent", "action": "ping_ws"})
        assert ws.receive_json()["action"] == "ping_ws"


# ---- pętla wygaszania braku odpowiedzi
def test_expire_loop_is_off_in_tests_by_default(client):
    from backend.app.main import app
    with client:                                   # uruchamia lifespan
        assert app.state.expire_task is None


def test_expire_loop_runs_and_stops_with_app(seeded_db, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    from backend.app import repo
    from backend.app.main import app
    calls = []
    monkeypatch.setenv("BHL_EXPIRE_LOOP", "1")
    monkeypatch.setenv("BHL_EXPIRE_INTERVAL", "0.05")
    monkeypatch.setattr(repo, "expire_unanswered", lambda: calls.append(1) or [])
    with TestClient(app) as c:
        task = app.state.expire_task
        assert task is not None and not task.done()
        deadline = time.time() + 3
        while len(calls) < 2 and time.time() < deadline:
            time.sleep(0.05)
        assert len(calls) >= 2                     # działa cyklicznie
        assert c.get("/resources").status_code == 200
    assert task.done() and task.cancelled()         # zatrzymana razem z aplikacją
    n = len(calls); time.sleep(0.2)
    assert len(calls) == n


def test_expire_loop_survives_errors(seeded_db, monkeypatch):
    import time
    from fastapi.testclient import TestClient
    from backend.app import repo
    from backend.app.main import app
    calls = []

    def boom():
        calls.append(1)
        raise RuntimeError("x")
    monkeypatch.setenv("BHL_EXPIRE_LOOP", "1")
    monkeypatch.setenv("BHL_EXPIRE_INTERVAL", "0.05")
    monkeypatch.setattr(repo, "expire_unanswered", boom)
    with TestClient(app):
        deadline = time.time() + 3
        while len(calls) < 3 and time.time() < deadline:
            time.sleep(0.05)
    assert len(calls) >= 3


def test_http_patch_ai_cannot_overwrite_operator_address(client):
    iid = client.get("/incidents").json()[0]["id"]
    v = lambda: client.get(f"/incidents/{iid}").json()["version"]
    assert client.patch(f"/incidents/{iid}", json=PATCH("address", "Okopowa 3", "operator", v())).status_code == 200
    r = client.patch(f"/incidents/{iid}", json=PATCH("address", "Okopowa 33", "ai", v(), "agent")).json()
    assert r["applied"] is False and r["suggestion"] is True
    inc = client.get(f"/incidents/{iid}").json()
    assert inc["address"] == "Okopowa 3" and inc["suggestions"][-1]["value"] == "Okopowa 33"
