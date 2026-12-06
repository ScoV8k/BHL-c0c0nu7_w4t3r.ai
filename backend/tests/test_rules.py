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


# ================================================================ nagrania testowe R1-R8
BASE = dict(czas_krytyczny="nie", potrzebne_rece="mało", kategoria_krytyczna="brak", uwiezieni="nie",
            zagrozenie_narasta="nie", osoby_wrazliwe="brak", zagrozenie_dodatkowe="brak", utrudniony_dojazd="nie",
            adres_niepewny="nie", potrzebny_sprzet="brak")
ETA = {"services_min": 28, "volunteer_min": 6}

# (nazwa, etykiety, priorytet, scenariusz 1-4, typy jednostek, wolontariusze)
RECORDINGS = [
    ("R1 odcięci przez wodę, dziecko", dict(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", poszkodowani="2-5",
        bezpieczne_dla_wolontariusza="nie", uwiezieni="tak", zagrozenie_narasta="tak", osoby_wrazliwe="dziecko"),
        "P1", 4, {"straz": 1}, 0),
    ("R2 piwnica, senior, prąd", dict(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", poszkodowani="1",
        bezpieczne_dla_wolontariusza="tak", zagrozenie_narasta="tak", osoby_wrazliwe="niepelnosprawnosc_lub_choroba",
        zagrozenie_dodatkowe="prad"), "P2", 4, {}, 0),      # prąd blokuje wolontariuszy: decyzja zespołu (skrypt R2 chciał opcji ze służbami)
    ("R4 brak wody, niemowlę", dict(rodzaj_zdarzenia="pomoc_codzienna", zagrozenie_zycia="nie", poszkodowani="2-5",
        bezpieczne_dla_wolontariusza="tak", osoby_wrazliwe="dziecko"), "P3", 1, {}, 2),
    ("R5 auto w wodzie, adres niepewny", dict(rodzaj_zdarzenia="wypadek", zagrozenie_zycia="nie", czas_krytyczny="tak",
        poszkodowani="1", bezpieczne_dla_wolontariusza="nie", uwiezieni="tak", zagrozenie_narasta="tak",
        adres_niepewny="tak"), "P2", 4, {"straz": 1}, 0),
    ("R6 nieprzytomny, nie oddycha", dict(rodzaj_zdarzenia="medyczne", zagrozenie_zycia="tak", czas_krytyczny="tak",
        poszkodowani="1", bezpieczne_dla_wolontariusza="tak", kategoria_krytyczna="zatrzymanie_krazenia"),
        "P1", 2, {"karetka": 1}, 2),
    ("R7 senior pyta o ewakuację", dict(rodzaj_zdarzenia="inne", zagrozenie_zycia="nie", poszkodowani="0",
        bezpieczne_dla_wolontariusza="tak", osoby_wrazliwe="senior"), "P4", 4, {}, 0),
    ("R8 worki z piaskiem", dict(rodzaj_zdarzenia="skutki_zywiolu", zagrozenie_zycia="nie", poszkodowani="0",
        bezpieczne_dla_wolontariusza="tak", potrzebne_rece="dużo", zagrozenie_narasta="tak"), "P3", 3, {}, 5),
]


@pytest.mark.parametrize("name,labels,priority,scenario,units,vols", RECORDINGS, ids=[r[0] for r in RECORDINGS])
def test_recordings(name, labels, priority, scenario, units, vols):
    r = rules.evaluate(L(**{**BASE, **labels}), eta=ETA)
    assert (r["priority"], r["scenario"], r["units_by_type"], r["volunteers_needed"]) == (priority, scenario, units, vols), r["reasons"]


# ================================================================ regresje błędów znalezionych przy przeglądzie
def test_unsure_critical_category_does_not_force_p1():
    labels = L(**{**BASE, "rodzaj_zdarzenia": "skutki_zywiolu", "zagrozenie_zycia": "nie", "bezpieczne_dla_wolontariusza": "tak"})
    labels["kategoria_krytyczna"] = {"value": "brak", "confidence": 0.5}
    r = rules.evaluate(labels)
    assert r["priority"] != "P1" and r["scenario"] == 1 and r["review"] == ["kategoria_krytyczna"]


