"""Podstawowe zapytania i reguły warstwy repo."""
import math
import pytest
from backend.app import repo, db

LAT, LON = 52.2297, 21.0122


def _incident(**kw):
    kw.setdefault("lat", LAT); kw.setdefault("lon", LON); kw.setdefault("hazard", "water")
    return repo.create_incident(priority=kw.pop("priority", 3), **kw)


# ---- rozmowy i zgłoszenia
def test_transcript_assembled_in_order(empty_db):
    cid = repo.create_call("+48111")
    repo.add_chunk(cid, 2, "drugi"); repo.add_chunk(cid, 1, "pierwszy")
    assert repo.get_transcript(cid) == "pierwszy drugi"


def test_call_summary_overwritten(empty_db):
    cid = repo.create_call()
    assert repo.get_call(cid)["summary"] is None
    repo.set_call_summary(cid, "woda w piwnicy"); repo.set_call_summary(cid, "woda w piwnicy, Solec 18")
    assert repo.get_call(cid)["summary"] == "woda w piwnicy, Solec 18"
    with pytest.raises(repo.NotFound):
        repo.set_call_summary(999, "x")


def test_chunk_unknown_call(empty_db):
    with pytest.raises(repo.NotFound):
        repo.add_chunk(99, 1, "x")


def test_create_and_get_report(empty_db):
    rid = repo.create_report("sms", reporter_phone="+48111", raw_text="woda", hazard="water", lat=LAT, lon=LON)
    r = repo.get_report(rid)
    assert r["source"] == "sms" and r["hazard"] == "water" and r["incident_id"] is None
    assert [x["id"] for x in repo.list_reports(unassigned=True)] == [rid]


def test_report_validation(empty_db):
    with pytest.raises(repo.RuleViolation):
        repo.create_report("fax")
    with pytest.raises(repo.RuleViolation):
        repo.create_report("sms", hazard="ufo")
    with pytest.raises(repo.RuleViolation):
        repo.create_report("sms", incident_id=1)   # pole spoza białej listy


def test_merge_and_unmerge(empty_db):
    iid, rid = _incident(), repo.create_report("call")
    repo.merge_report(rid, iid, 0.9, by="system")
    assert repo.get_report(rid)["incident_id"] == iid
    assert [r["id"] for r in repo.list_reports(incident_id=iid)] == [rid]
    repo.unmerge_report(rid)
    assert repo.get_report(rid)["incident_id"] is None


def test_duplicate_candidates_radius_and_hazard(empty_db):
    near = _incident(lat=LAT + 0.001)              # ~110 m
    _incident(lat=LAT + 0.01)                       # ~1,1 km, za daleko
    _incident(lat=LAT + 0.001, hazard="gas")        # inny typ
    found = repo.find_duplicate_candidates(LAT, LON, "water")
    assert [f["id"] for f in found] == [near]
    assert found[0]["distance_m"] < 300


def test_classification_roundtrip(empty_db):
    rid = repo.create_report("call")
    repo.save_classification(rid, model="m", q1_life_threat_now=0.8, q4_hazard="water",
                             missing_fields=["liczba osób"])
    cl = repo.get_classification(rid)
    assert cl["q1_life_threat_now"] == 0.8 and cl["missing_fields"] == ["liczba osób"]
    with pytest.raises(repo.RuleViolation):
        repo.save_classification(rid, q1_life_threat_now=1.5)


# ---- incydenty i reguły zgody
def test_get_incident_includes_reports(empty_db):
    iid = _incident(); rid = repo.create_report("call")
    repo.merge_report(rid, iid)
    assert [r["id"] for r in repo.get_incident(iid)["reports"]] == [rid]


def test_list_incidents_sorted_by_priority(empty_db):
    a, b = _incident(priority=3), _incident(priority=1)
    assert [i["id"] for i in repo.list_incidents()] == [b, a]
    assert [i["id"] for i in repo.list_incidents(max_priority=1)] == [b]


def test_raise_priority_is_immediate(empty_db):
    iid = _incident(priority=3)
    assert repo.set_priority(iid, 1, "tonie") == {"priority": 1}
    assert repo.get_incident(iid)["priority"] == 1


def test_lower_priority_needs_human(empty_db):
    iid = _incident(priority=1)
    res = repo.set_priority(iid, 3, "agent uważa, że drobiazg")
    assert repo.get_incident(iid)["priority"] == 1            # bez zmiany
    repo.decide_approval(res["pending_approval"], True, "dyzurny1")
    assert repo.get_incident(iid)["priority"] == 3


def test_rejected_approval_changes_nothing(empty_db):
    iid = _incident(priority=1)
    res = repo.set_priority(iid, 4)
    out = repo.decide_approval(res["pending_approval"], False, "dyzurny1")
    assert out == {"executed": False} and repo.get_incident(iid)["priority"] == 1
    with pytest.raises(repo.RuleViolation):                    # nie da się rozstrzygnąć dwa razy
        repo.decide_approval(res["pending_approval"], True, "dyzurny1")


def test_close_rules(empty_db):
    services = _incident(); vol = _incident()
    repo.decide_approval(repo.set_option(services, 1)["pending_approval"], True, "d")
    repo.decide_approval(repo.set_option(vol, 3)["pending_approval"], True, "d")
    # wolontariusz zamyka tylko sprawy opcji 3
    assert repo.request_close(vol, "volunteer:1") == {"closed": True}
    assert repo.get_incident(vol)["status"] == "done"
    res = repo.request_close(services, "volunteer:1")
    assert "pending_approval" in res and repo.get_incident(services)["status"] != "done"
    repo.decide_approval(res["pending_approval"], True, "dyzurny1")
    assert repo.get_incident(services)["status"] == "done"


