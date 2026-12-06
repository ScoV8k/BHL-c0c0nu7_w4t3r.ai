"""Silnik reguł: sceny demo z dokumentacji + nowe osie etykiet + walidacja konfiguracji."""
import copy
import pytest
from backend.app import rules, repo


def L(**kw):
    """L(life_danger=True, conf=0.9) -> etykiety z pewnością."""
    conf = kw.pop("conf", 0.9)
    return {k: {"value": v, "confidence": conf} for k, v in kw.items()}


def test_axes_single_source_of_truth():
    assert repo.LABEL_AXES == list(rules.load_axes())
    for new in ("critical_condition", "trapped", "escalating", "vulnerable_people",
                "extra_hazard", "access_blocked", "address_uncertain", "equipment_needed"):
        assert new in repo.LABEL_AXES


def test_config_loads_and_validates():
    rules.load_rules()


def test_scene_a_cleanup_after_flood_volunteers_only():
    r = rules.evaluate(L(event_type="aftermath_of_natural_disaster", life_danger=False, critical_time=False,
                         safe_for_volunteers=True, hands_demand="low", injured_people="1"))
    assert (r["scenario"], r["units_needed"], r["volunteers_needed"]) == (1, 0, 1)
    assert r["priority"] in ("P3", "P4") and "cleanup" in r["skills_required"]


def test_scene_b_collapse_fast_ambulance_services_only():
    labels = L(event_type="medical", life_danger=True, critical_time=True, injured_people="1",
               safe_for_volunteers=True, critical_condition="heart_attack_or_collapse")
    r = rules.evaluate(labels, eta={"services_min": 8, "volunteer_min": 6})
    assert r["priority"] == "P1" and r["scenario"] == 4 and r["units_needed"] == 1
    assert r["gap"]["gap_min"] < 0 and r["skills_required"] == []


def test_scene_c_gap_opens_bridge_with_first_aid_volunteer():
    labels = L(event_type="medical", life_danger=True, critical_time=True, injured_people="1",
               safe_for_volunteers=True, critical_condition="heart_attack_or_collapse")
    r = rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 6})
    assert r["scenario"] == 2 and r["gap"] == {"eta_min": 28, "window_min": 10, "gap_min": 18}
    assert r["skills_required"] == ["first_aid"] and r["units_needed"] >= 1
    assert any("ETA służb 28 min > okno 10 min" in x for x in r["reasons"])


def test_no_bridge_when_volunteer_slower_than_services():
    labels = L(event_type="medical", life_danger=True, critical_time=True,
               safe_for_volunteers=True, critical_condition="heart_attack_or_collapse")
    assert rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 40})["scenario"] == 4


def test_low_confidence_is_conservative_and_flagged():
    labels = L(event_type="accident", critical_time=False)
    labels["life_danger"] = {"value": False, "confidence": 0.55}
    r = rules.evaluate(labels)
    assert r["priority"] == "P1" and r["review"] == ["life_danger"]      # liczone jak "true"
    assert any("do sprawdzenia: life_danger" in x for x in r["reasons"])


def test_priority_never_drops_automatically():
    labels = L(event_type="daily_help", life_danger=False)
    assert rules.evaluate(labels)["priority"] in ("P3", "P4")
    assert rules.evaluate(labels, current_priority="P1")["priority"] == "P1"


def test_new_axes_raise_priority():
    base = L(event_type="aftermath_of_natural_disaster", life_danger=False, critical_time=False,
             safe_for_volunteers=True, injured_people="2-5")
    p0 = rules.evaluate(base)["priority"]
    trapped = {**base, **L(trapped=True, escalating=True, vulnerable_people="child")}
    r = rules.evaluate(trapped)
    assert r["priority"] == "P2" or r["priority"] == "P1"
    assert PRI.index(r["priority"]) < PRI.index(p0)
    assert r["scenario"] == 4 and r["units_by_type"].get("straz") == 1        # odcięci: służby, strażacy


PRI = rules.PRIORITIES


@pytest.mark.parametrize("axis,value", [("extra_hazard", "electricity"), ("address_uncertain", True),
                                        ("equipment_needed", "boat")])
