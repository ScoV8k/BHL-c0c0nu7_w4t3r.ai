"""Podstawowe zapytania i reguły warstwy repo (zgodne z dokumentacją architektury)."""
import pytest
from backend.app import repo, db

LAT, LON = 52.2297, 21.0122


def _inc(**kw):
    """Zgłoszenie z lokalizacją, ocenione wynikiem silnika (domyślnie scenariusz 1, 1 wolontariusz)."""
    res = kw.pop("res", dict(priority="P3", scenario=1, volunteers_needed=1, skills_required=[]))
    iid = repo.create_incident(lat=kw.pop("lat", LAT), lon=kw.pop("lon", LON), short="test", address="Testowa 1", **kw)
    repo.add_chunk(iid, "tekst rozmowy")
    if res:
        repo.evaluate_incident(iid, "streszczenie", None, None, res)
    return iid


def _vol(n, lat=LAT, lon=LON, skills=("cleanup",), trust=1, active=True, **kw):
    vid = repo.register_volunteer(f"+4850{n:07d}")
    repo.update_volunteer_profile(vid, lat=lat, lon=lon, labels=list(skills), trust_level=trust, **kw)
    repo.record_consent(vid)
    if active:
        repo.activate_volunteer(vid)
    return vid


def _unit(typ="karetka", n=1):
    with db.conn() as c:
        return c.execute("INSERT INTO units(callsign,type) VALUES(?,?)", (f"{typ}-{n}", typ)).lastrowid


# ---- transkrypcja i wejście LLM
def test_chunks_numbered_and_transcript_joined(empty_db):
    r = repo.ingest_transcript("pierwszy")
    iid = r["incident_id"]
    assert r["created"] and r["seq"] == 1
    assert repo.ingest_transcript("drugi", iid)["seq"] == 2
    assert repo.get_transcript(iid) == "pierwszy drugi"
    repo.add_chunk(iid, "poprawiony", seq=1)                   # ten sam seq zastępuje
    assert repo.get_transcript(iid) == "poprawiony drugi"


def test_llm_input_shape(empty_db):
    iid = repo.ingest_transcript("Woda w piwnicy.", source="sms", reporter_phone="+48600")["incident_id"]
    repo.add_chunk(iid, "Solec 18.")
    assert repo.get_llm_input(iid) == {"incident_id": iid, "source": "sms",
                                       "transcript": "Woda w piwnicy. Solec 18.", "chunks": 2}


def test_empty_chunk_and_unknown_incident(empty_db):
    iid = repo.create_incident()
    with pytest.raises(repo.RuleViolation):
        repo.add_chunk(iid, "  ")
    with pytest.raises(repo.NotFound):
        repo.add_chunk(999, "x")


# ---- evaluate, pola ze źródłem, wersja
def test_evaluate_sets_fields_labels_evaluation_and_status(empty_db):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, "Senior zasłabł.", {"address": "Długa 12", "victims": "1"},
                           {"event_type": {"value": "medical", "confidence": 0.91},
                            "life_danger": {"value": True, "confidence": 0.5}},
                           dict(priority="P1", scenario=2, reasons=["life_danger"],
                                gap=dict(unit="karetka", eta_min=28, window_min=10), skills_required=["first_aid"]))
    inc = repo.get_incident(iid)
    assert inc["status"] == "ocenione" and inc["summary"] == "Senior zasłabł."
    assert inc["address"] == "Długa 12" and inc["victims"] == "1"
    assert inc["fields"]["priority"]["value"] == "P1" and inc["fields"]["priority"]["source"] == "ai"
    assert inc["fields"]["kind"]["value"] == "medical" and inc["fields"]["scenario"]["value"] == 2
    assert inc["labels"]["life_danger"]["review"] is True          # pewność < 0,6 => do sprawdzenia
    assert inc["labels"]["event_type"]["review"] is False
    assert inc["evaluation"]["gap"]["eta_min"] == 28 and inc["evaluation"]["skills_required"] == ["first_aid"]


