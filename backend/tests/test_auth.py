"""Zgoda człowieka i źródło pola pochodzą z tokenu, nie z ciała żądania (punkt 1 przeglądu)."""
import pytest

OP = {"X-Role": "operator", "X-Token": "op-secret", "X-Operator": "ala"}
AG = {"X-Role": "agent", "X-Token": "ag-secret"}


@pytest.fixture
def secured(monkeypatch):
    monkeypatch.setenv("BHL_OPERATOR_TOKEN", "op-secret")
    monkeypatch.setenv("BHL_AGENT_TOKEN", "ag-secret")


def _target(client, h=None):
    """Zgłoszenie bez wysłanych jednostek i wolna karetka (odczyt z nagłówkami roli, gdy tryb z tokenami)."""
    inc = next(i for i in client.get("/incidents", headers=h).json() if not i["units_approved"] and i["status"] in ("nowe", "ocenione"))
    unit = next(u for u in client.get("/resources", headers=h).json()["units"] if u["status"] == "wolna")
    return inc, unit["id"]


def test_agent_cannot_self_approve_dispatch(client, secured):
    inc, uid = _target(client, AG)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "x"}, headers=AG)
    assert r.status_code == 403
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "x"})   # anonim
    assert r.status_code == 401


def test_operator_dispatch_and_approver_comes_from_header(client, secured):
    inc, uid = _target(client, OP)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "podszywam się"}, headers=OP)
    assert r.status_code == 200
    entry = client.get("/audit?action=dispatch_units", headers=OP).json()[0]
    assert entry["args"]["approved_by"] == "ala" and entry["actor"] == "ala"


def test_agent_cannot_close_or_move_units_without_operator(client, secured):
    inc, uid = _target(client, OP)
    assert client.post(f"/incidents/{inc['id']}/close", json={"approved_by": "x"}, headers=AG).status_code == 403
    assert client.patch(f"/units/{uid}", json={"status": "wyslana", "incident_id": inc["id"], "approved_by": "x"},
                        headers=AG).status_code == 403
    assert client.patch(f"/units/{uid}", json={"status": "wyslana", "incident_id": inc["id"]}, headers=OP).status_code == 200


def test_agent_cannot_write_as_operator(client, secured):
    inc = client.get("/incidents", headers=AG).json()[0]
    body = {"pole": "units_needed", "wartosc": 3, "zrodlo": "operator", "wersja": inc["version"]}
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=AG).status_code == 403
    body["zrodlo"] = "ai"
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=AG).status_code == 200
    f = client.get(f"/incidents/{inc['id']}", headers=AG).json()["fields"]["units_needed"]
    assert (f["source"], f["author"]) == ("ai", "agent")


def test_operator_patch_gets_operator_source_and_login(client, secured):
    inc = client.get("/incidents", headers=OP).json()[0]
    body = {"pole": "priority", "wartosc": "P1", "zrodlo": "operator", "wersja": inc["version"], "author": "ktos inny"}
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=OP).status_code == 200
    f = client.get(f"/incidents/{inc['id']}", headers=OP).json()["fields"]["priority"]
    assert (f["source"], f["author"]) == ("operator", "ala")


def test_bad_token_or_role_is_401(client, secured):
    inc = client.get("/incidents", headers=OP).json()[0]
    body = {"pole": "priority", "wartosc": "P1", "zrodlo": "ai", "wersja": inc["version"]}
    for h in ({"X-Role": "operator", "X-Token": "zly"}, {"X-Role": "admin", "X-Token": "op-secret"},
              {"X-Role": "operator"}):
        assert client.patch(f"/incidents/{inc['id']}", json=body, headers=h).status_code == 401


def test_dev_mode_without_tokens_keeps_old_behaviour(client):
    inc, uid = _target(client)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "operator:ala"})
    assert r.status_code == 200


# ---- punkt 2: odrzucone akcje zostawiają ślad w audycie
def test_rejected_dispatch_is_audited(client):
    inc, uid = _target(client)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "actor": "agent"})
    assert r.status_code == 403
    entry = client.get("/audit?action=dispatch_units").json()[0]
    assert entry["result"]["error"] == "ApprovalRequired" and entry["result"]["status"] == 403
    assert entry["actor"] == "agent" and entry["args"]["body"]["unit_ids"] == [uid] and entry["reason"] == "odrzucone"


def test_conflict_and_not_found_are_audited(client):
    inc = client.get("/incidents").json()[0]
    body = {"pole": "units_needed", "wartosc": 1, "zrodlo": "ai", "wersja": inc["version"] + 5}
    assert client.patch(f"/incidents/{inc['id']}", json=body).status_code == 409
    assert client.post("/incidents/9999/close", json={"approved_by": "x"}).status_code == 404
    errs = [(e["action"], e["result"]["error"]) for e in client.get("/audit?limit=5").json() if e["result"] and "error" in e["result"]]
    assert ("update_incident_field", "Conflict") in errs and ("close_incident", "NotFound") in errs


def test_audit_failure_never_breaks_response(client, monkeypatch):
    from backend.app import repo
    monkeypatch.setattr(repo, "audit", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    inc, uid = _target(client)
    assert client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid]}).status_code == 403


def test_successful_calls_are_not_marked_rejected(client):
    inc, uid = _target(client)
    assert client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "ala"}).status_code == 200
    assert all(e["reason"] != "odrzucone" for e in client.get("/audit?action=dispatch_units").json())


