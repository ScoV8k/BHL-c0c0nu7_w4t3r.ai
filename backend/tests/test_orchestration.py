"""Orkiestracja: etykiety -> geokodowanie -> ETA -> silnik reguł -> automatyczne powiadomienia (F1, F2, F3, F6, F7).
Sceny demo z dokumentacji przechodzą end-to-end przez HTTP, bez liczenia czegokolwiek po stronie klienta."""
import pytest
from backend.app import geocode

OP = {"X-Role": "operator", "X-Token": "op-secret", "X-Operator": "ala"}
AG = {"X-Role": "agent", "X-Token": "ag-secret"}


def L(**kw):
    return {k: {"value": v, "confidence": 0.9} for k, v in kw.items()}


MEDICAL = dict(event_type="medical", life_danger=True, critical_time=True, injured_people="1", safe_for_volunteers=True,
               critical_condition="heart_attack_or_collapse", hands_demand="low")
CLEANUP = dict(event_type="aftermath_of_natural_disaster", life_danger=False, critical_time=False, injured_people="1",
               safe_for_volunteers=True, hands_demand="low")


def new_incident(client, address, labels, headers=None):
    iid = client.post("/ingest/transcript", json={"text": "Zgłoszenie testowe."}, headers=headers).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/evaluate", json={"summary": "Test.", "fields": {"address": address}, "labels": L(**labels)},
                    headers=headers)
    assert r.status_code == 200, r.text
    return iid, r.json()


def get(client, iid, headers=None):
    return client.get(f"/incidents/{iid}", headers=headers).json()


# ---------------------------------------------------------------- F2: geokoder
@pytest.mark.parametrize("text,precision,matched", [
    ("Długa 12", "address", "dluga 12"), ("ul. Długa 12a, Warszawa", "address", "dluga 12"), ("DŁUGA 12", "address", "dluga 12"),
    ("Grochowska 114/116", "address", "grochowska 114"), ("Długa 99", "street", "dluga"),
    ("Park Skaryszewski", "place", "park skaryszewski"), ("Wał Miedzeszyński 45", "address", "wal miedzeszynski 45")])
def test_geocoder_matches_forms(text, precision, matched):
    hit = geocode.geocode(text)
    assert hit and hit["precision"] == precision and hit["matched"] == matched and 52 < hit["lat"] < 53 and 20.8 < hit["lon"] < 21.3


@pytest.mark.parametrize("text", ["Kosmiczna 1", "", "   ", None, "12"])
def test_geocoder_unknown_is_none(text):
    assert geocode.geocode(text) is None


def test_every_demo_script_address_is_geocoded():
    for a in ("Solec 18", "Wał Miedzeszyński 45", "Wał Miedzeszyński 47", "Targowa 27", "Grochowska 114", "Marszałkowska 100",
              "Nowy Świat 12", "Radzymińska 210", "Długa 12", "Puławska 100", "Park Skaryszewski"):
        assert geocode.geocode(a), a


