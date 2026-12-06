"""Silnik reguł i scenariuszy (C): zwykły kod, bez modelu. Czyta backend/config/labels.yaml i rules.yaml.

    from backend.app import rules
    result = rules.evaluate(labels, eta={"services_min": 28, "volunteer_min": 6})
    # -> {priority, scenario, units_needed, volunteers_needed, skills_required, gap, reasons, review}
    # result wprost nadaje się do repo.evaluate_incident(..., result=result).

Wejście `labels`: {oś: {"value": ..., "confidence": 0.9}} (jak z basal-omni) albo {oś: wartość}.
Zasady: pewność < pewnosc_minimalna => oś liczona zachowawczo (wartość "gorsza") i znacznik "do sprawdzenia";
priorytet z `current_priority` nigdy nie spada (spadać może tylko z ręki operatora).
Błędna konfiguracja (nieznana oś lub wartość w warunku) wywala się przy wczytaniu, nie w trakcie dyżuru.
"""
import functools, pathlib
import yaml

CONFIG_DIR = pathlib.Path(__file__).resolve().parents[1] / "config"
PRIORITIES = ["P1", "P2", "P3", "P4"]          # od najwyższego
SCENARIO_NAMES = {1: "tylko_wolontariusze", 2: "most_do_sluzb", 3: "wielu_wolontariuszy", 4: "tylko_sluzby"}


class ConfigError(ValueError):
    pass


# ---------------------------------------------------------------- konfiguracja
@functools.lru_cache(maxsize=None)
def load_axes(path=None):
    with open(path or CONFIG_DIR / "labels.yaml", encoding="utf-8") as f:
        axes = yaml.safe_load(f)["osie"]
    for name, a in axes.items():
        a["wartosci"] = ["true", "false"] if a["typ"] == "noul" else [_norm(v) for v in a["wartosci"]]
        if "gorsza" in a:
            a["gorsza"] = _norm(a["gorsza"])
        if "gorsza" in a and a["gorsza"] not in a["wartosci"]:
            raise ConfigError(f"labels.yaml: {name}.gorsza={a['gorsza']} spoza wartości {a['wartosci']}")
    return axes