def test_volunteer_blockers_force_services_only(axis, value):
    labels = L(event_type="aftermath_of_natural_disaster", life_danger=False, safe_for_volunteers=True,
               hands_demand="low", **{axis: value})
    r = rules.evaluate(labels)
    assert r["scenario"] == 4 and r["volunteers_needed"] == 0 and r["skills_required"] == []


def test_many_volunteers_scenario_search():
    r = rules.evaluate(L(event_type="missing_person", life_danger=False, safe_for_volunteers=True,
                         hands_demand="high"))
    assert r["scenario"] == 3 and r["volunteers_needed"] == 5 and r["skills_required"] == ["search"]


def test_eta_simulation_uses_speed_and_blocked_roads_multiplier():
    assert rules.estimate_eta("sluzby", 10) == 15.0                                   # 10 km / 40 km/h
    assert rules.estimate_eta("sluzby", 10, L(access_blocked=True), wait_min=5) == 27.5   # 5 + 15 * 1.5


def test_engine_output_is_accepted_by_repo_evaluate(empty_db):
    labels = L(event_type="medical", life_danger=True, critical_time=True, injured_people="1",
               safe_for_volunteers=True, critical_condition="heart_attack_or_collapse",
               trapped=False, vulnerable_people="senior")
    result = rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 6})
    iid = repo.create_incident()
    repo.evaluate_incident(iid, "Senior zasłabł.", None, labels, result)
    inc = repo.get_incident(iid)
    assert inc["fields"]["priority"]["value"] == "P1" and inc["fields"]["scenario"]["value"] == 2
    assert inc["labels"]["critical_condition"]["value"] == "heart_attack_or_collapse"
    assert inc["evaluation"]["gap"]["gap_min"] == 18


def test_bad_config_fails_fast():
    cfg = copy.deepcopy(rules.load_rules())
    cfg["punkty"].append({"id": "x", "jesli": {"trapped": "moze"}, "pkt": 1})
    with pytest.raises(rules.ConfigError):
        rules._validate(cfg, rules.load_axes())
    cfg = copy.deepcopy(rules.load_rules())
    cfg["reguly_twarde"].append({"id": "y", "jesli": {"nie_ma_takiej": True}, "priorytet_min": "P1"})
    with pytest.raises(rules.ConfigError):
        rules._validate(cfg, rules.load_axes())


# ================================================================ nagrania testowe R1-R8
BASE = dict(critical_time=False, hands_demand="low", critical_condition="none", trapped=False,
            escalating=False, vulnerable_people="none", extra_hazard="none", access_blocked=False,
            address_uncertain=False, equipment_needed="none")
ETA = {"services_min": 28, "volunteer_min": 6}

# (nazwa, etykiety, priorytet, scenariusz 1-4, typy jednostek, wolontariusze)
RECORDINGS = [
    ("R1 odcięci przez wodę, dziecko", dict(event_type="aftermath_of_natural_disaster", life_danger=False, injured_people="2-5",
        safe_for_volunteers=False, trapped=True, escalating=True, vulnerable_people="child"),
        "P1", 4, {"straz": 1}, 0),
    ("R2 piwnica, senior, prąd", dict(event_type="aftermath_of_natural_disaster", life_danger=False, injured_people="1",
        safe_for_volunteers=True, escalating=True, vulnerable_people="disability_or_illness",
        extra_hazard="electricity"), "P2", 4, {}, 0),      # prąd blokuje wolontariuszy: decyzja zespołu (skrypt R2 chciał opcji ze służbami)
    ("R4 brak wody, niemowlę", dict(event_type="daily_help", life_danger=False, injured_people="2-5",
        safe_for_volunteers=True, vulnerable_people="child"), "P3", 1, {}, 2),
    ("R5 auto w wodzie, adres niepewny", dict(event_type="accident", life_danger=False, critical_time=True,
        injured_people="1", safe_for_volunteers=False, trapped=True, escalating=True,
        address_uncertain=True), "P2", 4, {"straz": 1}, 0),
    ("R6 nieprzytomny, nie oddycha", dict(event_type="medical", life_danger=True, critical_time=True,
        injured_people="1", safe_for_volunteers=True, critical_condition="cardiac_arrest"),
        "P1", 2, {"karetka": 1}, 1),
    ("R7 senior pyta o ewakuację", dict(event_type="other", life_danger=False, injured_people="0",
        safe_for_volunteers=True, vulnerable_people="senior"), "P4", 4, {}, 0),
    ("R8 worki z piaskiem", dict(event_type="aftermath_of_natural_disaster", life_danger=False, injured_people="0",
        safe_for_volunteers=True, hands_demand="high", escalating=True), "P3", 3, {}, 5),
]