def test_set_status_validation(empty_db):
    iid = _incident()
    repo.set_status(iid, "analysis")
    with pytest.raises(repo.RuleViolation):
        repo.set_status(iid, "done")


def test_not_found(empty_db):
    with pytest.raises(repo.NotFound):
        repo.get_incident(123)


# ---- jednostki
def test_dispatch_requires_approval_and_counts(seeded_db):
    iid = repo.list_incidents()[0]["id"]
    before = repo.unit_counts()["ambulance"]["free"]
    uid = repo.list_units(type="ambulance", status="free")[0]["id"]
    res = repo.request_dispatch(iid, uid)
    assert repo.unit_counts()["ambulance"]["free"] == before   # jeszcze nic się nie stało
    repo.decide_approval(res["pending_approval"], True, "dyzurny1")
    counts = repo.unit_counts()["ambulance"]
    assert counts["free"] == before - 1 and counts["dispatched"] == 1
    with pytest.raises(repo.RuleViolation):                    # zajęta jednostka
        repo.request_dispatch(iid, uid)
    repo.release_unit(uid)
    assert repo.unit_counts()["ambulance"]["free"] == before


# ---- wolontariusze i przydziały
def _vol(phone, lat=LAT, lon=LON, consent=True, **kw):
    return repo.register_volunteer(phone, lat=lat, lon=lon, consent=consent, skills=kw.pop("skills", ["car"]), **kw)


def test_register_volunteer(empty_db):
    vid = _vol("+481")
    assert repo.get_volunteer(phone="+481")["skills"] == ["car"]
    with pytest.raises(repo.RuleViolation):
        _vol("+481")
    assert repo.get_volunteer(vid)["status"] == "active"
    assert repo.get_volunteer(_vol("+482", consent=False))["status"] == "registered"


def test_nearby_volunteers_sorted_and_filtered(empty_db):
    far = _vol("+481", lat=LAT + 0.02); near = _vol("+482", lat=LAT + 0.001)
    _vol("+483", consent=False)                                # bez zgody pomijany
    assert [v["id"] for v in repo.nearby_volunteers(LAT, LON)] == [near, far]
    assert [v["id"] for v in repo.nearby_volunteers(LAT, LON, skill="boat")] == []


def test_send_volunteers_overbooks_and_sms_flow(empty_db):
    iid = _incident(volunteers_needed=2)
    vids = [_vol(f"+48{i}", lat=LAT + i * 0.001) for i in range(5)]
    res = repo.request_send_volunteers(iid)
    n = math.ceil(2 * repo.OVERBOOK)                           # liczba zaproszeń zależy od stałej OVERBOOK
    invited = repo.list_approvals()[0]["payload"]["volunteer_ids"]
    assert invited == vids[:n]                                 # najbliżsi najpierw
    repo.decide_approval(res["pending_approval"], True, "dyzurny1")
    assert [a["state"] for a in repo.list_assignments(incident_id=iid)] == ["sent"] * n
    assert repo.get_incident(iid)["status"] == "assigned"

    p = repo.get_volunteer(vids[0])["phone"]
    assert repo.handle_volunteer_sms(p, "tak")["state"] == "confirmed"
    assert repo.handle_volunteer_sms(p, "KONIEC")["changed"] is False   # nie wolno przeskoczyć stanu
    assert repo.handle_volunteer_sms(p, "JESTEM")["state"] == "in_progress"
    assert repo.get_incident(iid)["status"] == "in_progress"
    assert repo.handle_volunteer_sms(p, "KONIEC")["state"] == "done"
    p2 = repo.get_volunteer(vids[1])["phone"]
    assert repo.handle_volunteer_sms(p2, "NIE")["state"] == "unconfirmed"


def test_option_1_blocks_volunteers(empty_db):
    iid = _incident(volunteers_needed=1); _vol("+481")
    repo.decide_approval(repo.set_option(iid, 1)["pending_approval"], True, "d")
    with pytest.raises(repo.RuleViolation):
        repo.request_send_volunteers(iid)


def test_unknown_phone_changes_nothing(empty_db):
    before = repo.list_audit()
    assert repo.handle_volunteer_sms("+48000", "TAK") == {"changed": False}
    with db.conn() as c:
        assert c.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0   # kanał nie tworzy zgłoszeń
    assert len(repo.list_audit()) == len(before)


def test_stop_and_start(empty_db):
    vid = _vol("+481")
    assert repo.handle_volunteer_sms("+481", "STOP")["volunteer_status"] == "stopped"
    assert repo.nearby_volunteers(LAT, LON) == []
    assert repo.handle_volunteer_sms("+481", "START")["volunteer_status"] == "active"
    assert [v["id"] for v in repo.nearby_volunteers(LAT, LON)] == [vid]


def test_expire_unanswered(empty_db):
    iid = _incident(); vid = _vol("+481")
    repo.decide_approval(repo.request_send_volunteers(iid, [vid])["pending_approval"], True, "d")
    assert repo.expire_unanswered(now="2000-01-01 00:00:00") == []
    assert repo.expire_unanswered(now="2999-01-01 00:00:00") == [iid]
    assert repo.list_assignments(incident_id=iid)[0]["state"] == "unconfirmed"


# ---- audyt
def test_every_write_is_audited(empty_db):
    iid = _incident()
    repo.set_status(iid, "analysis", actor="dyzurny1")
    tools = [a["tool"] for a in repo.list_audit()]
    assert "create_incident" in tools and "set_status" in tools
    assert repo.list_audit(tool="set_status")[0]["actor"] == "dyzurny1"