def test_trapped_people_never_go_to_volunteers_even_if_model_says_safe():
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "skutki_zywiolu", "zagrozenie_zycia": "nie",
                            "bezpieczne_dla_wolontariusza": "tak", "uwiezieni": "tak"}))
    assert r["scenario"] == 4 and r["volunteers_needed"] == 0


def test_six_victims_in_flood_get_fire_brigade_not_two_ambulances():
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "skutki_zywiolu", "zagrozenie_zycia": "nie",
                            "poszkodowani": "6+", "bezpieczne_dla_wolontariusza": "nie"}))
    assert r["units_by_type"] == {"straz": 1}
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "wypadek", "zagrozenie_zycia": "tak", "poszkodowani": "6+",
                            "bezpieczne_dla_wolontariusza": "nie"}))
    assert r["units_by_type"] == {"karetka": 2}


def test_no_default_unit_for_p4():
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "inne", "zagrozenie_zycia": "nie", "bezpieczne_dla_wolontariusza": "tak"}))
    assert r["priority"] == "P4" and r["scenario"] == 4 and r["units_needed"] == 0


def test_default_unit_for_serious_unclassified_case():
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "inne", "zagrozenie_zycia": "tak", "bezpieczne_dla_wolontariusza": "tak"}))
    assert r["priority"] == "P1" and r["units_needed"] == 1


# ================================================================ brzegi i brakujące dane
def test_empty_labels_do_not_crash_and_stay_services_only():
    r = rules.evaluate({})
    assert r["priority"] == "P4" and r["scenario"] == 4 and r["volunteers_needed"] == 0


def test_missing_safety_label_means_no_volunteers():
    r = rules.evaluate(L(rodzaj_zdarzenia="pomoc_codzienna", zagrozenie_zycia="nie", potrzebne_rece="mało"))
    assert r["scenario"] == 4


def test_time_critical_without_window_has_no_gap_and_no_bridge():
    r = rules.evaluate(L(**{**BASE, "rodzaj_zdarzenia": "wypadek", "czas_krytyczny": "tak", "zagrozenie_zycia": "nie",
                            "bezpieczne_dla_wolontariusza": "tak"}), eta=ETA)
    assert r["gap"] is None and r["scenario"] != 2


def test_gap_exactly_zero_is_not_a_gap():
    labels = L(**{**BASE, "rodzaj_zdarzenia": "medyczne", "zagrozenie_zycia": "tak", "czas_krytyczny": "tak",
                  "bezpieczne_dla_wolontariusza": "tak", "kategoria_krytyczna": "zawal_zaslabniecie"})
    assert rules.evaluate(labels, eta={"services_min": 10, "volunteer_min": 3})["scenario"] == 4
    assert rules.evaluate(labels, eta={"services_min": 10.1, "volunteer_min": 3})["scenario"] == 2


def test_missing_eta_means_no_bridge():
    labels = L(**{**BASE, "rodzaj_zdarzenia": "medyczne", "zagrozenie_zycia": "tak", "czas_krytyczny": "tak",
                  "bezpieczne_dla_wolontariusza": "tak", "kategoria_krytyczna": "zawal_zaslabniecie"})
    assert rules.evaluate(labels)["scenario"] == 4


def test_plain_values_and_en_dash_are_normalised():
    r = rules.evaluate({"zagrozenie_zycia": True, "poszkodowani": "2–5", "rodzaj_zdarzenia": "wypadek"})
    assert r["priority"] == "P1" and any("poszkodowani_2_5" in x for x in r["reasons"])


def test_unknown_axis_or_value_is_rejected():
    with pytest.raises(rules.ConfigError):
        rules.evaluate({"nie_ma_takiej": "tak"})
    with pytest.raises(rules.ConfigError):
        rules.evaluate({"uwiezieni": "chyba"})


