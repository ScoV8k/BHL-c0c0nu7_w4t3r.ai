"""Silnik reguł: sceny demo z dokumentacji + nowe osie etykiet + walidacja konfiguracji."""
import copy
import pytest
from backend.app import rules, repo


def L(**kw):
    """L(zagrozenie_zycia="tak", conf=0.9) -> etykiety z pewnością."""
    conf = kw.pop("conf", 0.9)
    return {k: {"value": v, "confidence": conf} for k, v in kw.items()}


def test_axes_single_source_of_truth():
    assert repo.LABEL_AXES == list(rules.load_axes())
    for new in ("kategoria_krytyczna", "uwiezieni", "zagrozenie_narasta", "osoby_wrazliwe",
                "zagrozenie_dodatkowe", "utrudniony_dojazd", "adres_niepewny", "potrzebny_sprzet"):
        assert new in repo.LABEL_AXES


def test_config_loads_and_validates():
    rules.load_rules()


def test_scene_a_cleanup_after_flood_volunteers_only():
    r = rules.evaluate(L(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", czas_krytyczny="nie",
                         bezpieczne_dla_wolontariusza="tak", potrzebne_rece="mało", poszkodowani="1"))
    assert (r["scenario"], r["units_needed"], r["volunteers_needed"]) == (1, 0, 2)
    assert r["priority"] in ("P3", "P4") and "sprzatanie" in r["skills_required"]


def test_scene_b_collapse_fast_ambulance_services_only():
    labels = L(rodzaj_zdarzenia="medyczne", zagrozenie_zycia=True, czas_krytyczny=True, poszkodowani="1",
               bezpieczne_dla_wolontariusza=True, kategoria_krytyczna="zawal_zaslabniecie")
    r = rules.evaluate(labels, eta={"services_min": 8, "volunteer_min": 6})
    assert r["priority"] == "P1" and r["scenario"] == 4 and r["units_needed"] == 1
    assert r["gap"]["gap_min"] < 0 and r["skills_required"] == []


def test_scene_c_gap_opens_bridge_with_first_aid_volunteer():
    labels = L(rodzaj_zdarzenia="medyczne", zagrozenie_zycia=True, czas_krytyczny=True, poszkodowani="1",
               bezpieczne_dla_wolontariusza=True, kategoria_krytyczna="zawal_zaslabniecie")
    r = rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 6})
    assert r["scenario"] == 2 and r["gap"] == {"eta_min": 28, "window_min": 10, "gap_min": 18}
    assert r["skills_required"] == ["pierwsza_pomoc"] and r["units_needed"] >= 1
    assert any("ETA służb 28 min > okno 10 min" in x for x in r["reasons"])


def test_no_bridge_when_volunteer_slower_than_services():
    labels = L(rodzaj_zdarzenia="medyczne", zagrozenie_zycia="tak", czas_krytyczny="tak",
               bezpieczne_dla_wolontariusza="tak", kategoria_krytyczna="zawal_zaslabniecie")
    assert rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 40})["scenario"] == 4


def test_low_confidence_is_conservative_and_flagged():
    labels = L(rodzaj_zdarzenia="wypadek", czas_krytyczny="nie")
    labels["zagrozenie_zycia"] = {"value": "nie", "confidence": 0.55}
    r = rules.evaluate(labels)
    assert r["priority"] == "P1" and r["review"] == ["zagrozenie_zycia"]      # liczone jak "tak"
    assert any("do sprawdzenia: zagrozenie_zycia" in x for x in r["reasons"])


def test_priority_never_drops_automatically():
    labels = L(rodzaj_zdarzenia="pomoc_codzienna", zagrozenie_zycia="nie")
    assert rules.evaluate(labels)["priority"] in ("P3", "P4")
    assert rules.evaluate(labels, current_priority="P1")["priority"] == "P1"


def test_new_axes_raise_priority():
    base = L(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", czas_krytyczny="nie",
             bezpieczne_dla_wolontariusza="tak", poszkodowani="2-5")
    p0 = rules.evaluate(base)["priority"]
    trapped = {**base, **L(uwiezieni="tak", zagrozenie_narasta="tak", osoby_wrazliwe="dziecko")}
    r = rules.evaluate(trapped)
    assert r["priority"] == "P2" or r["priority"] == "P1"
    assert PRI.index(r["priority"]) < PRI.index(p0)
    assert r["scenario"] == 4 and r["units_by_type"].get("straz") == 1        # odcięci: służby, strażacy


PRI = rules.PRIORITIES


@pytest.mark.parametrize("axis,value", [("zagrozenie_dodatkowe", "prad"), ("adres_niepewny", "tak"),
                                        ("potrzebny_sprzet", "lodz")])
def test_volunteer_blockers_force_services_only(axis, value):
    labels = L(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", bezpieczne_dla_wolontariusza="tak",
               potrzebne_rece="mało", **{axis: value})
    r = rules.evaluate(labels)
    assert r["scenario"] == 4 and r["volunteers_needed"] == 0 and r["skills_required"] == []


def test_many_volunteers_scenario_search():
    r = rules.evaluate(L(rodzaj_zdarzenia="zaginiecie", zagrozenie_zycia="nie", bezpieczne_dla_wolontariusza="tak",
                         potrzebne_rece="dużo"))
    assert r["scenario"] == 3 and r["volunteers_needed"] == 5 and r["skills_required"] == ["poszukiwania"]


def test_eta_simulation_uses_speed_and_blocked_roads_multiplier():
    assert rules.estimate_eta("sluzby", 10) == 15.0                                   # 10 km / 40 km/h
    assert rules.estimate_eta("sluzby", 10, L(utrudniony_dojazd="tak"), wait_min=5) == 27.5   # 5 + 15 * 1.5


def test_engine_output_is_accepted_by_repo_evaluate(empty_db):
    labels = L(rodzaj_zdarzenia="medyczne", zagrozenie_zycia="tak", czas_krytyczny="tak", poszkodowani="1",
               bezpieczne_dla_wolontariusza="tak", kategoria_krytyczna="zawal_zaslabniecie",
               uwiezieni="nie", osoby_wrazliwe="senior")
    result = rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 6})
    iid = repo.create_incident()
    repo.evaluate_incident(iid, "Senior zasłabł.", None, labels, result)
    inc = repo.get_incident(iid)
    assert inc["fields"]["priority"]["value"] == "P1" and inc["fields"]["scenario"]["value"] == 2
    assert inc["labels"]["kategoria_krytyczna"]["value"] == "zawal_zaslabniecie"
    assert inc["evaluation"]["gap"]["gap_min"] == 18


def test_bad_config_fails_fast():
    cfg = copy.deepcopy(rules.load_rules())
    cfg["punkty"].append({"id": "x", "jesli": {"uwiezieni": "moze"}, "pkt": 1})
    with pytest.raises(rules.ConfigError):
        rules._validate(cfg, rules.load_axes())
    cfg = copy.deepcopy(rules.load_rules())
    cfg["reguly_twarde"].append({"id": "y", "jesli": {"nie_ma_takiej": "tak"}, "priorytet_min": "P1"})
    with pytest.raises(rules.ConfigError):
        rules._validate(cfg, rules.load_axes())