def test_ai_never_overwrites_operator_field(empty_db):
    iid = _inc()
    v = repo.get_incident(iid)["version"]
    repo.update_field(iid, "kind", "accident", "operator", v, "operator:ala")
    repo.evaluate_incident(iid, labels={"event_type": {"value": "fire", "confidence": 0.9}})
    inc = repo.get_incident(iid)
    assert inc["fields"]["kind"]["value"] == "accident" and inc["fields"]["kind"]["author"] == "operator:ala"
    assert any(s["field"] == "kind" and s["value"] == "fire" for s in inc["suggestions"])


def test_priority_rises_automatically_but_falls_only_by_operator(empty_db):
    iid = _inc(res=dict(priority="P3", scenario=1))
    repo.evaluate_incident(iid, result=dict(priority="P1"))
    assert repo.get_incident(iid)["fields"]["priority"]["value"] == "P1"
    repo.evaluate_incident(iid, result=dict(priority="P4"))                   # AI chce obniżyć
    inc = repo.get_incident(iid)
    assert inc["fields"]["priority"]["value"] == "P1" and inc["suggestions"]
    repo.update_field(iid, "priority", "P4", "operator", inc["version"], "operator:ala")
    assert repo.get_incident(iid)["fields"]["priority"]["value"] == "P4"


def test_optimistic_lock(empty_db):
    iid = _inc()
    v = repo.get_incident(iid)["version"]
    out = repo.update_field(iid, "priority", "P2", "operator", v, "a")
    assert out["version"] == v + 1
    with pytest.raises(repo.Conflict):
        repo.update_field(iid, "priority", "P1", "operator", v, "b")          # nieaktualna wersja


def test_update_field_validation(empty_db):
    iid = _inc(); v = lambda: repo.get_incident(iid)["version"]
    for field, val in (("priority", "P9"), ("kind", "ufo"), ("scenario", 7), ("units_needed", -1)):
        with pytest.raises(repo.RuleViolation):
            repo.update_field(iid, field, val, "operator", v(), "a")
    with pytest.raises(repo.RuleViolation):
        repo.update_field(iid, "status", "zakonczone", "operator", v(), "a")  # status nie jest edytowalny wprost
    repo.update_field(iid, "address", "Nowa 5", "operator", v(), "a")
    assert repo.get_incident(iid)["address"] == "Nowa 5"


def test_operator_edits_label(empty_db):
    iid = _inc()
    repo.update_field(iid, "labels.safe_for_volunteers", False, "operator", repo.get_incident(iid)["version"], "a")
    lab = repo.get_incident(iid)["labels"]["safe_for_volunteers"]
    assert lab["value"] is False and lab["source"] == "operator" and lab["review"] is False


def test_list_sorted_by_priority_unrated_last(empty_db):
    a = _inc(res=dict(priority="P3", scenario=1)); b = _inc(res=dict(priority="P1", scenario=4)); n = _inc(res=None)
    assert [i["id"] for i in repo.list_incidents()] == [b, a, n]
    assert [i["id"] for i in repo.list_incidents(max_priority=1)] == [b]
    assert [i["id"] for i in repo.list_incidents(status="nowe")] == [n]


def test_cancel_keeps_row_and_needs_reason(empty_db):
    iid = _inc()
    with pytest.raises(repo.RuleViolation):
        repo.cancel_incident(iid, " ", "agent")
    repo.cancel_incident(iid, "duplikat", "agent")
    inc = repo.get_incident(iid)
    assert inc["status"] == "anulowane" and inc["cancel_reason"] == "duplikat"
    with pytest.raises(repo.RuleViolation):
        repo.add_chunk(iid, "po anulowaniu")


# ---- jednostki i zgody człowieka
def test_dispatch_requires_human_approval_and_counts(empty_db):
    iid = _inc(res=dict(priority="P1", scenario=4)); u1, u2 = _unit(n=1), _unit(n=2)
    with pytest.raises(repo.ApprovalRequired):
        repo.dispatch_units(iid, [u1], None, "agent")
    assert repo.unit_counts()["karetka"]["wolna"] == 2
    repo.dispatch_units(iid, [u1], "operator:ala", "agent")
    assert repo.unit_counts()["karetka"] == {"wolna": 1, "wyslana": 1}
    inc = repo.get_incident(iid)
    assert inc["status"] == "przydzielone" and inc["units_approved"] == 1 and [u["id"] for u in inc["units"]] == [u1]
    with pytest.raises(repo.RuleViolation):                                   # zajęta jednostka
        repo.dispatch_units(iid, [u1], "operator:ala", "agent")