def test_address_becomes_position_and_is_audited(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Długa 12"}})
    inc = get(client, iid)
    assert (inc["lat"], inc["lon"]) == (52.2494, 21.0055) and inc["fields"]["lat"]["source"] == "ai"
    assert any(e["args"]["id"] == iid for e in client.get("/audit?action=geocode_incident").json())


def test_unknown_address_leaves_no_position(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Kosmiczna 1"}})
    assert get(client, iid)["lat"] is None


def test_operator_position_is_not_overwritten_by_geocoder(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    v = lambda: get(client, iid)["version"]
    for f, val in (("lat", 52.3), ("lon", 21.1)):
        client.patch(f"/incidents/{iid}", json={"pole": f, "wartosc": val, "zrodlo": "operator", "wersja": v()})
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Długa 12"}})
    inc = get(client, iid)
    assert (inc["lat"], inc["lon"]) == (52.3, 21.1)


def test_operator_address_correction_moves_ai_position(client):
    iid, _ = new_incident(client, "Długa 12", CLEANUP)
    client.patch(f"/incidents/{iid}", json={"pole": "address", "wartosc": "Targowa 27", "zrodlo": "operator", "wersja": get(client, iid)["version"]})
    assert (get(client, iid)["lat"], get(client, iid)["lon"]) == (52.2528, 21.0383)


# ---------------------------------------------------------------- F1: backend sam liczy reguły
def test_scene_b_free_ambulances_services_only(client):
    iid, out = new_incident(client, "Długa 12", MEDICAL)
    inc, ev = get(client, iid), get(client, iid)["evaluation"]
    assert inc["status"] == "ocenione" and inc["fields"]["priority"]["value"] == "P1"
    assert inc["fields"]["scenario"]["value"] == 4 and inc["fields"]["units_needed"]["value"] >= 1
    assert ev["eta"]["services"]["wait_min"] == 0 and ev["gap"]["gap_min"] < 0           # wolna karetka: luka ujemna
    assert out["rules"]["scenario"] == 4 and out["notified"] == []
    assert not any(a["status"] == "powiadomiony" for a in inc["assignments"])              # scenariusz 4: żadnych wolontariuszy


def test_scene_c_after_load_bridge_with_first_aid_volunteer(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    assert get(client, iid)["fields"]["scenario"]["value"] == 4
    r = client.post("/simulation/load", json={"action": "increase", "type": "karetka", "busy_min": 25}).json()
    assert r["units_changed"] and r["counts"]["karetka"].get("wolna", 0) == 0
    out = client.post(f"/incidents/{iid}/reevaluate").json()
    inc = get(client, iid)
    assert out["rules"]["scenario"] == 2 and inc["fields"]["scenario"]["value"] == 2
    gap = inc["evaluation"]["gap"]
    assert gap["gap_min"] > 0 and gap["eta_min"] > 25 and gap["window_min"] == 10
    assert any("ETA służb" in x and "> okno 10 min" in x for x in inc["evaluation"]["reasons"])
    assert inc["evaluation"]["skills_required"] == ["first_aid"] and out["notified"]
    assert inc["evaluation"]["eta"]["volunteer"]["eta_min"] < gap["eta_min"]               # wolontariusz szybszy niż służby
    first_aiders = {v["id"] for v in client.get("/volunteers").json() if "first_aid" in v["labels"]}
    assert set(out["notified"]) <= first_aiders
    sms = client.get(f"/sms?incident_id={iid}").json()
    assert sms and all(m["direction"] == "out" and "Zadanie" in m["body"] and "wody" not in m["body"] for m in sms)   # SMS medyczny bez wody


def test_reevaluate_is_idempotent_and_keeps_scenario_2(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    client.post("/simulation/load", json={"action": "increase"})
    first = client.post(f"/incidents/{iid}/reevaluate").json()
    second = client.post(f"/incidents/{iid}/reevaluate").json()
    assert second["rules"]["scenario"] == 2 and second["notified"] == []                   # nikt nie dostaje SMS-a drugi raz
    assert len(get(client, iid)["assignments"]) == len(first["notified"])


def test_reset_load_returns_to_services_only_without_lowering_priority(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    client.post("/simulation/load", json={"action": "increase"})
    client.post(f"/incidents/{iid}/reevaluate")
    client.post("/simulation/load", json={"action": "reset"})
    out = client.post(f"/incidents/{iid}/reevaluate").json()
    assert out["rules"]["scenario"] == 4 and get(client, iid)["fields"]["priority"]["value"] == "P1"


def test_engine_never_lowers_priority_or_overrides_operator(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    ver = get(client, iid)["version"]
    client.patch(f"/incidents/{iid}", json={"pole": "priority", "wartosc": "P3", "zrodlo": "operator", "wersja": ver})
    client.post(f"/incidents/{iid}/reevaluate")
    inc = get(client, iid)
    assert inc["fields"]["priority"]["value"] == "P3" and inc["fields"]["priority"]["source"] == "operator"
    assert any(s["field"] == "priority" and s["value"] == "P1" for s in inc["suggestions"])


def test_partial_labels_accumulate_across_evaluations(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Długa 12"}, "labels": L(event_type="medical")})
    client.post(f"/incidents/{iid}/evaluate", json={"labels": L(life_danger=True)})            # kolejny fragment rozmowy
    inc = get(client, iid)
    assert set(inc["labels"]) == {"event_type", "life_danger"} and inc["fields"]["priority"]["value"] == "P1"


def test_without_labels_nothing_is_computed_and_reevaluate_is_rejected(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    assert client.post(f"/incidents/{iid}/evaluate", json={"summary": "tylko streszczenie"}).json()["version"]
    assert get(client, iid)["status"] == "nowe"
    assert client.post(f"/incidents/{iid}/reevaluate").status_code == 422


def test_explicit_result_is_still_stored_as_given(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/evaluate", json={"labels": L(event_type="other"), "result": {"priority": "P4", "scenario": 4}})
    assert r.status_code == 200 and "rules" not in r.json() and get(client, iid)["fields"]["priority"]["value"] == "P4"


def test_closed_incident_cannot_be_reevaluated(client):
    iid, _ = new_incident(client, "Długa 12", CLEANUP)
    client.post(f"/incidents/{iid}/cancel", json={"reason": "test"})
    assert client.post(f"/incidents/{iid}/reevaluate").status_code == 422


# ---------------------------------------------------------------- F3: scenariusze 1-3 powiadamiają same
def test_scene_a_volunteers_notified_automatically(client):
    iid, out = new_incident(client, "Solec 18", CLEANUP)
    assert out["rules"]["scenario"] == 1 and out["notified"]
    inc = get(client, iid)
    assert inc["fields"]["scenario"]["value"] == 1 and inc["fields"]["units_needed"]["value"] == 0
    assert [a["status"] for a in inc["assignments"]] == ["powiadomiony"] * len(out["notified"])
    assert all("wody powyżej kolan" in m["body"] for m in client.get(f"/sms?incident_id={iid}").json())


def test_scene_a_full_flow_tak_koniec_closes_incident(client):
    iid, out = new_incident(client, "Solec 18", CLEANUP)
    phone = next(v["phone"] for v in client.get("/volunteers").json() if v["id"] == out["notified"][0])
    assert client.post("/sms/inbound", json={"od": phone, "tekst": "Tak, jadę", "kanal": "wolontariusz"}).json()["state"] == "zgoda"
    r = client.post("/sms/inbound", json={"od": phone, "tekst": "KONIEC", "kanal": "wolontariusz"}).json()
    assert get(client, iid)["volunteers_needed"] == 1 and r["incident_closed"] is True      # scena A: jeden KONIEC zamyka


def test_paused_volunteers_are_not_notified(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    client.post(f"/incidents/{iid}/volunteers/pause", json={"paused": True})
    r = client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Solec 18"}, "labels": L(**CLEANUP)}).json()
    assert r["rules"]["scenario"] == 1 and r["notified"] == []


def _free_search_volunteers(n):
    """W seedzie wszyscy wolontariusze z 'search' są zajęci, więc tworzymy wolnych przy Parku Skaryszewskim."""
    from backend.app import repo
    for i in range(n):
        vid = repo.register_volunteer(f"+4850099{i:04d}", "test")
        repo.update_volunteer_profile(vid, "test", name=f"Szukacz {i}", labels=["search"], lat=52.2440 + i * 0.001, lon=21.0560,
                                      max_distance_km=8, trust_level=2)
        repo.record_consent(vid, "test"); repo.activate_volunteer(vid, "test")


def test_many_volunteers_scenario_3(client):
    _free_search_volunteers(6)
    labels = dict(event_type="missing_person", life_danger=False, critical_time=False, injured_people="1",
                  safe_for_volunteers=True, hands_demand="high")
    iid, out = new_incident(client, "Park Skaryszewski", labels)
    assert out["rules"]["scenario"] == 3 and out["rules"]["skills_required"] == ["search"]
    assert get(client, iid)["volunteers_needed"] == 5 and len(out["notified"]) == 5


def test_dangerous_event_never_notifies_volunteers(client):
    labels = {**CLEANUP, "extra_hazard": "electricity"}
    iid, out = new_incident(client, "Solec 18", labels)
    assert out["rules"]["scenario"] == 4 and out["notified"] == [] and get(client, iid)["assignments"] == []


def test_unknown_address_is_explained_not_failed(client):
    iid, out = new_incident(client, "Kosmiczna 1", CLEANUP)
    assert out["rules"]["scenario"] == 1 and out["notified"] == []
    assert any("brak pozycji" in x for x in get(client, iid)["evaluation"]["reasons"])
    client.patch(f"/incidents/{iid}", json={"pole": "address", "wartosc": "Solec 18", "zrodlo": "operator", "wersja": get(client, iid)["version"]})
    assert client.post(f"/incidents/{iid}/reevaluate").json()["notified"]                  # po poprawce adresu ruszają SMS-y


# ---------------------------------------------------------------- F6: symulacja obciążenia
def test_load_increase_only_touches_free_units_of_type_and_reset_only_artificial(client):
    before = client.get("/resources").json()["counts"]
    r = client.post("/simulation/load", json={"action": "increase", "type": "karetka", "busy_min": 30}).json()
    assert r["counts"]["karetka"].get("wolna", 0) == 0 and r["counts"]["straz"] == before["straz"]
    units = {u["id"]: u for u in client.get("/resources").json()["units"]}
    assert all(units[i]["incident_id"] is None and units[i]["free_at"] for i in r["units_changed"])
    back = client.post("/simulation/load", json={"action": "reset", "type": "karetka"}).json()
    assert sorted(back["units_changed"]) == sorted(r["units_changed"])
    after = client.get("/resources").json()["counts"]["karetka"]
    assert after.get("wolna", 0) == before["karetka"].get("wolna", 0) and after.get("wyslana", 0) == before["karetka"].get("wyslana", 0)


def test_load_validation(client):
    for body in ({"action": "boom"}, {"action": "increase", "type": "czołg"}, {"action": "increase", "busy_min": 0},
                 {"action": "increase", "busy_min": 9999}):
        assert client.post("/simulation/load", json=body).status_code == 422


def test_load_is_operator_only_and_audited(client, monkeypatch):
    monkeypatch.setenv("BHL_OPERATOR_TOKEN", "op-secret"); monkeypatch.setenv("BHL_AGENT_TOKEN", "ag-secret")
    assert client.post("/simulation/load", json={"action": "increase"}, headers=AG).status_code == 403
    assert client.post("/simulation/load", json={"action": "increase"}).status_code == 401
    assert client.post("/simulation/load", json={"action": "increase"}, headers=OP).status_code == 200
    assert client.get("/audit?action=set_load", headers=OP).json()[0]["actor"] == "ala"


# ---------------------------------------------------------------- F7: częściowa obsada
def _vol_phone(client, vid):
    return next(v["phone"] for v in client.get("/volunteers").json() if v["id"] == vid)


def _sms(client, phone, text):
    return client.post("/sms/inbound", json={"od": phone, "tekst": text, "kanal": "wolontariusz"}).json()


def test_partial_staffing_first_yes_assigns_and_single_koniec_does_not_close(client):
    from backend.app import repo
    iid, out = new_incident(client, "Solec 18", CLEANUP)
    repo.update_field(iid, "volunteers_needed", 2, "operator", get(client, iid)["version"], "operator:ala")
    vols = [a["volunteer_id"] for a in get(client, iid)["assignments"]]
    for extra in vols[1:]:                                                     # zostaje jeden kandydat z dwóch potrzebnych
        _sms(client, _vol_phone(client, extra), "NIE")
    phone = _vol_phone(client, vols[0])
    assert _sms(client, phone, "TAK")["state"] == "zgoda"
    assert get(client, iid)["status"] == "przydzielone"                         # pierwsza zgoda: ktoś jedzie
    r = _sms(client, phone, "KONIEC")
    inc = get(client, iid)
    assert "incident_closed" not in r and inc["status"] != "zakonczone"        # 1 z 2: zgłoszenie zostaje otwarte
    assert r["next"] or any("Zakończyło 1 z 2" in s["note"] for s in inc["suggestions"])


def test_koniec_closes_only_after_enough_volunteers_finished(empty_db):
    from backend.tests.test_repo import _inc, _vol
    from backend.app import repo
    iid = _inc(res=dict(priority="P3", scenario=1, volunteers_needed=2, skills_required=[]))
    a, b = _vol(1), _vol(2)
    repo.notify_volunteers(iid, [a, b], "agent")
    pa, pb = repo.get_volunteer(a)["phone"], repo.get_volunteer(b)["phone"]
    repo.handle_sms(pa, "TAK", "wolontariusz"); repo.handle_sms(pb, "TAK", "wolontariusz")
    assert "incident_closed" not in repo.handle_sms(pa, "KONIEC", "wolontariusz")      # drugi jeszcze pracuje
    assert repo.handle_sms(pb, "KONIEC", "wolontariusz")["incident_closed"] is True
    assert repo.get_incident(iid)["status"] == "zakonczone"


def test_single_volunteer_incident_still_closes_on_koniec(empty_db):
    from backend.tests.test_repo import _inc, _vol
    from backend.app import repo
    iid, v = _inc(), _vol(1)
    repo.fill_incident(iid)
    phone = repo.get_volunteer(v)["phone"]
    repo.handle_sms(phone, "TAK", "wolontariusz")
    assert repo.handle_sms(phone, "KONIEC", "wolontariusz")["incident_closed"] is True


def test_partial_koniec_with_no_candidates_leaves_suggestion(empty_db):
    from backend.tests.test_repo import _inc, _vol
    from backend.app import repo
    iid = _inc(res=dict(priority="P3", scenario=1, volunteers_needed=2, skills_required=[]))
    v = _vol(1)
    repo.notify_volunteers(iid, [v], "agent")
    phone = repo.get_volunteer(v)["phone"]
    repo.handle_sms(phone, "TAK", "wolontariusz")
    r = repo.handle_sms(phone, "KONIEC", "wolontariusz")
    inc = repo.get_incident(iid)
    assert r["next"] == [] and inc["status"] != "zakonczone"
    assert any("Zakończyło 1 z 2" in s["note"] for s in inc["suggestions"])


# ---------------------------------------------------------------- O1-O5
def test_o1_new_unknown_address_drops_old_ai_position(client):
    iid, _ = new_incident(client, "Długa 12", CLEANUP)
    assert get(client, iid)["lat"] == 52.2494
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Wilcza 7"}})
    inc = get(client, iid)
    assert inc["address"] == "Wilcza 7" and inc["lat"] is None and inc["lon"] is None       # nie zostają współrzędne Długiej
    assert "position_precision" not in inc["fields"]
    out = client.post(f"/incidents/{iid}/reevaluate").json()
    assert any("brak pozycji" in x for x in out["rules"]["reasons"]) and out["notified"] == []
    assert out["rules"]["eta"]["services"] is None and out["rules"]["eta"]["volunteer"] is None


def test_o1_operator_position_survives_unknown_address(client):
    iid = client.post("/ingest/transcript", json={"text": "x"}).json()["incident_id"]
    for f, val in (("lat", 52.3), ("lon", 21.1)):
        client.patch(f"/incidents/{iid}", json={"pole": f, "wartosc": val, "zrodlo": "operator", "wersja": get(client, iid)["version"]})
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Wilcza 7"}})
    assert (get(client, iid)["lat"], get(client, iid)["lon"]) == (52.3, 21.1)


def test_o1_known_address_after_unknown_restores_position(client):
    iid, _ = new_incident(client, "Wilcza 7", CLEANUP)
    assert get(client, iid)["lat"] is None
    client.post(f"/incidents/{iid}/evaluate", json={"fields": {"address": "Solec 18"}})
    assert get(client, iid)["lat"] == 52.2347


@pytest.mark.parametrize("text,precision", [
    ("Wał Miedzeszyński 401", "address"), ("Puławska 300", "address"), ("Grochowska 214", "address"),
    ("Al. Jerozolimskie 54", "address"), ("Aleje Jerozolimskie 54", "address"), ("Marszałkowska 14", "address"),
    ("Grochowska 120", "address"), ("Grochowska 150", "interpolated"), ("Puławska 200", "interpolated"),
    ("Wał Miedzeszyński 200", "interpolated"), ("Grochowska 900", "street")])
def test_o3_eval_addresses_and_interpolation(text, precision):
    hit = geocode.geocode(text)
    assert hit and hit["precision"] == precision


def test_o3_interpolation_lies_between_known_points():
    a, b, mid = (geocode.geocode(x) for x in ("Grochowska 114", "Grochowska 214", "Grochowska 164"))
    assert min(a["lon"], b["lon"]) < mid["lon"] < max(a["lon"], b["lon"])
    assert abs(mid["lon"] - (a["lon"] + b["lon"]) / 2) < 0.002


def test_o3_eval_address_is_far_from_street_center():
    """Bez numeru dawaliśmy środek ulicy: Wał Miedzeszyński 401 jest ~5 km dalej, więc ETA różniło się o ponad 10 min."""
    from backend.app.repo import distance_km
    exact, center = geocode.geocode("Wał Miedzeszyński 401"), geocode.geocode("Wał Miedzeszyński")
    assert distance_km(exact["lat"], exact["lon"], center["lat"], center["lon"]) * 60 / 40 > 5


def test_o4_approximate_position_is_marked(client):
    iid, out = new_incident(client, "Długa 99", CLEANUP)                                      # tylko środek ulicy
    inc = get(client, iid)
    assert inc["fields"]["position_precision"]["value"] == "street"
    assert out["rules"]["eta"]["position_precision"] == "street"
    assert any("pozycja przybliżona" in x for x in inc["evaluation"]["reasons"])
    iid2, out2 = new_incident(client, "Długa 12", CLEANUP)                                    # dokładny adres: bez ostrzeżenia
    assert not any("przybliżona" in x for x in get(client, iid2)["evaluation"]["reasons"])
    assert out2["rules"]["eta"]["position_precision"] == "address"
    iid3, _ = new_incident(client, "Grochowska 150", CLEANUP)
    assert any("interpolowany" in x for x in get(client, iid3)["evaluation"]["reasons"])


def test_o2_busy_simulation_unit_can_be_queued(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    client.post("/simulation/load", json={"action": "increase", "type": "karetka", "busy_min": 25})
    units = [u for u in client.get("/resources").json()["units"] if u["type"] == "karetka" and u["status"] == "wyslana" and u["incident_id"] is None]
    assert units                                                                              # zajęte tylko w symulacji
    r = client.post(f"/incidents/{iid}/dispatch", json={"unit_ids": [units[0]["id"]], "approved_by": "operator:ala"})
    assert r.status_code == 200, r.text
    u = next(x for x in client.get("/resources").json()["units"] if x["id"] == units[0]["id"])
    assert u["incident_id"] == iid
    assert get(client, iid)["units_approved"] in (1, True)


def test_o2_unit_really_assigned_elsewhere_is_still_rejected(client):
    a, _ = new_incident(client, "Długa 12", MEDICAL)
    b, _ = new_incident(client, "Solec 18", MEDICAL)
    uid = next(u["id"] for u in client.get("/resources").json()["units"] if u["type"] == "karetka" and u["status"] == "wolna")
    assert client.post(f"/incidents/{a}/dispatch", json={"unit_ids": [uid], "approved_by": "operator:ala"}).status_code == 200
    assert client.post(f"/incidents/{b}/dispatch", json={"unit_ids": [uid], "approved_by": "operator:ala"}).status_code == 422


def test_o2_dispatch_still_needs_approval(client):
    iid, _ = new_incident(client, "Długa 12", MEDICAL)
    client.post("/simulation/load", json={"action": "increase", "type": "karetka", "busy_min": 25})
    uid = next(u["id"] for u in client.get("/resources").json()["units"] if u["type"] == "karetka")
    assert client.post(f"/incidents/{iid}/dispatch", json={"unit_ids": [uid]}).status_code == 403


def test_o5_reason_when_no_volunteer_available():
    from backend.app import rules
    lab = {k: {"value": v, "confidence": 0.9} for k, v in MEDICAL.items()}
    out = rules.evaluate(lab, eta={"services_min": 28, "volunteer_min": None})
    assert out["scenario"] == 4 and any("scenariusz 2 odpada: brak wolnego wolontariusza" in r for r in out["reasons"])
    slow = rules.evaluate(lab, eta={"services_min": 28, "volunteer_min": 40})
    assert any("nie dotrze przed służbami" in r for r in slow["reasons"])
    fast = rules.evaluate(lab, eta={"services_min": 28, "volunteer_min": 6})
    assert fast["scenario"] == 2 and not any("odpada" in r for r in fast["reasons"])
    ok = rules.evaluate(lab, eta={"services_min": 3, "volunteer_min": None})                  # brak luki: nie ma czego tłumaczyć
    assert not any("odpada" in r for r in ok["reasons"])
