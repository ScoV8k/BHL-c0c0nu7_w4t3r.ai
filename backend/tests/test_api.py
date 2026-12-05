"""Test przez HTTP: ten sam przebieg co w prawdziwym użyciu (agent proponuje, człowiek zatwierdza)."""


def test_list_and_get_incident(client):
    items = client.get("/incidents").json()
    assert len(items) == 8
    assert items == sorted(items, key=lambda i: (i["priority"], -i["id"]))
    one = client.get(f"/incidents/{items[0]['id']}").json()
    assert "reports" in one
    assert client.get("/incidents/9999").status_code == 404


def test_unit_counts(client):
    assert client.get("/units/counts").json()["ambulance"]["free"] == 4


def test_full_flow(client):
    cid = client.post("/calls", params={"caller_phone": "+48600"}).json()["id"]
    client.post(f"/calls/{cid}/chunks", params={"seq": 1, "text": "woda w piwnicy"})
    assert client.get(f"/calls/{cid}/transcript").json()["text"] == "woda w piwnicy"
    rid = client.post("/reports", json={"source": "call", "call_id": cid, "hazard": "water",
                                        "lat": 52.23, "lon": 21.01}).json()["id"]
    iid = client.post("/incidents", json={"priority": 3, "fields": {"hazard": "water", "lat": 52.23, "lon": 21.01,
                                                                     "volunteers_needed": 1}}).json()["id"]
    assert client.post(f"/reports/{rid}/merge", json={"incident_id": iid}).status_code == 200
    # obniżenie priorytetu -> zgoda
    r = client.post(f"/incidents/{iid}/priority", json={"priority": 4}).json()
    assert "pending_approval" in r
    pending = client.get("/approvals").json()
    assert any(a["id"] == r["pending_approval"] for a in pending)
    assert client.post(f"/approvals/{r['pending_approval']}/decide",
                       json={"approve": True, "decided_by": "dyzurny1"}).json()["executed"] is True
    assert client.get(f"/incidents/{iid}").json()["priority"] == 4
    assert any(a["tool"] == "decide_approval" for a in client.get("/audit").json())


def test_errors_map_to_http(client):
    assert client.post("/reports", json={"source": "fax"}).status_code == 422
    assert client.post("/incidents/1/status", json={"status": "done"}).status_code == 422
    assert client.post("/approvals/9999/decide", json={"approve": True, "decided_by": "x"}).status_code == 404


def test_volunteer_sms_endpoint_ignores_strangers(client):
    n = len(client.get("/reports").json())
    assert client.post("/sms/volunteer", json={"phone": "+48999", "body": "TAK"}).json() == {"changed": False}
    assert len(client.get("/reports").json()) == n