@pytest.mark.parametrize("name,labels,priority,scenario,units,vols", RECORDINGS, ids=[r[0] for r in RECORDINGS])
def test_recordings(name, labels, priority, scenario, units, vols):
    r = rules.evaluate(L(**{**BASE, **labels}), eta=ETA)
    assert (r["priority"], r["scenario"], r["units_by_type"], r["volunteers_needed"]) == (priority, scenario, units, vols), r["reasons"]


# ================================================================ regresje błędów znalezionych przy przeglądzie
def test_unsure_critical_category_does_not_force_p1():
    labels = L(**{**BASE, "event_type": "aftermath_of_natural_disaster", "life_danger": False, "safe_for_volunteers": True})
    labels["critical_condition"] = {"value": "none", "confidence": 0.5}
    r = rules.evaluate(labels)
    assert r["priority"] != "P1" and r["scenario"] == 1 and r["review"] == ["critical_condition"]


def test_trapped_people_never_go_to_volunteers_even_if_model_says_safe():
    r = rules.evaluate(L(**{**BASE, "event_type": "aftermath_of_natural_disaster", "life_danger": False,
                            "safe_for_volunteers": True, "trapped": True}))
    assert r["scenario"] == 4 and r["volunteers_needed"] == 0


def test_six_victims_in_flood_get_fire_brigade_not_two_ambulances():
    r = rules.evaluate(L(**{**BASE, "event_type": "aftermath_of_natural_disaster", "life_danger": False,
                            "injured_people": "6+", "safe_for_volunteers": False}))
    assert r["units_by_type"] == {"straz": 1}
    r = rules.evaluate(L(**{**BASE, "event_type": "accident", "life_danger": True, "injured_people": "6+",
                            "safe_for_volunteers": False}))
    assert r["units_by_type"] == {"karetka": 2}


def test_no_default_unit_for_p4():
    r = rules.evaluate(L(**{**BASE, "event_type": "other", "life_danger": False, "safe_for_volunteers": True}))
    assert r["priority"] == "P4" and r["scenario"] == 4 and r["units_needed"] == 0


def test_default_unit_for_serious_unclassified_case():
    r = rules.evaluate(L(**{**BASE, "event_type": "other", "life_danger": True, "safe_for_volunteers": True}))
    assert r["priority"] == "P1" and r["units_needed"] == 1


# ================================================================ brzegi i brakujące dane
def test_empty_labels_do_not_crash_and_stay_services_only():
    r = rules.evaluate({})
    assert r["priority"] == "P4" and r["scenario"] == 4 and r["volunteers_needed"] == 0


def test_missing_safety_label_means_no_volunteers():
    r = rules.evaluate(L(event_type="daily_help", life_danger=False, hands_demand="low"))
    assert r["scenario"] == 4


def test_time_critical_without_window_has_no_gap_and_no_bridge():
    r = rules.evaluate(L(**{**BASE, "event_type": "accident", "critical_time": True, "life_danger": False,
                            "safe_for_volunteers": True}), eta=ETA)
    assert r["gap"] is None and r["scenario"] != 2


def test_gap_exactly_zero_is_not_a_gap():
    labels = L(**{**BASE, "event_type": "medical", "life_danger": True, "critical_time": True,
                  "safe_for_volunteers": True, "critical_condition": "heart_attack_or_collapse"})
    assert rules.evaluate(labels, eta={"services_min": 10, "volunteer_min": 3})["scenario"] == 4
    assert rules.evaluate(labels, eta={"services_min": 10.1, "volunteer_min": 3})["scenario"] == 2


def test_missing_eta_means_no_bridge():
    labels = L(**{**BASE, "event_type": "medical", "life_danger": True, "critical_time": True,
                  "safe_for_volunteers": True, "critical_condition": "heart_attack_or_collapse"})
    assert rules.evaluate(labels)["scenario"] == 4


def test_plain_values_and_en_dash_are_normalised():
    r = rules.evaluate({"life_danger": True, "injured_people": "2-5", "event_type": "accident"})
    assert r["priority"] == "P1" and any("injured_people_2_5" in x for x in r["reasons"])