def test_edit_dispatch_rules(empty_db):
    iid, u = _inc(), _unit()
    with pytest.raises(repo.ApprovalRequired):
        repo.edit_dispatch(u, "agent", status="wyslana", incident_id=iid)
    repo.edit_dispatch(u, "operator:ala", status="wyslana", incident_id=iid, approved_by="operator:ala")
    repo.edit_dispatch(u, "symulacja", status="na_miejscu")                   # sam postęp bez zgody
    assert repo.list_units(status="na_miejscu")[0]["incident_id"] == iid
    repo.edit_dispatch(u, "symulacja", status="wolna")
    assert repo.list_units()[0]["incident_id"] is None


def test_close_with_services_needs_human(empty_db):
    iid, u = _inc(res=dict(priority="P1", scenario=4)), _unit()
    repo.dispatch_units(iid, [u], "operator:ala", "agent")
    with pytest.raises(repo.ApprovalRequired):
        repo.close_incident(iid, "agent")
    repo.close_incident(iid, "agent", approved_by="operator:ala")
    assert repo.get_incident(iid)["status"] == "zakonczone"
    assert repo.list_units()[0]["status"] == "powrot" and repo.list_units()[0]["incident_id"] is None
    only_vol = _inc()
    with pytest.raises(repo.ApprovalRequired):
        repo.close_incident(only_vol, "agent")                                # zamknięcie zawsze ze zgodą człowieka
    assert repo.close_incident(only_vol, "agent", approved_by="operator:ala") is True


# ---- wolontariusze
def test_volunteer_lifecycle_requires_consent(empty_db):
    vid = repo.register_volunteer("+48500")
    assert repo.get_volunteer(vid)["status"] == "oczekuje"
    repo.update_volunteer_profile(vid, lat=LAT, lon=LON, labels=["first_aid"])
    with pytest.raises(repo.RuleViolation):
        repo.activate_volunteer(vid)                                          # brak zgody
    repo.record_consent(vid); repo.activate_volunteer(vid)
    assert repo.get_volunteer(vid)["status"] == "aktywny"
    with pytest.raises(repo.RuleViolation):
        repo.update_volunteer_profile(vid, labels=["latanie"])
    with pytest.raises(repo.RuleViolation):
        repo.update_volunteer_profile(vid, status="aktywny")                  # pole spoza białej listy


def test_find_volunteers_hard_filter_and_ranking(empty_db):
    near = _vol(1, lat=LAT + 0.005, skills=("first_aid",), trust=1)
    far = _vol(2, lat=LAT + 0.03, skills=("first_aid",), trust=3)        # ~3,3 km
    trusted_near = _vol(3, lat=LAT + 0.005, skills=("first_aid", "car"), trust=3)
    _vol(4, skills=("cleanup",))                                           # brak umiejętności
    _vol(5, lat=LAT + 0.5, skills=("first_aid",))                        # poza zasięgiem
    _vol(6, skills=("first_aid",), active=False)                         # nieaktywny
    _vol(7, skills=("first_aid",), available=0)                          # niedostępny
    res = repo.find_volunteers(LAT, LON, ["first_aid"])
    assert [v["id"] for v in res] == [trusted_near, near, far][:len(res)] and {v["id"] for v in res} == {near, far, trusted_near}
    assert res[0]["id"] == trusted_near and all("score" in v and "distance_km" in v for v in res)
    assert [v["id"] for v in repo.find_volunteers(LAT, LON, ["first_aid"], limit=1)] == [trusted_near]
    assert len(repo.find_volunteers(LAT, LON, ["search"], strict_skills=False)) > 0


def test_volunteer_with_task_excluded(empty_db):
    iid = _inc(); v = _vol(1)
    repo.notify_volunteers(iid, [v], "agent")
    assert repo.find_volunteers(LAT, LON) == []                               # ma już zadanie


