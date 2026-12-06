"""Zgoda człowieka i źródło pola pochodzą z tokenu, nie z ciała żądania (punkt 1 przeglądu)."""
import pytest

OP = {"X-Role": "operator", "X-Token": "op-secret", "X-Operator": "ala"}
AG = {"X-Role": "agent", "X-Token": "ag-secret"}


@pytest.fixture
def secured(monkeypatch):
    monkeypatch.setenv("BHL_OPERATOR_TOKEN", "op-secret")
    monkeypatch.setenv("BHL_AGENT_TOKEN", "ag-secret")


def _target(client):
    """Zgłoszenie bez wysłanych jednostek i wolna karetka."""
    inc = next(i for i in client.get("/incidents").json() if not i["units_approved"] and i["status"] in ("nowe", "ocenione"))
    unit = next(u for u in client.get("/resources").json()["units"] if u["status"] == "wolna")
    return inc, unit["id"]


def test_agent_cannot_self_approve_dispatch(client, secured):
    inc, uid = _target(client)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "x"}, headers=AG)
    assert r.status_code == 403
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "x"})   # anonim
    assert r.status_code == 403


def test_operator_dispatch_and_approver_comes_from_header(client, secured):
    inc, uid = _target(client)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "podszywam się"}, headers=OP)
    assert r.status_code == 200
    entry = client.get("/audit?action=dispatch_units").json()[0]
    assert entry["args"]["approved_by"] == "ala" and entry["actor"] == "ala"


def test_agent_cannot_close_or_move_units_without_operator(client, secured):
    inc, uid = _target(client)
    assert client.post(f"/incidents/{inc['id']}/close", json={"approved_by": "x"}, headers=AG).status_code == 403
    assert client.patch(f"/units/{uid}", json={"status": "wyslana", "incident_id": inc["id"], "approved_by": "x"},
                        headers=AG).status_code == 403
    assert client.patch(f"/units/{uid}", json={"status": "wyslana", "incident_id": inc["id"]}, headers=OP).status_code == 200


def test_agent_cannot_write_as_operator(client, secured):
    inc = client.get("/incidents").json()[0]
    body = {"pole": "units_needed", "wartosc": 3, "zrodlo": "operator", "wersja": inc["version"]}
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=AG).status_code == 403
    body["zrodlo"] = "ai"
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=AG).status_code == 200
    f = client.get(f"/incidents/{inc['id']}").json()["fields"]["units_needed"]
    assert (f["source"], f["author"]) == ("ai", "agent")


def test_operator_patch_gets_operator_source_and_login(client, secured):
    inc = client.get("/incidents").json()[0]
    body = {"pole": "priority", "wartosc": "P1", "zrodlo": "operator", "wersja": inc["version"], "author": "ktos inny"}
    assert client.patch(f"/incidents/{inc['id']}", json=body, headers=OP).status_code == 200
    f = client.get(f"/incidents/{inc['id']}").json()["fields"]["priority"]
    assert (f["source"], f["author"]) == ("operator", "ala")


def test_bad_token_or_role_is_401(client, secured):
    inc = client.get("/incidents").json()[0]
    body = {"pole": "priority", "wartosc": "P1", "zrodlo": "ai", "wersja": inc["version"]}
    for h in ({"X-Role": "operator", "X-Token": "zly"}, {"X-Role": "admin", "X-Token": "op-secret"},
              {"X-Role": "operator"}):
        assert client.patch(f"/incidents/{inc['id']}", json=body, headers=h).status_code == 401


def test_dev_mode_without_tokens_keeps_old_behaviour(client):
    inc, uid = _target(client)
    r = client.post(f"/incidents/{inc['id']}/dispatch", json={"unit_ids": [uid], "approved_by": "operator:ala"})
    assert r.status_code == 200