# ---- R1: wszystkie endpointy wymagają roli (poza bramką SMS i /health)
OPEN = {"/sms/inbound", "/health", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def _routes():
    import re
    from fastapi.routing import APIRoute
    from backend.app.main import app
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path not in OPEN:
            for m in r.methods:
                yield m, re.sub(r"\{[^}]+\}", "1", r.path)


def test_every_endpoint_requires_a_role_in_secured_mode(client, secured):
    routes = list(_routes())
    assert len(routes) >= 25                                   # nic nie wypadło z listy
    for method, path in routes:
        assert client.request(method, path, json={}).status_code == 401, (method, path)
        assert client.request(method, path, json={}, headers={"X-Role": "operator", "X-Token": "zly"}).status_code == 401, (method, path)


def test_audit_and_phone_numbers_are_not_public(client, secured):
    for path in ("/audit", "/volunteers", "/volunteers/1", "/sms", "/incidents", "/resources"):
        assert client.get(path).status_code == 401, path
    assert client.get("/volunteers", headers=AG).status_code == 200 and client.get("/audit", headers=OP).status_code == 200


def test_pause_and_cancel_are_operator_only(client, secured):
    inc = client.get("/incidents", headers=AG).json()[0]
    assert client.post(f"/incidents/{inc['id']}/volunteers/pause", json={"paused": True}, headers=AG).status_code == 403
    assert client.post(f"/incidents/{inc['id']}/volunteers/pause", json={"paused": True}, headers=OP).status_code == 200
    assert client.post(f"/incidents/{inc['id']}/cancel", json={"reason": "duplikat"}, headers=AG).status_code == 403
    assert client.get(f"/incidents/{inc['id']}", headers=OP).json()["status"] != "anulowane"
    assert client.post(f"/incidents/{inc['id']}/cancel", json={"reason": "duplikat"}, headers=OP).status_code == 200


def test_sms_gateway_and_health_stay_open(client, secured):
    assert client.get("/health").json() == {"ok": True, "auth": "secured"}
    r = client.post("/sms/inbound", json={"od": "+48600000999", "tekst": "Woda w piwnicy", "kanal": "obywatel"})
    assert r.status_code == 200 and r.json()["created"] is True


def test_anonymous_cannot_expire_or_cancel(client, secured):
    assert client.post("/assignments/expire").status_code == 401
    assert client.post("/incidents/1/cancel", json={"reason": "x"}).status_code == 401
    assert client.patch("/incidents/1", json={"pole": "kind", "wartosc": "other", "zrodlo": "ai", "wersja": 1}).status_code == 401


def test_dev_mode_stays_open_and_health_says_so(client):
    assert client.get("/health").json() == {"ok": True, "auth": "dev"}
    assert client.get("/audit").status_code == 200 and client.get("/volunteers").status_code == 200


# ---- R7: nieudane uwierzytelnienia zostawiają ślad (bez tokenu)
def test_failed_authentication_is_audited_without_token(client, secured):
    client.get("/volunteers", headers={"X-Role": "operator", "X-Token": "sekretny-zly-token"})
    client.get("/audit")                                        # brak nagłówków
    client.post("/incidents/1/volunteers/pause", json={"paused": True}, headers=AG)     # odmowa roli
    rows = [e for e in client.get("/audit?action=auth_denied", headers=OP).json()]
    assert {(e["result"]["status"], e["args"]["path"]) for e in rows} >= {(401, "/volunteers"), (401, "/audit"), (403, "/incidents/1/volunteers/pause")}
    assert all(e["reason"] == "odrzucone" for e in rows)
    assert "sekretny-zly-token" not in str(rows) and "ag-secret" not in str(rows)


def test_auth_audit_failure_does_not_change_response(client, secured, monkeypatch):
    from backend.app import repo
    monkeypatch.setattr(repo, "audit", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert client.get("/audit").status_code == 401


# ---- WebSocket: uwierzytelnienie pierwszą wiadomością (token nie może być w adresie, bo trafia do logów)
def _rejected(ws):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    return e.value.code


def test_websocket_rejects_bad_or_missing_hello_when_secured(client, secured):
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"role": "operator", "token": "zly"})
        assert _rejected(ws) == 4401
    with client.websocket_connect("/ws") as ws:
        ws.send_text("to nie jest json")
        assert _rejected(ws) == 4401
    with client.websocket_connect("/ws") as ws:
        ws.send_json({})
        assert _rejected(ws) == 4401


def test_websocket_token_in_url_is_not_accepted(client, secured):
    with client.websocket_connect("/ws?role=operator&token=op-secret") as ws:      # dobre dane w adresie nic nie dają
        ws.send_json({})
        assert _rejected(ws) == 4401


def test_websocket_streams_events_after_valid_hello(client, secured):
    import time
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"role": "operator", "token": "op-secret", "operator": "ala"})
        time.sleep(0.3)                                          # serwer ustala punkt startowy strumienia
        client.post("/audit", json={"action": "ping_ws", "actor": "x"}, headers=OP)
        assert ws.receive_json()["action"] == "ping_ws"


def test_websocket_open_in_dev_mode(client):
    import time
    with client.websocket_connect("/ws") as ws:
        time.sleep(0.3)
        client.post("/audit", json={"action": "ping_dev"})
        assert ws.receive_json()["action"] == "ping_dev"