# ---- scenariusze i cykl SMS
def test_notify_blocked_when_scenario_4_paused_or_unset(empty_db):
    v = _vol(1)
    for res in (dict(priority="P1", scenario=4), None):
        with pytest.raises(repo.RuleViolation):
            repo.notify_volunteers(_inc(res=res), [v], "agent")
    iid = _inc()
    repo.set_volunteers_paused(iid, True, "operator:ala")
    with pytest.raises(repo.RuleViolation):
        repo.notify_volunteers(iid, [v], "agent")
    repo.set_volunteers_paused(iid, False, "operator:ala")
    assert repo.notify_volunteers(iid, [v], "agent") == [v]


def test_notify_requires_consent_and_active(empty_db):
    iid = _inc(); v = _vol(1, active=False)
    with pytest.raises(repo.RuleViolation):
        repo.notify_volunteers(iid, [v], "agent")


def test_full_sms_flow_closes_volunteer_only_incident(empty_db):
    iid = _inc(); v = _vol(1)
    assert repo.fill_incident(iid) == [v]
    phone = repo.get_volunteer(v)["phone"]
    assert "Zadanie" in repo.list_sms(phone=phone)[0]["body"]
    assert repo.handle_sms(phone, "tak", "wolontariusz")["state"] == "zgoda"
    assert repo.get_incident(iid)["status"] == "przydzielone"
    assert repo.handle_sms(phone, "KONIEC", "wolontariusz")["incident_closed"] is True   # KONIEC zamyka (scenariusz 1)
    inc = repo.get_incident(iid)
    assert inc["status"] == "zakonczone" and inc["assignments"][0]["status"] == "zakonczony"


def test_scenario_2_koniec_does_not_close(empty_db):
    iid = _inc(res=dict(priority="P1", scenario=2, volunteers_needed=1, skills_required=["first_aid"]))
    v = _vol(1, skills=("first_aid",)); phone = repo.get_volunteer(v)["phone"]
    repo.fill_incident(iid)
    repo.handle_sms(phone, "TAK", "wolontariusz")
    repo.start_assignment(repo.list_assignments(incident_id=iid)[0]["id"])
    assert repo.get_incident(iid)["status"] == "w_toku"
    assert "incident_closed" not in repo.handle_sms(phone, "KONIEC", "wolontariusz")
    assert repo.get_incident(iid)["status"] != "zakonczone"                   # ze służbami zamyka człowiek


def test_nie_moves_to_next_candidate(empty_db):
    iid = _inc(); a, b = _vol(1), _vol(2, lat=LAT + 0.01)
    assert repo.fill_incident(iid) == [a]
    out = repo.handle_sms(repo.get_volunteer(a)["phone"], "NIE", "wolontariusz")
    assert out["state"] == "odmowa" and out["next"] == [b]


def test_expire_unanswered_after_3_minutes_then_next(empty_db):
    iid = _inc(); a, b = _vol(1), _vol(2, lat=LAT + 0.01)
    repo.fill_incident(iid)
    assert repo.expire_unanswered(now="2000-01-01 00:00:00") == []
    assert repo.expire_unanswered(now="2999-01-01 00:00:00") == [iid]
    by_v = {x["volunteer_id"]: x["status"] for x in repo.list_assignments(incident_id=iid)}
    assert by_v == {a: "brak_odpowiedzi", b: "powiadomiony"}


def test_enough_accepted_cancels_the_rest(empty_db):
    iid = _inc(res=dict(priority="P3", scenario=3, volunteers_needed=2, skills_required=[]))
    vs = [_vol(i, lat=LAT + i * 0.001) for i in range(1, 4)]
    repo.notify_volunteers(iid, vs, "agent")                                  # 3 powiadomionych na 2 miejsca
    for v in vs[:2]:
        repo.handle_sms(repo.get_volunteer(v)["phone"], "TAK", "wolontariusz")
    st = {a["volunteer_id"]: a["status"] for a in repo.list_assignments(incident_id=iid)}
    assert st == {vs[0]: "zgoda", vs[1]: "zgoda", vs[2]: "przerwany"}
    assert "obsadzone" in repo.list_sms(phone=repo.get_volunteer(vs[2])["phone"])[0]["body"]
    assert repo.get_incident(iid)["status"] == "przydzielone"