def test_unknown_axis_or_value_is_rejected():
    with pytest.raises(rules.ConfigError):
        rules.evaluate({"nie_ma_takiej": True})
    with pytest.raises(rules.ConfigError):
        rules.evaluate({"trapped": "chyba"})


def test_low_confidence_on_safety_blocks_volunteers():
    labels = L(**{**BASE, "event_type": "daily_help", "life_danger": False})
    labels["safe_for_volunteers"] = {"value": True, "confidence": 0.4}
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
            assert eff.get("safe_for_volunteers") == "true"
            assert eff.get("extra_hazard") in (None, "none") and eff.get("trapped") != "true"
            assert eff.get("address_uncertain") != "true" and eff.get("event_type") != "fire"
        if r["scenario"] in (1, 3):                  # same wolontariusze: bez jednostek
            assert r["units_needed"] == 0
        if r["scenario"] == 1:
            assert eff.get("life_danger") == "false" and eff.get("hands_demand") == "low"
        if r["scenario"] == 2:
            assert r["gap"]["gap_min"] > 0
        if eff.get("life_danger") == "true":     # zagrożenie życia = zawsze P1
            assert r["priority"] == "P1"
        assert r["review"] == [a for a, l in labels.items() if l["confidence"] < cfg["pewnosc_minimalna"]]


def test_priority_monotonic_when_adding_worse_label():
    """Dołożenie "gorszej" etykiety nigdy nie obniża priorytetu."""
    import random
    rng = random.Random(11)
    axes = rules.load_axes()
    worse = {a: v["gorsza"] for a, v in axes.items() if "gorsza" in v and a != "safe_for_volunteers"}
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
    used |= {"event_type", "equipment_needed", "critical_condition"}      # czytane bezpośrednio w kodzie
    assert set(rules.load_axes()) - used == set()


# ================================================================ wynik klasyfikatora (basal/classify.py) wprost do silnika
def test_classifier_output_shape_goes_straight_into_engine():
    """Format z basal/classify.py: value (bool lub tekst), confidence, probabilities. Bez żadnego mapowania nazw."""
    classifier_labels = {
        "event_type": {"value": "medical", "confidence": 0.99, "probabilities": {"medical": 0.99, "other": 0.01}},
        "life_danger": {"value": True, "confidence": 0.97, "probabilities": {"true": 0.97, "false": 0.03}},
        "critical_time": {"value": True, "confidence": 0.9, "probabilities": {"true": 0.9, "false": 0.1}},
        "injured_people": {"value": "1", "confidence": 0.88, "probabilities": {"1": 0.88}},
        "safe_for_volunteers": {"value": True, "confidence": 0.93, "probabilities": {"true": 0.93, "false": 0.07}},
        "hands_demand": {"value": "low", "confidence": 0.8, "probabilities": {"low": 0.8, "high": 0.2}},
    }
    r = rules.evaluate(classifier_labels, eta={"services_min": 8, "volunteer_min": 6})
    assert r["priority"] == "P1" and r["review"] == [] and r["units_by_type"] == {"karetka": 1}


def test_old_polish_vocabulary_is_rejected_by_engine():
    for bad in ({"rodzaj_zdarzenia": "medyczne"}, {"event_type": "medyczne"}, {"life_danger": "tak"}, {"hands_demand": "dużo"}):
        with pytest.raises(rules.ConfigError):
            rules.evaluate(bad)


@pytest.mark.parametrize("injured,expected", [("0", 1), ("1", 1), ("2-5", 2), ("6+", 2)])
def test_volunteers_count_scales_with_injured_people_within_doc_range(injured, expected):
    labels = L(**{**BASE, "event_type": "daily_help", "life_danger": False, "safe_for_volunteers": True, "injured_people": injured})
    r = rules.evaluate(labels)
    assert r["scenario"] == 1 and r["volunteers_needed"] == expected                  # dokumentacja: scenariusz 1 = 1-2 osoby


def test_many_volunteers_scenario_scales_up_for_six_plus():
    labels = L(**{**BASE, "event_type": "missing_person", "life_danger": False, "safe_for_volunteers": True,
                  "hands_demand": "high", "injured_people": "6+"})
    assert rules.evaluate(labels)["volunteers_needed"] == 20