def test_low_confidence_on_safety_blocks_volunteers():
    labels = L(**{**BASE, "rodzaj_zdarzenia": "pomoc_codzienna", "zagrozenie_zycia": "nie"})
    labels["bezpieczne_dla_wolontariusza"] = {"value": "tak", "confidence": 0.4}
    assert rules.evaluate(labels)["scenario"] == 4


# ================================================================ niezmienniki na losowych etykietach
def _random_labels(rng):
    axes = rules.load_axes()
    labels = {}
    for axis, a in axes.items():
        if rng.random() < 0.15:                      # część osi brakuje
            continue
        labels[axis] = {"value": rng.choice(a["wartosci"]), "confidence": rng.choice([0.3, 0.55, 0.7, 0.95])}
    return labels


def test_invariants_on_random_labels():
    import random
    rng = random.Random(7)
    cfg = rules.load_rules()
    for _ in range(3000):
        labels = _random_labels(rng)
        r = rules.evaluate(labels, eta={"services_min": rng.choice([3, 12, 40]), "volunteer_min": rng.choice([2, 15, 60])})
        eff, _ = rules.effective_labels(labels)
        assert r["priority"] in rules.PRIORITIES and r["scenario"] in (1, 2, 3, 4)
        if r["scenario"] == 4:                       # tylko służby: żadnych wolontariuszy
            assert r["volunteers_needed"] == 0 and r["skills_required"] == []
        else:                                        # scenariusze z wolontariuszami
            assert r["volunteers_needed"] >= 1
            assert eff.get("bezpieczne_dla_wolontariusza") == "tak"
            assert eff.get("zagrozenie_dodatkowe") in (None, "brak") and eff.get("uwiezieni") != "tak"
            assert eff.get("adres_niepewny") != "tak" and eff.get("rodzaj_zdarzenia") != "pozar"
        if r["scenario"] in (1, 3):                  # same wolontariusze: bez jednostek
            assert r["units_needed"] == 0
        if r["scenario"] == 1:
            assert eff.get("zagrozenie_zycia") == "nie" and eff.get("potrzebne_rece") == "mało"
        if r["scenario"] == 2:
            assert r["gap"]["gap_min"] > 0
        if eff.get("zagrozenie_zycia") == "tak":     # zagrożenie życia = zawsze P1
            assert r["priority"] == "P1"
        assert r["review"] == [a for a, l in labels.items() if l["confidence"] < cfg["pewnosc_minimalna"]]


def test_priority_monotonic_when_adding_worse_label():
    """Dołożenie "gorszej" etykiety nigdy nie obniża priorytetu."""
    import random
    rng = random.Random(11)
    axes = rules.load_axes()
    worse = {a: v["gorsza"] for a, v in axes.items() if "gorsza" in v and a != "bezpieczne_dla_wolontariusza"}
    for _ in range(1500):
        labels = _random_labels(rng)
        before = rules.PRIORITIES.index(rules.evaluate(labels)["priority"])
        axis = rng.choice(list(worse))
        labels[axis] = {"value": worse[axis], "confidence": 0.95}
        assert rules.PRIORITIES.index(rules.evaluate(labels)["priority"]) <= before, (axis, labels)


def test_every_label_axis_is_used_by_some_rule():
    """Oś, której żadna reguła nie czyta, to martwa etykieta (model ją liczy, a nic z niej nie wynika)."""
    cfg, used = rules.load_rules(), set()
    for key in ("punkty", "reguly_twarde", "blokady_wolontariuszy", "mnozniki_eta", "jednostki"):
        for r in cfg[key]:
            used |= set(r["jesli"])
    for s in cfg["scenariusze"].values():
        used |= set(s.get("wymaga", {}))
    used |= {"rodzaj_zdarzenia", "potrzebny_sprzet", "kategoria_krytyczna"}      # czytane bezpośrednio w kodzie
    assert set(rules.load_axes()) - used == set()