def test_problem_returns_incident_to_operator(empty_db):
    iid = _inc(); v = _vol(1); phone = repo.get_volunteer(v)["phone"]
    repo.fill_incident(iid); repo.handle_sms(phone, "TAK", "wolontariusz")
    out = repo.handle_sms(phone, "PROBLEM", "wolontariusz")
    inc = repo.get_incident(iid)
    assert out["escalated"] and inc["status"] == "ocenione" and inc["volunteers_paused"] == 1
    assert any("PROBLEM" in s["note"] for s in inc["suggestions"])


def test_stop_deactivates_and_aborts(empty_db):
    iid = _inc(); v = _vol(1); phone = repo.get_volunteer(v)["phone"]
    repo.fill_incident(iid)
    assert repo.handle_sms(phone, "STOP", "wolontariusz")["volunteer_status"] == "nieaktywny"
    assert repo.get_volunteer(v)["status"] == "nieaktywny"
    assert repo.list_assignments(incident_id=iid)[0]["status"] == "przerwany"
    assert repo.find_volunteers(LAT, LON) == []


def test_unknown_phone_and_volunteer_channel_never_create_incidents(empty_db):
    assert repo.handle_sms("+48000", "TAK", "wolontariusz") == {"changed": False}
    assert repo.handle_sms("+48000", "pożar na Długiej!", "wolontariusz") == {"changed": False}
    assert repo.list_incidents() == []
    out = repo.handle_sms("+48000", "START", "wolontariusz")                  # START zakłada tylko profil
    assert out["volunteer_status"] == "oczekuje" and repo.list_incidents() == []


def test_citizen_sms_creates_incident(empty_db):
    out = repo.handle_sms("+48600", "Woda w piwnicy, Okopowa 3", "obywatel")
    inc = repo.get_incident(out["incident_id"])
    assert inc["source"] == "sms" and inc["status"] == "nowe" and inc["reporter_phone"] == "+48600"
    assert inc["transcript"] == ["Woda w piwnicy, Okopowa 3"]
    with pytest.raises(repo.RuleViolation):
        repo.handle_sms("+48600", "x", "faks")


# ---- audyt
def test_every_write_is_audited(empty_db):
    iid = _inc()
    repo.update_field(iid, "priority", "P2", "operator", repo.get_incident(iid)["version"], "operator:ala")
    actions = [a["action"] for a in repo.list_audit()]
    assert {"create_incident", "add_chunk", "evaluate_incident", "update_incident_field"} <= set(actions)
    last = repo.list_audit(action="update_incident_field")[0]
    assert last["actor"] == "operator:ala" and last["args"]["field"] == "priority"
    assert repo.list_audit(since_id=last["id"]) == []


def test_victims_accepts_zero_but_null_means_unknown(empty_db):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, fields={"victims": "0"})
    assert repo.get_incident(iid)["victims"] == "0"                           # brak poszkodowanych
    v = repo.get_incident(iid)["version"]
    repo.update_field(iid, "victims", None, "operator", v, "a")               # nie wiadomo
    assert repo.get_incident(iid)["victims"] is None
    for bad in ("7", 0, "10+"):
        with pytest.raises(repo.RuleViolation):
            repo.update_field(iid, "victims", bad, "operator", repo.get_incident(iid)["version"], "a")


# ---- SMS zadania zależny od rodzaju zdarzenia
def _sms_for(kind=None, summary=None, **plain):
    iid = repo.create_incident(**plain)
    if kind or summary:
        labels = {"event_type": {"value": kind, "confidence": 0.9}} if kind else None
        repo.evaluate_incident(iid, summary, None, labels)
    with db.conn() as c:
        return repo._task_sms(repo._raw_incident(c, iid))


def test_task_sms_warning_depends_on_kind(empty_db):
    med = _sms_for("medical", short="Zasłabnięcie", address="Długa 12")
    flood = _sms_for("aftermath_of_natural_disaster", short="Zalana piwnica", address="Okopowa 3")
    other = _sms_for("daily_help", short="Brak wody pitnej")
    assert "wody" not in med and "przy poszkodowanym" in med
    assert "wody powyżej kolan" in flood
    assert "kolan" not in other and other.endswith("lub NIE.")
    assert "kolan" not in _sms_for(None, short="Coś")                  # bez rodzaju: brak ostrzeżenia