@functools.lru_cache(maxsize=None)
def load_rules(path=None):
    with open(path or CONFIG_DIR / "rules.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    _validate(cfg, load_axes())
    return cfg


def _norm(v):
    """true/false dla booli (jak z klasyfikatora), reszta jako tekst bez spacji na brzegach, en dash -> myślnik."""
    if v is True:
        return "true"
    if v is False:
        return "false"
    return str(v).strip().replace("–", "-").replace("—", "-")


def _cond_items(cond):
    for axis, want in (cond or {}).items():
        yield axis, [_norm(w) for w in (want if isinstance(want, list) else [want])]


UNIT_TYPES = ("karetka", "straz", "policja")


def _validate(cfg, axes):
    def check(where, cond):
        for axis, vals in _cond_items(cond):
            if axis not in axes:
                raise ConfigError(f"rules.yaml {where}: nieznana oś '{axis}'")
            bad = [v for v in vals if v not in axes[axis]["wartosci"]]
            if bad:
                raise ConfigError(f"rules.yaml {where}: oś '{axis}' nie ma wartości {bad}; są {axes[axis]['wartosci']}")

    for key in ("punkty", "reguly_twarde", "blokady_wolontariuszy", "mnozniki_eta", "jednostki"):
        for r in cfg.get(key, []):
            check(f"{key}/{r.get('id')}", r.get("jesli"))
    for name, s in cfg["scenariusze"].items():
        check(f"scenariusze/{name}", s.get("wymaga"))
    if cfg.get("jednostki_domyslne_do_priorytetu", "P3") not in PRIORITIES:
        raise ConfigError("rules.yaml: jednostki_domyslne_do_priorytetu")
    for r in cfg["reguly_twarde"]:
        if r["priorytet_min"] not in PRIORITIES:
            raise ConfigError(f"rules.yaml reguly_twarde/{r['id']}: priorytet_min {r['priorytet_min']}")
    for kind, unit in cfg.get("eta_symulacja", {}).get("typ_jednostki_wg_rodzaju", {}).items():
        if kind not in axes["event_type"]["wartosci"] or unit not in UNIT_TYPES:
            raise ConfigError(f"rules.yaml eta_symulacja: {kind} -> {unit}")
    if set(cfg["progi"]) != set(PRIORITIES):
        raise ConfigError("rules.yaml: progi muszą mieć P1..P4")
    for kind in cfg["okna_krytyczne_min"]:
        if kind not in axes["critical_condition"]["wartosci"]:
            raise ConfigError(f"rules.yaml okna_krytyczne_min: nieznana kategoria '{kind}'")


# ---------------------------------------------------------------- etykiety
def effective_labels(labels, cfg=None):
    """-> (wartości do liczenia {oś: str}, lista osi 'do sprawdzenia' [(oś, pewność)])."""
    cfg, axes = cfg or load_rules(), load_axes()
    eff, review = {}, []
    for axis, lab in (labels or {}).items():
        if axis not in axes:
            raise ConfigError(f"nieznana oś etykiety: {axis}")
        value, conf = (lab.get("value"), lab.get("confidence")) if isinstance(lab, dict) else (lab, None)
        if value is None:
            continue
        value = _norm(value)
        if value not in axes[axis]["wartosci"]:
            raise ConfigError(f"oś {axis}: wartość '{value}' spoza {axes[axis]['wartosci']}")
        if conf is not None and conf < cfg["pewnosc_minimalna"]:
            review.append((axis, conf))
            value = axes[axis].get("gorsza", value)         # liczymy zachowawczo
        eff[axis] = value
    return eff, review


def _match(cond, eff):
    return all(eff.get(axis) in vals for axis, vals in _cond_items(cond))


# ---------------------------------------------------------------- ETA (symulacja)
def estimate_eta(who, distance_km, labels=None, wait_min=0.0, cfg=None):
    """ETA w minutach = czas do zwolnienia jednostki + dojazd (odległość / stała prędkość) * mnożniki.
    who: 'sluzby' | 'wolontariusz'. To symulacja - tak ją trzeba pokazać na prezentacji."""
    cfg = cfg or load_rules()
    eff, _ = effective_labels(labels, cfg)
    mult = 1.0
    for r in cfg.get("mnozniki_eta", []):
        if _match(r["jesli"], eff):
            mult *= r["mnoznik"]
    return round(wait_min + distance_km / cfg["predkosci_kmh"][who] * 60 * mult, 1)


def _volunteers_count(n, injured):
    """Liczba wolontariuszy z rules.yaml: liczba albo [min, max]. [min, max]: min; "2-5" poszkodowanych = min+1; "6+" = max."""
    if not isinstance(n, list):
        return n
    lo, hi = n
    return hi if injured == "6+" else min(hi, lo + 1) if injured == "2-5" else lo


def service_unit_type(labels, cfg=None):
    """Typ jednostki służb, której ETA liczymy (po rodzaju zdarzenia, z rules.yaml)."""
    cfg = cfg or load_rules()
    eff, _ = effective_labels(labels, cfg)
    return cfg.get("eta_symulacja", {}).get("typ_jednostki_wg_rodzaju", {}).get(eff.get("event_type"), "karetka")


def required_skills(labels, cfg=None):
    """Umiejętności z tabeli rodzaj/sprzęt -> umiejętności, NIEZALEŻNIE od wybranego scenariusza
    (potrzebne do policzenia ETA wolontariusza, zanim wiadomo, czy scenariusz użyje wolontariuszy)."""
    cfg = cfg or load_rules()
    eff, _ = effective_labels(labels, cfg)
    out = []
    for s in cfg["umiejetnosci_wg_rodzaju"].get(eff.get("event_type"), []) + cfg["umiejetnosci_wg_sprzetu"].get(eff.get("equipment_needed"), []):
        if s not in out:
            out.append(s)
    return out


# ---------------------------------------------------------------- główna funkcja
def evaluate(labels, eta=None, current_priority=None, cfg=None):
    """eta: {"services_min": ..., "volunteer_min": ...} (opcjonalne; bez nich nie ma luki ani scenariusza 2)."""
    cfg = cfg or load_rules()
    eff, review = effective_labels(labels, cfg)
    reasons = []

    # 1. priorytet: punkty + reguły twarde, tylko w górę
    points = 0
    for r in cfg["punkty"]:
        if _match(r["jesli"], eff):
            points += r["pkt"]
            reasons.append(f"{r['id']} (+{r['pkt']})")
    idx = next(i for i, p in enumerate(PRIORITIES) if points >= cfg["progi"][p])      # P1..P4 po progach
    for r in cfg["reguly_twarde"]:
        if _match(r["jesli"], eff):
            reasons.append(f"reguła twarda {r['id']}: min {r['priorytet_min']}")
            idx = min(idx, PRIORITIES.index(r["priorytet_min"]))
    if current_priority in PRIORITIES:
        idx = min(idx, PRIORITIES.index(current_priority))
    priority = PRIORITIES[idx]
    for axis, conf in review:
        reasons.append(f"etykieta do sprawdzenia: {axis} {conf}")

    # 2. luka w pomocy
    gap = None
    window = cfg["okna_krytyczne_min"].get(eff.get("critical_condition"))
    eta = eta or {}
    if eff.get("critical_time") == "true" and window is not None and eta.get("services_min") is not None:
        gap = {"eta_min": eta["services_min"], "window_min": window, "gap_min": round(eta["services_min"] - window, 1)}
        reasons.append(f"ETA służb {eta['services_min']:g} min {'>' if gap['gap_min'] > 0 else '<='} okno {window} min")

    # 3. scenariusz
    sc = cfg["scenariusze"]
    kind = eff.get("event_type")
    blocked = [r["id"] for r in cfg["blokady_wolontariuszy"] if _match(r["jesli"], eff)]
    if eff.get("equipment_needed") in cfg.get("sprzet_tylko_sluzby", []):
        blocked.append("sprzet_tylko_sluzby")
    scenario = 4
    if blocked:
        reasons.append("wolontariusze zablokowani: " + ", ".join(blocked))
    elif (_match(sc["most_do_sluzb"]["wymaga"], eff) and gap and gap["gap_min"] > 0
          and eta.get("volunteer_min") is not None and eta["volunteer_min"] < eta["services_min"]):
        scenario = 2
    elif kind in sc["wielu_wolontariuszy"]["rodzaje"] and _match(sc["wielu_wolontariuszy"]["wymaga"], eff):
        scenario = 3
    elif kind in sc["tylko_wolontariusze"]["rodzaje"] and _match(sc["tylko_wolontariusze"]["wymaga"], eff):
        scenario = 1
    if scenario != 2 and not blocked and gap and gap["gap_min"] > 0 and _match(sc["most_do_sluzb"]["wymaga"], eff):
        if eta.get("volunteer_min") is None:
            reasons.append("scenariusz 2 odpada: brak wolnego wolontariusza z wymaganymi umiejętnościami w zasięgu")
        else:
            reasons.append(f"scenariusz 2 odpada: wolontariusz ({eta['volunteer_min']:g} min) nie dotrze przed służbami ({eta['services_min']:g} min)")
    reasons.append(f"scenariusz {scenario} ({SCENARIO_NAMES[scenario]})")

    # 4. umiejętności, liczba wolontariuszy i jednostek
    skills, volunteers = [], 0
    if scenario in (1, 2, 3):
        for s in cfg["umiejetnosci_wg_rodzaju"].get(kind, []) + cfg["umiejetnosci_wg_sprzetu"].get(eff.get("equipment_needed"), []):
            if s not in skills:
                skills.append(s)
        volunteers = _volunteers_count(sc[SCENARIO_NAMES[scenario]]["wolontariusze"], eff.get("injured_people"))
    units_by_type = {}
    if scenario in (2, 4):
        for r in cfg["jednostki"]:
            if _match(r["jesli"], eff):
                units_by_type[r["id"]] = max(units_by_type.get(r["id"], 0), r["liczba"])
    fallback = idx <= PRIORITIES.index(cfg.get("jednostki_domyslne_do_priorytetu", "P3"))
    units = sum(units_by_type.values()) or (1 if scenario in (2, 4) and fallback else 0)

    return {"priority": priority, "scenario": scenario, "units_needed": units, "units_by_type": units_by_type,
            "volunteers_needed": volunteers, "skills_required": skills, "gap": gap, "reasons": reasons,
            "review": [a for a, _ in review], "points": points}