def test_task_sms_title_falls_back_short_summary_kind_name(empty_db):
    assert "Zadanie: Zalana piwnica." in _sms_for("aftermath_of_natural_disaster", short="Zalana piwnica")
    assert "Zadanie: Senior zasłabł." in _sms_for("medical", summary="Senior zasłabł.")
    assert "Zadanie: pomoc medyczna." in _sms_for("medical")
    assert "Zadanie: pomoc." in _sms_for(None)


# ---- komendy SMS odporne na interpunkcję
@pytest.mark.parametrize("text", ["Tak, jadę", "tak.", "TAK!", "  ...tak", "Tak - już jadę"])
def test_sms_command_ignores_punctuation(empty_db, text):
    iid = _inc(); v = _vol(1); repo.fill_incident(iid)
    phone = repo.get_volunteer(v)["phone"]
    assert repo.handle_sms(phone, text, "wolontariusz")["state"] == "zgoda"
    assert repo.list_assignments(incident_id=iid)[0]["status"] == "zgoda"


def test_unintelligible_sms_gets_one_help_reply(empty_db):
    iid = _inc(); v = _vol(1); repo.fill_incident(iid)
    phone = repo.get_volunteer(v)["phone"]
    before = [m for m in repo.list_sms(phone=phone) if m["direction"] == "out"]
    assert repo.handle_sms(phone, "co?", "wolontariusz")["changed"] is False
    out = [m for m in repo.list_sms(phone=phone) if m["direction"] == "out"]
    assert len(out) == len(before) + 1 and out[0]["body"].startswith("Nie rozumiem. Odpisz TAK, NIE, KONIEC, PROBLEM lub STOP")
    assert repo.list_assignments(incident_id=iid)[0]["status"] == "powiadomiony"        # nic się nie zmieniło


def test_empty_or_symbol_only_sms_from_volunteer_gets_help(empty_db):
    v = _vol(1); phone = repo.get_volunteer(v)["phone"]
    for text in ("", "???", "123"):
        assert repo.handle_sms(phone, text, "wolontariusz")["changed"] is False
    assert len([m for m in repo.list_sms(phone=phone) if m["direction"] == "out"]) == 3


def test_unknown_number_still_gets_no_reply(empty_db):
    assert repo.handle_sms("+48999", "co?", "wolontariusz") == {"changed": False}
    assert [m for m in repo.list_sms(phone="+48999") if m["direction"] == "out"] == []


# ---- zamknięcie zgłoszenia zawsze ze zgodą człowieka
def test_close_always_needs_human_approval(empty_db):
    no_scenario = repo.create_incident()
    with pytest.raises(repo.ApprovalRequired):
        repo.close_incident(no_scenario, "agent")
    assert repo.close_incident(no_scenario, "agent", approved_by="operator:ala") is True


def test_volunteer_sms_exception_is_only_for_scenarios_1_and_3(empty_db):
    s4 = _inc(res=dict(priority="P2", scenario=4))
    with pytest.raises(repo.ApprovalRequired):
        repo.close_incident(s4, "volunteer:1", by_volunteer_sms=True)
    s3 = _inc(res=dict(priority="P3", scenario=3, volunteers_needed=5))
    assert repo.close_incident(s3, "volunteer:1", by_volunteer_sms=True) is True


def test_koniec_with_attached_unit_does_not_close_and_does_not_roll_back_sms(empty_db):
    iid = _inc(); v = _vol(1); u = _unit()
    repo.fill_incident(iid)
    phone = repo.get_volunteer(v)["phone"]
    repo.handle_sms(phone, "TAK", "wolontariusz")
    repo.dispatch_units(iid, [u], "operator:ala", "operator:ala")                # operator dopisał jednostkę
    res = repo.handle_sms(phone, "KONIEC", "wolontariusz")
    assert res["state"] == "zakonczony" and "incident_closed" not in res
    inc = repo.get_incident(iid)
    assert inc["status"] != "zakonczone" and any(s["field"] == "status" for s in inc["suggestions"])
    assert inc["assignments"][0]["status"] == "zakonczony"                       # SMS nie został cofnięty
    assert repo.list_sms(phone=phone)[0]["body"] == "Dziękujemy! Zadanie zamknięte."
    repo.close_incident(iid, "operator:ala", approved_by="operator:ala")         # operator zamyka sam
    assert repo.get_incident(iid)["status"] == "zakonczone"


# ---- AI poprawia własne dane, ale nie dane operatora
def test_ai_overwrites_its_own_address_and_victims(empty_db):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, None, {"address": "Długa 12", "victims": "1"})
    repo.evaluate_incident(iid, None, {"address": "Długa 14", "victims": "2-5"})
    inc = repo.get_incident(iid)
    assert (inc["address"], inc["victims"]) == ("Długa 14", "2-5") and inc["suggestions"] == []
    assert inc["fields"]["address"]["source"] == "ai" and inc["fields"]["address"]["value"] == "Długa 14"


def test_ai_does_not_overwrite_operator_address(empty_db):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, None, {"address": "Długa 12"})
    repo.update_field(iid, "address", "Długa 21", "operator", repo.get_incident(iid)["version"], "operator:ala")
    repo.evaluate_incident(iid, None, {"address": "Długa 12a"})
    inc = repo.get_incident(iid)
    assert inc["address"] == "Długa 21" and inc["fields"]["address"]["source"] == "operator"
    assert [s["field"] for s in inc["suggestions"]] == ["address"] and inc["suggestions"][0]["value"] == "Długa 12a"


def test_address_with_unknown_source_is_protected(empty_db):
    iid = repo.create_incident(address="Solec 18")                              # np. seed: brak źródła w fields
    repo.evaluate_incident(iid, None, {"address": "Solec 81"})
    inc = repo.get_incident(iid)
    assert inc["address"] == "Solec 18" and len(inc["suggestions"]) == 1


def test_same_ai_value_creates_no_suggestion_and_victims_validated(empty_db):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, None, {"address": "Długa 12"})
    repo.evaluate_incident(iid, None, {"address": "Długa 12"})
    assert repo.get_incident(iid)["suggestions"] == []
    with pytest.raises(repo.RuleViolation):
        repo.evaluate_incident(iid, None, {"victims": "high"})


# ---- walidacja profilu wolontariusza
@pytest.mark.parametrize("field,bad", [("max_distance_km", 0), ("max_distance_km", -3), ("max_distance_km", 101),
                                       ("max_distance_km", "10"), ("max_distance_km", float("nan")), ("max_distance_km", True),
                                       ("lat", 91), ("lat", -90.5), ("lon", 181), ("lon", "x"), ("available", 2), ("available", 0.5)])
def test_volunteer_profile_rejects_bad_values(empty_db, field, bad):
    vid = repo.register_volunteer("+48500")
    with pytest.raises(repo.RuleViolation):
        repo.update_volunteer_profile(vid, **{field: bad})


def test_volunteer_profile_accepts_boundaries(empty_db):
    vid = repo.register_volunteer("+48500")
    repo.update_volunteer_profile(vid, max_distance_km=100, lat=-90, lon=180, available=0)
    v = repo.get_volunteer(vid)
    assert (v["max_distance_km"], v["lat"], v["lon"], v["available"]) == (100, -90, 180, 0)
    repo.update_volunteer_profile(vid, max_distance_km=0.1, available=True)


def test_rejected_profile_changes_nothing(empty_db):
    vid = repo.register_volunteer("+48500")
    repo.update_volunteer_profile(vid, lat=LAT, lon=LON)
    with pytest.raises(repo.RuleViolation):
        repo.update_volunteer_profile(vid, lat=LAT + 1, max_distance_km=0)
    assert repo.get_volunteer(vid)["lat"] == LAT


def test_find_volunteers_survives_zero_distance_in_db(empty_db):
    v = _vol(1)
    with db.conn() as c:
        c.execute("UPDATE volunteers SET max_distance_km=0 WHERE id=?", (v,))      # zła dana spoza API
    found = repo.find_volunteers(LAT, LON)                                          # nie rzuca ZeroDivisionError
    assert [f["id"] for f in found] == [v] and found[0]["distance_km"] == 0           # zasięg 0 traktowany jak 0,1 km
    assert repo.find_volunteers(LAT + 0.01, LON) == []                                # ~1,1 km: poza zasięgiem


# ---- granica pewności etykiety
@pytest.mark.parametrize("conf,review", [(0.59, True), (0.6, False), (0.0, True), (1.0, False)])
def test_label_confidence_boundary(empty_db, conf, review):
    iid = repo.create_incident()
    repo.evaluate_incident(iid, None, None, {"life_danger": {"value": True, "confidence": conf}})
    assert repo.get_incident(iid)["labels"]["life_danger"]["review"] is review


# ---- R2: PATCH ze źródłem ai nie nadpisuje zwykłych pól operatora
def _v(iid):
    return repo.get_incident(iid)["version"]


def test_patch_ai_does_not_overwrite_operator_address(empty_db):
    iid = repo.create_incident()
    repo.update_field(iid, "address", "Długa 21", "operator", _v(iid), "operator:ala")
    res = repo.update_field(iid, "address", "Długa 12", "ai", _v(iid), "agent")
    inc = repo.get_incident(iid)
    assert res["applied"] is False and res["suggestion"] is True
    assert inc["address"] == "Długa 21" and inc["suggestions"][0]["field"] == "address"


@pytest.mark.parametrize("field,op_value,ai_value", [("address", "A 1", "B 2"), ("victims", "1", "2-5"), ("lat", 52.1, 52.2),
                                                     ("lon", 21.1, 21.2), ("short", "ręczny tytuł", "tytuł AI"),
                                                     ("volunteers_needed", 3, 1)])
def test_every_plain_field_is_protected_from_ai_patch(empty_db, field, op_value, ai_value):
    iid = repo.create_incident()
    repo.update_field(iid, field, op_value, "operator", _v(iid), "operator:ala")
    assert repo.update_field(iid, field, ai_value, "ai", _v(iid), "agent")["suggestion"] is True
    assert repo.get_incident(iid)[field] == op_value
    repo.update_field(iid, field, ai_value, "operator", _v(iid), "operator:ala")      # operator może zmienić
    assert repo.get_incident(iid)[field] == ai_value


def test_ai_patch_may_fill_empty_and_correct_own_value(empty_db):
    iid = repo.create_incident()
    assert repo.update_field(iid, "address", "A 1", "ai", _v(iid), "agent")["applied"] is True
    assert repo.update_field(iid, "address", "A 2", "ai", _v(iid), "agent")["applied"] is True
    assert repo.get_incident(iid)["address"] == "A 2"
    assert repo.get_incident(iid)["suggestions"] == []


def test_ai_patch_cannot_overwrite_value_of_unknown_source(empty_db):
    iid = repo.create_incident(address="Solec 18", short="Odcięci")                  # wpisane przy tworzeniu
    assert repo.update_field(iid, "address", "Solec 81", "ai", _v(iid), "agent")["suggestion"] is True
    assert repo.get_incident(iid)["address"] == "Solec 18"


def test_engine_result_does_not_override_operator_volunteers_needed(empty_db):
    iid = repo.create_incident()
    repo.update_field(iid, "volunteers_needed", 4, "operator", _v(iid), "operator:ala")
    repo.evaluate_incident(iid, None, None, None, dict(priority="P3", scenario=1, volunteers_needed=1))
    inc = repo.get_incident(iid)
    assert inc["volunteers_needed"] == 4 and any(s["field"] == "volunteers_needed" for s in inc["suggestions"])


def test_plain_field_validation(empty_db):
    iid = repo.create_incident()
    for field, bad in (("volunteers_needed", -1), ("volunteers_needed", "3"), ("lat", 95), ("lon", "x"), ("victims", "dużo")):
        with pytest.raises(repo.RuleViolation):
            repo.update_field(iid, field, bad, "operator", _v(iid), "operator:ala")
    with pytest.raises(repo.RuleViolation):
        repo.update_field(iid, "address", "A 1", "ktos", _v(iid), "x")
