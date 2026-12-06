"""Warstwa zapytań: wąskie, walidowane funkcje na bazie. Używa jej API (main.py), więc dashboard
i agent mają jedną ścieżkę zapisu. Żadnego SQL od modelu.

Reguły wymuszane tutaj (nie w modelu):
- AI nie nadpisuje pola ze źródłem 'operator' (zostaje notatka-sugestia); priorytet z AI tylko rośnie,
- edycja z nieaktualną wersją jest odrzucana (Conflict),
- wysyłka jednostek i zamknięcie zgłoszenia obsługiwanego przez służby wymagają `approved_by`
  (zgoda człowieka: operator w dashboardzie albo ACP session/request_permission),
- wolontariusze tylko w scenariuszach 1-3, nie gdy operator wstrzymał; kanał wolontariuszy nie tworzy zgłoszeń,
- zgłoszeń się nie usuwa (anulowanie z powodem), każdy zapis trafia do audit_log.

Każda funkcja przyjmuje opcjonalne `c` (otwarte połączenie), żeby dało się je składać w jedną transakcję.
"""
import contextlib, functools, json, math, pathlib, re
import yaml
from datetime import datetime, timedelta, timezone
from . import db, geocode, registration as reg, rules

KINDS = ["medical", "accident", "fire", "missing_person", "aftermath_of_natural_disaster", "daily_help", "other"]
PRIORITIES = ["P1", "P2", "P3", "P4"]
VICTIMS = ("0", "1", "2-5", "6+")           # "0" = brak poszkodowanych; NULL = nie wiadomo
SCENARIOS_WITH_VOLUNTEERS = {1, 2, 3}      # 4 = tylko służby
VOLUNTEER_ONLY_SCENARIOS = {1, 3}          # zamyka je KONIEC od wolontariusza
SKILLS = ["first_aid", "car", "search", "cleanup", "care", "carrying", "transport"]
EDITABLE_FIELDS = {"priority", "kind", "scenario", "units_needed"}    # z {value, source, at, author}
PLAIN_FIELDS = {"address", "lat", "lon", "short", "victims", "volunteers_needed"}
LABEL_AXES = list(rules.load_axes())          # z backend/config/labels.yaml (jedno źródło prawdy)
# dozwolone wartości osi, wyprowadzone z labels.yaml (słownictwo jak w basal/classify.py; tak/nie to bool).
# Nieznana wartość = 422, nie cicha śmieć. Rodzaje zdarzeń (KINDS) muszą się zgadzać z osią event_type.
LABEL_VALUES = {axis: ([True, False] if a["typ"] == "noul" else list(a["wartosci"])) for axis, a in rules.load_axes().items()}
assert LABEL_VALUES["event_type"] == KINDS and LABEL_VALUES["injured_people"] == list(VICTIMS), "labels.yaml rozjechał się z repo.py"
REVIEW_BELOW = 0.6        # pewność etykiety poniżej progu => znacznik 'do sprawdzenia'
ANSWER_TTL_MIN = 3        # brak odpowiedzi wolontariusza => kolejny kandydat
EXTRA_CANDIDATES = 0      # dokumentacja: o 1-2 osoby więcej niż trzeba; wstrzymane (commit 686a4b5)
ACTIVE_ASSIGNMENT = ("proponowany", "powiadomiony", "zgoda", "w_toku")
TERMINAL_INCIDENT = ("zakonczone", "anulowane")


class NotFound(LookupError): pass
class RuleViolation(ValueError): pass
class ApprovalRequired(RuleViolation): pass     # brak zgody człowieka (approved_by)
class Conflict(RuntimeError): pass              # nieaktualna wersja zgłoszenia


# ---------------------------------------------------------------- pomocnicze
def _ts(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _now(offset_min=0):
    return _ts(datetime.now(timezone.utc) + timedelta(minutes=offset_min))


@contextlib.contextmanager
def _use(c):
    if c is not None:
        yield c
    else:
        with db.conn() as new:
            yield new


def _row(c, sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args)]


def _need(row, what, id_):
    if row is None:
        raise NotFound(f"{what} {id_} nie istnieje")
    return row


def _j(s, default):
    return json.loads(s) if s else default


def _dump(o):
    return json.dumps(o, ensure_ascii=False, default=str)


def _in(values):
    return "(" + ",".join("?" * len(values)) + ")"


def audit(c, actor, action, args=None, result=None, reason=None):
    c.execute("INSERT INTO audit_log(actor,action,args,result,reason) VALUES(?,?,?,?,?)",
              (actor, action, _dump(args), _dump(result), reason))


def log_tool_call(actor, action, args=None, result=None, reason=None, c=None):
    """Dla wywołań narzędzi tylko do odczytu (agent zgłasza je przez POST /audit)."""
    with _use(c) as c:
        audit(c, actor, action, args, result, reason)


def list_audit(limit=100, action=None, since_id=0, c=None):
    sql, args = "SELECT * FROM audit_log WHERE id>?", [since_id]
    if action:
        sql += " AND action=?"; args.append(action)
    with _use(c) as c:
        rows = _rows(c, sql + " ORDER BY id DESC LIMIT ?", [*args, limit])
    for r in rows:
        r["args"], r["result"] = _j(r["args"], None), _j(r["result"], None)
    return rows


def distance_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def _parse(inc):
    for k, d in (("fields", {}), ("labels", {}), ("evaluation", {}), ("suggestions", [])):
        inc[k] = _j(inc.get(k), d)
    return inc


def _begin(c):
    """Zaczyna transakcję z zamkiem zapisu, o ile jeszcze nie trwa (BEGIN IMMEDIATE). Dzięki temu
    odczyt-zmiana-zapis na zgłoszeniu (wersja, JSON fields/labels/suggestions) jest atomowy między żądaniami."""
    if not c.in_transaction:
        c.execute("BEGIN IMMEDIATE")


def _bump(c, incident_id, expected_version=None):
    """Podnosi wersję. Z expected_version: UPDATE ... AND version=? i Conflict, gdy ktoś był szybszy."""
    sql, args = "UPDATE incidents SET version=version+1, updated_at=? WHERE id=?", [_now(), incident_id]
    if expected_version is not None:
        sql += " AND version=?"; args.append(expected_version)
    if c.execute(sql, args).rowcount == 0 and expected_version is not None:
        raise Conflict(f"nieaktualna wersja zgłoszenia {incident_id} (oczekiwano {expected_version})")


def _raw_incident(c, incident_id):
    return _need(_row(c, "SELECT * FROM incidents WHERE id=?", (incident_id,)), "zgłoszenie", incident_id)


def _scenario(inc):
    f = _j(inc["fields"], {}).get("scenario")
    return f["value"] if f else None


def _add_suggestion(c, incident_id, field, value, note):
    _begin(c)
    cur = _j(_row(c, "SELECT suggestions FROM incidents WHERE id=?", (incident_id,))["suggestions"], [])
    cur.append({"field": field, "value": value, "note": note, "at": _now()})
    c.execute("UPDATE incidents SET suggestions=? WHERE id=?", (_dump(cur), incident_id))


# ---------------------------------------------------------------- zgłoszenia i transkrypcja
def create_incident(source="call", reporter_phone=None, audio_path=None, created_at=None,
                    actor="system", c=None, **plain):
    if source not in ("call", "sms"):
        raise RuleViolation("source: call | sms")
    bad = set(plain) - PLAIN_FIELDS
    if bad:
        raise RuleViolation(f"nieznane pola: {sorted(bad)}")
    with _use(c) as c:
        cols = ["source", "reporter_phone", "audio_path", *plain]
        vals = [source, reporter_phone, audio_path, *plain.values()]
        if created_at:
            cols.append("created_at"); vals.append(created_at)
        iid = c.execute(f"INSERT INTO incidents({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals).lastrowid
        audit(c, actor, "create_incident", {"source": source, "reporter_phone": reporter_phone}, {"id": iid})
        if plain.get("address") and plain.get("lat") is None:
            _geocode_incident(c, iid)
        return iid


def add_chunk(incident_id, text, seq=None, actor="whisper", c=None):
    """Dopisuje fragment transkrypcji. Bez `seq` bierze następny; ten sam seq zastępuje fragment."""
    if not (text or "").strip():
        raise RuleViolation("pusty fragment")
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation("zgłoszenie jest zamknięte lub anulowane")
        if seq is None:
            seq = c.execute("SELECT COALESCE(MAX(seq),0)+1 FROM transcript_chunks WHERE incident_id=?",
                            (incident_id,)).fetchone()[0]
        c.execute("INSERT OR REPLACE INTO transcript_chunks(incident_id,seq,text) VALUES(?,?,?)",
                  (incident_id, seq, text.strip()))
        _bump(c, incident_id)
        audit(c, actor, "add_chunk", {"incident_id": incident_id, "seq": seq})
        return seq


def ingest_transcript(text, incident_id=None, seq=None, source="call", reporter_phone=None,
                      audio_path=None, actor="whisper", c=None):
    """POST /ingest/transcript: nowy fragment; bez incident_id zakłada zgłoszenie."""
    with _use(c) as c:
        created = incident_id is None
        if created:
            incident_id = create_incident(source, reporter_phone, audio_path, actor=actor, c=c)
        seq = add_chunk(incident_id, text, seq, actor, c)
        return {"incident_id": incident_id, "seq": seq, "created": created}


def get_chunks(incident_id, c=None):
    with _use(c) as c:
        return _rows(c, "SELECT seq,text,created_at FROM transcript_chunks WHERE incident_id=? ORDER BY seq", (incident_id,))


def get_transcript(incident_id, c=None):
    return " ".join(r["text"] for r in get_chunks(incident_id, c))


def get_llm_input(incident_id, c=None):
    """Wejście LLM czyszczącego: cała rozmowa jako jeden tekst + minimum metadanych."""
    with _use(c) as c:
        inc = _raw_incident(c, incident_id)
        chunks = get_chunks(incident_id, c)
    return {"incident_id": incident_id, "source": inc["source"],
            "transcript": " ".join(ch["text"] for ch in chunks), "chunks": len(chunks)}


def get_incident(incident_id, c=None):
    with _use(c) as c:
        inc = _parse(_raw_incident(c, incident_id))
        inc["transcript"] = [ch["text"] for ch in get_chunks(incident_id, c)]
        inc["assignments"] = _rows(c, """SELECT a.*, v.name, v.phone, v.labels AS skills FROM assignments a
                                         JOIN volunteers v ON v.id=a.volunteer_id WHERE a.incident_id=? ORDER BY a.id""",
                                   (incident_id,))
        for a in inc["assignments"]:
            a["skills"] = _j(a["skills"], [])
        inc["units"] = _rows(c, "SELECT * FROM units WHERE incident_id=? ORDER BY id", (incident_id,))
        return inc


def list_incidents(status=None, max_priority=None, c=None):
    """Lista bez transkrypcji i przydziałów. Sortowanie: priorytet (brak = na końcu), potem najnowsze."""
    where, args = [], []
    if status:
        where.append("status=?"); args.append(status)
    if max_priority:
        where.append("priority_rank<=?"); args.append(max_priority)
    sql = "SELECT * FROM incidents" + (" WHERE " + " AND ".join(where) if where else "") + \
          " ORDER BY priority_rank IS NULL, priority_rank, id DESC"
    with _use(c) as c:
        return [_parse(r) for r in _rows(c, sql, args)]


# ---------------------------------------------------------------- pola edytowalne
def _validate_field(field, value):
    if field == "priority" and value not in PRIORITIES:
        raise RuleViolation("priority: P1..P4")
    if field == "kind" and value not in KINDS:
        raise RuleViolation(f"kind: {KINDS}")
    if field == "scenario" and value not in (1, 2, 3, 4):
        raise RuleViolation("scenario: 1..4")
    if field == "units_needed" and (not isinstance(value, int) or value < 0):
        raise RuleViolation("units_needed: liczba całkowita >= 0")


def _apply_field(c, incident_id, field, value, source, author):
    """Rdzeń reguły 'AI nie nadpisuje operatora'. Zwraca {'applied': bool, 'suggestion': bool}."""
    _begin(c)
    if source not in ("ai", "operator"):
        raise RuleViolation("source: ai | operator")
    _validate_field(field, value)
    inc = _raw_incident(c, incident_id)
    fields = _j(inc["fields"], {})
    cur = fields.get(field)
    if source == "ai" and cur:
        if cur["source"] == "operator" and cur["value"] != value:
            _add_suggestion(c, incident_id, field, value, f"AI sugeruje {field}={value}; operator ustawił {cur['value']}")
            return {"applied": False, "suggestion": True}
        if field == "priority" and PRIORITIES.index(value) > PRIORITIES.index(cur["value"]):
            _add_suggestion(c, incident_id, field, value, "AI sugeruje obniżenie priorytetu; spadać może tylko z ręki operatora")
            return {"applied": False, "suggestion": True}
    fields[field] = {"value": value, "source": source, "at": _now(), "author": author}
    c.execute("UPDATE incidents SET fields=? WHERE id=?", (_dump(fields), incident_id))
    return {"applied": True, "suggestion": False}


def _apply_label(c, incident_id, axis, value, confidence, source):
    if axis not in LABEL_AXES:
        raise RuleViolation(f"oś etykiety: {LABEL_AXES}")
    allowed = LABEL_VALUES.get(axis)
    if allowed is not None and not any(value is a or (type(value) is type(a) and value == a) for a in allowed):
        raise RuleViolation(f"{axis}: dozwolone wartości {allowed}, dostałem {value!r}")
    _begin(c)
    labels = _j(_raw_incident(c, incident_id)["labels"], {})
    cur = labels.get(axis)
    if source == "ai" and cur and cur.get("source") == "operator" and cur["value"] != value:
        _add_suggestion(c, incident_id, f"labels.{axis}", value, f"AI sugeruje {axis}={value}; operator ustawił {cur['value']}")
        return {"applied": False, "suggestion": True}
    if source == "operator":
        entry = {"value": value, "confidence": 1.0, "review": False, "source": "operator"}
    else:
        conf = confidence if confidence is not None else 0.0
        entry = {"value": value, "confidence": conf, "review": conf < REVIEW_BELOW}
    labels[axis] = entry
    c.execute("UPDATE incidents SET labels=? WHERE id=?", (_dump(labels), incident_id))
    return {"applied": True, "suggestion": False}


# Zwykłe kolumny (PLAIN_FIELDS) mają źródło (ai/operator) w incidents.fields[pole], jak pola edytowalne.


def _set_sourced(c, incident_id, field, value, source, author):
    """Zapisuje address/victims w kolumnie i źródło w fields[field] ({value, source, at, author}, jak pola edytowalne)."""
    _begin(c)
    c.execute(f"UPDATE incidents SET {field}=? WHERE id=?", (value, incident_id))
    fields = _j(_row(c, "SELECT fields FROM incidents WHERE id=?", (incident_id,))["fields"], {})
    fields[field] = {"value": value, "source": source, "at": _now(), "author": author}
    c.execute("UPDATE incidents SET fields=? WHERE id=?", (_dump(fields), incident_id))


def _validate_plain(field, value):
    if field == "victims" and value is not None and value not in VICTIMS:
        raise RuleViolation("victims: 0 | 1 | 2-5 | 6+")
    if field == "volunteers_needed" and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
        raise RuleViolation("volunteers_needed: liczba całkowita >= 0")
    if field in ("lat", "lon") and value is not None:
        _check_number({field: value}, field, *((-90, 90) if field == "lat" else (-180, 180)))


def _apply_plain(c, incident_id, field, value, source, author):
    """Zwykłe pole ze źródłem. AI nadpisuje tylko puste pole albo własną wcześniejszą wartość; wartość operatora
    (lub o nieznanym źródle, np. wpisaną przy tworzeniu zgłoszenia) zostaje, a AI dopisuje tylko sugestię."""
    if source not in ("ai", "operator"):
        raise RuleViolation("source: ai | operator")
    _validate_plain(field, value)
    _begin(c)
    cur = _row(c, f"SELECT {field}, fields FROM incidents WHERE id=?", (incident_id,))
    cur_source = (_j(cur["fields"], {}).get(field) or {}).get("source")
    empty = cur[field] in (None, "") or (field == "volunteers_needed" and cur[field] == 0 and cur_source is None)
    if source == "ai" and not empty and cur[field] != value and cur_source != "ai":
        _add_suggestion(c, incident_id, field, value, f"AI sugeruje {field}={value}; w zgłoszeniu jest {cur[field]}")
        return {"applied": False, "suggestion": True}
    _set_sourced(c, incident_id, field, value, source, author)
    if field == "address":
        _geocode_incident(c, incident_id)
    return {"applied": True, "suggestion": False}


def _set_precision(c, incident_id, precision):
    """Precyzja pozycji z geokodera w fields.position_precision (None = usuń). Nie jest kolumną."""
    fields = _j(_row(c, "SELECT fields FROM incidents WHERE id=?", (incident_id,))["fields"], {})
    if precision is None:
        fields.pop("position_precision", None)
    else:
        fields["position_precision"] = {"value": precision, "source": "ai", "at": _now(), "author": "geocoder"}
    c.execute("UPDATE incidents SET fields=? WHERE id=?", (_dump(fields), incident_id))


def _geocode_incident(c, incident_id):
    """Adres -> lat/lon ze słownika demo (geocode.yaml). Pozycji ustawionej przez operatora (lub wpisanej przy tworzeniu
    zgłoszenia) nie ruszamy; AI poprawia tylko własną. Nowy adres nieznany geokoderowi = pozycja z geokodera znika
    (nie zostawiamy współrzędnych starego adresu). Precyzję trafienia zapisujemy w fields.position_precision."""
    row = _row(c, "SELECT address, lat, lon, fields FROM incidents WHERE id=?", (incident_id,))
    hit = geocode.geocode(row["address"])
    src = _j(row["fields"], {})
    owner = [(src.get(k) or {}).get("source") for k in ("lat", "lon")]
    if row["lat"] is not None and any(o != "ai" for o in owner):
        return None
    if not hit:
        if row["lat"] is None and "position_precision" not in src:
            return None
        for f in ("lat", "lon"):
            _set_sourced(c, incident_id, f, None, "ai", "geocoder")
        _set_precision(c, incident_id, None)
        audit(c, "geocoder", "geocode_incident", {"id": incident_id, "address": row["address"]}, {"lat": None, "lon": None})
        return None
    _set_sourced(c, incident_id, "lat", hit["lat"], "ai", "geocoder")
    _set_sourced(c, incident_id, "lon", hit["lon"], "ai", "geocoder")
    _set_precision(c, incident_id, hit["precision"])
    audit(c, "geocoder", "geocode_incident", {"id": incident_id, "address": row["address"]},
          {"lat": hit["lat"], "lon": hit["lon"], "precision": hit["precision"]})
    return hit


def update_field(incident_id, field, value, source, version, author, c=None):
    """PATCH /incidents/{id}: {pole, wartość, źródło, wersja}. Pola edytowalne, zwykłe i etykiety ('labels.<oś>')."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation("zgłoszenie jest zamknięte lub anulowane")
        if version != inc["version"]:
            raise Conflict(f"nieaktualna wersja: masz {version}, jest {inc['version']}")
        if field in EDITABLE_FIELDS:
            res = _apply_field(c, incident_id, field, value, source, author)
        elif field in PLAIN_FIELDS:
            res = _apply_plain(c, incident_id, field, value, source, author)
        elif field.startswith("labels."):
            res = _apply_label(c, incident_id, field.split(".", 1)[1], value, None, source)
        else:
            raise RuleViolation(f"pole niedostępne do edycji: {field}")
        _bump(c, incident_id, version)
        audit(c, author, "update_incident_field", {"id": incident_id, "field": field, "value": value, "source": source}, res)
        return {**res, "version": version + 1}


def set_volunteers_paused(incident_id, paused, author, c=None):
    with _use(c) as c:
        _raw_incident(c, incident_id)
        c.execute("UPDATE incidents SET volunteers_paused=? WHERE id=?", (int(paused), incident_id))
        _bump(c, incident_id)
        audit(c, author, "set_volunteers_paused", {"id": incident_id, "paused": bool(paused)})


def evaluate_incident(incident_id, summary=None, fields=None, labels=None, result=None, actor="ai", c=None):
    """POST /incidents/{id}/evaluate: wynik potoku AI (A) i silnika reguł (C).
    summary/fields: LLM czyszczący; labels: basal-omni {oś: {value, confidence}};
    result: {priority, scenario, units_needed?, volunteers_needed?, gap, skills_required, reasons}."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation("zgłoszenie jest zamknięte lub anulowane")
        applied = {}
        if summary is not None:
            c.execute("UPDATE incidents SET summary=? WHERE id=?", (summary, incident_id))
        for k, v in (fields or {}).items():           # address, victims z LLM czyszczącego
            if k not in ("address", "victims"):
                raise RuleViolation("fields: address | victims")
            applied[k] = _apply_plain(c, incident_id, k, v, "ai", actor)
        for axis, lab in (labels or {}).items():
            applied[f"labels.{axis}"] = _apply_label(c, incident_id, axis, lab["value"], lab.get("confidence"), "ai")
            if axis == "event_type":
                applied["kind"] = _apply_field(c, incident_id, "kind", lab["value"], "ai", actor)
        if result:
            for f in ("priority", "scenario", "units_needed"):
                if result.get(f) is not None:
                    applied[f] = _apply_field(c, incident_id, f, result[f], "ai", actor)
            if result.get("volunteers_needed") is not None:
                applied["volunteers_needed"] = _apply_plain(c, incident_id, "volunteers_needed", result["volunteers_needed"], "ai", actor)
            ev = {"reasons": result.get("reasons", []), "gap": result.get("gap"),
                  "skills_required": result.get("skills_required", [])}
            for extra in ("eta", "units_by_type", "review", "points"):       # liczby, które operator ma widzieć (np. "karetka za 28 min")
                if extra in result:
                    ev[extra] = result[extra]
            c.execute("UPDATE incidents SET evaluation=? WHERE id=?", (_dump(ev), incident_id))
            c.execute("UPDATE incidents SET status='ocenione' WHERE id=? AND status='nowe'", (incident_id,))
        _bump(c, incident_id, inc["version"])
        audit(c, actor, "evaluate_incident", {"id": incident_id, "summary": summary is not None,
                                              "labels": list(labels or {}), "result": result}, applied)
        return {"applied": applied, "version": inc["version"] + 1}


# ---------------------------------------------------------------- orkiestracja: etykiety -> silnik reguł -> wolontariusze
def _minutes_until(ts, now=None):
    if not ts:
        return None
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    return max(0.0, (datetime.strptime(ts, "%Y-%m-%d %H:%M:%S") - now).total_seconds() / 60)


def services_eta(c, inc, labels, cfg=None):
    """ETA służb (minuty, SYMULACJA) = czas do zwolnienia najbliższej jednostki (0, gdy wolna) + dojazd (odległość / stała
    prędkość, z mnożnikami z etykiet). Jednostki niedostępne pomijamy. Zwraca None bez pozycji zgłoszenia lub floty."""
    cfg = cfg or rules.load_rules()
    if inc["lat"] is None or inc["lon"] is None:
        return None
    unit_type = rules.service_unit_type(labels, cfg)
    default_busy = cfg.get("eta_symulacja", {}).get("domyslna_zajetosc_min", 30)
    best = None
    for u in _rows(c, "SELECT * FROM units WHERE type=? AND status<>'niedostepna' AND lat IS NOT NULL AND lon IS NOT NULL", (unit_type,)):
        wait = 0.0 if u["status"] == "wolna" else (_minutes_until(u["free_at"]) if u["free_at"] else default_busy)
        eta = rules.estimate_eta("sluzby", distance_km(inc["lat"], inc["lon"], u["lat"], u["lon"]), labels, wait, cfg)
        if best is None or eta < best["eta_min"]:
            best = {"eta_min": eta, "unit": u["callsign"], "unit_type": unit_type, "wait_min": round(wait, 1)}
    return best


def volunteer_eta(c, inc, labels, cfg=None):
    """ETA najbliższego kwalifikującego się wolontariusza (symulacja). Liczymy też tych, którzy już dostali to zadanie,
    żeby ponowna ocena nie zmieniała scenariusza. Zwraca None bez pozycji lub kandydatów."""
    cfg = cfg or rules.load_rules()
    if inc["lat"] is None or inc["lon"] is None:
        return None
    cands = find_volunteers(inc["lat"], inc["lon"], rules.required_skills(labels, cfg), limit=50, eta_for=inc["id"], c=c)
    if not cands:
        return None
    v = min(cands, key=lambda x: x["distance_km"])
    return {"eta_min": rules.estimate_eta("wolontariusz", v["distance_km"], labels, 0.0, cfg), "volunteer_id": v["id"],
            "distance_km": v["distance_km"]}


def _stored_labels(inc):
    """Etykiety zgłoszenia w formacie silnika. Etykiety ustawione przez operatora mają pewność 1.0."""
    return {axis: {"value": lab["value"], "confidence": lab.get("confidence")} for axis, lab in _j(inc["labels"], {}).items()}


def run_rules(incident_id, actor="rules", c=None):
    """Liczy ETA, uruchamia silnik reguł na zapisanych etykietach i zapisuje wynik (priorytet rośnie, nie spada;
    pola operatora zostają). Scenariusze 1-3 od razu powiadamiają wolontariuszy (chyba że operator wstrzymał).
    Zwraca {"rules": wynik silnika, "notified": [id wolontariuszy]}."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation("zgłoszenie jest zamknięte lub anulowane")
        labels = _stored_labels(inc)
        if not labels:
            raise RuleViolation("brak etykiet: nie ma czego oceniać")
        cfg = rules.load_rules()
        svc, vol = services_eta(c, inc, labels, cfg), volunteer_eta(c, inc, labels, cfg)
        eta = {"services_min": svc["eta_min"] if svc else None, "volunteer_min": vol["eta_min"] if vol else None}
        cur = (_j(inc["fields"], {}).get("priority") or {}).get("value")
        try:
            result = rules.evaluate(labels, eta=eta, current_priority=cur, cfg=cfg)
        except rules.ConfigError as e:
            raise RuleViolation(str(e))
        result["eta"] = {"services": svc, "volunteer": vol}
        precision = (_j(inc["fields"], {}).get("position_precision") or {}).get("value")
        result["eta"]["position_precision"] = precision
        if inc["lat"] is None:
            result["reasons"].append("brak pozycji zgłoszenia (adres nieznany geokoderowi): ETA i dobór wolontariuszy niedostępne")
        elif precision in geocode.APPROXIMATE:
            what = {"street": "środek ulicy", "interpolated": "numer interpolowany między znanymi", "place": "miejsce"}[precision]
            result["reasons"].append(f"pozycja przybliżona ({what}): ETA orientacyjne, do potwierdzenia adresu")
        elif svc is None:
            result["reasons"].append("brak jednostki do policzenia ETA służb")
        evaluate_incident(incident_id, None, None, None, result, actor, c=c)
        notified = []
        if result["scenario"] in SCENARIOS_WITH_VOLUNTEERS:
            notified = fill_incident(incident_id, actor, auto=True, c=c)
        return {"rules": result, "notified": notified}


def evaluate_with_rules(incident_id, summary=None, fields=None, labels=None, actor="ai", c=None):
    """POST /incidents/{id}/evaluate bez `result`: zapisuje streszczenie, pola i etykiety z potoku AI, a potem backend sam
    liczy ETA i reguły (jedno miejsce prawdy, bez liczenia po stronie klienta). Bez etykiet tylko zapisuje."""
    with _use(c) as c:
        _begin(c)
        out = evaluate_incident(incident_id, summary, fields, labels, None, actor, c=c)
        if _stored_labels(_raw_incident(c, incident_id)):
            out.update(run_rules(incident_id, "rules", c=c))
            out["version"] = _raw_incident(c, incident_id)["version"]
        return out


def set_load(action, unit_type="karetka", busy_min=25, actor="operator", c=None):
    """Symulacja obciążenia floty (scena C): 'increase' zajmuje wolne jednostki danego typu na `busy_min` minut
    (status 'wyslana' bez zgłoszenia i z free_at), 'reset' zwalnia tylko takie sztucznie zajęte jednostki.
    Prawdziwe wysyłki (z incident_id) zostają nietknięte. Po zmianie trzeba ponownie ocenić zgłoszenia (reevaluate)."""
    if action not in ("increase", "reset"):
        raise RuleViolation("action: increase | reset")
    if unit_type not in rules.UNIT_TYPES:
        raise RuleViolation(f"type: {rules.UNIT_TYPES}")
    if isinstance(busy_min, bool) or not isinstance(busy_min, (int, float)) or not 0 < busy_min <= 240:
        raise RuleViolation("busy_min: liczba z zakresu (0, 240]")
    with _use(c) as c:
        _begin(c)
        if action == "increase":
            ids = [u["id"] for u in _rows(c, "SELECT id FROM units WHERE type=? AND status='wolna'", (unit_type,))]
            for uid in ids:
                c.execute("UPDATE units SET status='wyslana', incident_id=NULL, free_at=? WHERE id=?", (_now(busy_min), uid))
        else:
            ids = [u["id"] for u in _rows(c, "SELECT id FROM units WHERE type=? AND status='wyslana' AND incident_id IS NULL "
                                              "AND free_at IS NOT NULL", (unit_type,))]
            for uid in ids:
                c.execute("UPDATE units SET status='wolna', free_at=NULL WHERE id=?", (uid,))
        audit(c, actor, "set_load", {"action": action, "type": unit_type, "busy_min": busy_min}, {"units": ids})
        return {"units_changed": ids, "counts": unit_counts(c)}


def cancel_incident(incident_id, reason, actor, c=None):
    """Anulowanie bez usuwania z bazy; powód obowiązkowy."""
    if not (reason or "").strip():
        raise RuleViolation("anulowanie wymaga powodu")
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation(f"zgłoszenie już {inc['status']}")
        c.execute("UPDATE incidents SET status='anulowane', cancel_reason=?, closed_at=? WHERE id=?",
                  (reason, _now(), incident_id))
        _abort_assignments(c, incident_id, "Zgłoszenie anulowane. Dziękujemy, zadanie nieaktualne.")
        _release_units(c, incident_id)
        _bump(c, incident_id)
        audit(c, actor, "cancel_incident", {"id": incident_id}, None, reason)


def close_incident(incident_id, actor, approved_by=None, by_volunteer_sms=False, c=None):
    """Zamknięcie zawsze wymaga zgody człowieka (approved_by). Jedyny wyjątek: by_volunteer_sms=True, czyli KONIEC od
    ostatniego wolontariusza w scenariuszu 1 lub 3 (zgłoszenie tylko dla wolontariuszy). Jeśli do takiego zgłoszenia
    przypisano jednostki służb, SMS nie zamyka go i nie rzuca błędu: zostaje sugestia dla operatora.
    Zwraca True, gdy zgłoszenie zostało zamknięte."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation(f"zgłoszenie już {inc['status']}")
        if not approved_by:
            if not (by_volunteer_sms and _scenario(inc) in VOLUNTEER_ONLY_SCENARIOS):
                raise ApprovalRequired("zamknięcie zgłoszenia wymaga zgody operatora")
            has_units = c.execute("SELECT COUNT(*) FROM units WHERE incident_id=?", (incident_id,)).fetchone()[0] > 0
            if has_units or inc["units_approved"]:
                _add_suggestion(c, incident_id, "status", "zakonczone",
                                "Wolontariusze zakończyli zadanie, ale do zgłoszenia przypisano jednostki służb; "
                                "zamknięcie decyduje operator")
                audit(c, actor, "close_incident", {"id": incident_id}, {"closed": False, "reason": "jednostki służb"})
                return False
        c.execute("UPDATE incidents SET status='zakonczone', closed_at=? WHERE id=?", (_now(), incident_id))
        _abort_assignments(c, incident_id, "Zgłoszenie zamknięte. Dziękujemy za pomoc!")
        _release_units(c, incident_id)
        _bump(c, incident_id)
        audit(c, actor, "close_incident", {"id": incident_id, "approved_by": approved_by, "by_volunteer_sms": by_volunteer_sms},
              {"closed": True})
        return True


def _release_units(c, incident_id):
    c.execute("UPDATE units SET status='powrot', incident_id=NULL WHERE incident_id=? AND status IN ('wyslana','na_miejscu')",
              (incident_id,))


def _abort_assignments(c, incident_id, sms_text):
    for a in _rows(c, "SELECT a.*, v.phone FROM assignments a JOIN volunteers v ON v.id=a.volunteer_id "
                      "WHERE a.incident_id=? AND a.status IN ('proponowany','powiadomiony','zgoda','w_toku')", (incident_id,)):
        c.execute("UPDATE assignments SET status='przerwany', finished_at=? WHERE id=?", (_now(), a["id"]))
        if a["status"] != "proponowany":
            log_sms("out", "wolontariusz", a["phone"], sms_text, a["volunteer_id"], incident_id, a["id"], c=c)


# ---------------------------------------------------------------- jednostki
def list_units(type=None, status=None, c=None):
    where, args = [], []
    for k, v in (("type", type), ("status", status)):
        if v:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM units" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id", args)


def unit_counts(c=None):
    """{'karetka': {'wolna': 4, ...}, ...}; liczy baza (widok unit_counts)."""
    with _use(c) as c:
        out = {}
        for r in c.execute("SELECT type,status,n FROM unit_counts"):
            out.setdefault(r["type"], {})[r["status"]] = r["n"]
        return out


def get_resources(c=None):
    """GET /resources: flota i liczniki."""
    return {"units": list_units(c=c), "counts": unit_counts(c)}


def dispatch_units(incident_id, unit_ids, approved_by, actor, c=None):
    """Wysłanie jednostek: tylko ze zgodą człowieka."""
    if not approved_by:
        raise ApprovalRequired("wysłanie jednostek wymaga zgody operatora")
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        if inc["status"] in TERMINAL_INCIDENT:
            raise RuleViolation("zgłoszenie jest zamknięte lub anulowane")
        for uid in unit_ids:
            u = _need(_row(c, "SELECT * FROM units WHERE id=?", (uid,)), "jednostka", uid)
            queued = u["status"] == "wyslana" and u["incident_id"] is None      # zajęta tylko w symulacji obciążenia
            if u["status"] != "wolna" and not queued:
                raise RuleViolation(f"jednostka {u['callsign']} nie jest wolna ({u['status']})")
        for uid in unit_ids:
            c.execute("UPDATE units SET status='wyslana', incident_id=? WHERE id=?", (incident_id, uid))
        c.execute("UPDATE incidents SET units_approved=1, status=CASE WHEN status IN ('nowe','ocenione') "
                  "THEN 'przydzielone' ELSE status END WHERE id=?", (incident_id,))
        _bump(c, incident_id)
        audit(c, actor, "dispatch_units", {"incident": incident_id, "units": unit_ids, "approved_by": approved_by})


def edit_dispatch(unit_id, actor, status=None, incident_id=None, free_at=None, lat=None, lon=None,
                  approved_by=None, c=None):
    """PATCH /units/{id}. Przypisanie do zgłoszenia/odwołanie wymaga zgody; sam postęp (na_miejscu, powrot,
    wolna, niedostepna) może zgłaszać symulacja."""
    statuses = ("wolna", "wyslana", "na_miejscu", "powrot", "niedostepna")
    if status and status not in statuses:
        raise RuleViolation(f"status: {statuses}")
    with _use(c) as c:
        _begin(c)
        u = _need(_row(c, "SELECT * FROM units WHERE id=?", (unit_id,)), "jednostka", unit_id)
        new_status = status or u["status"]
        reassign = (incident_id is not None and incident_id != u["incident_id"]) or \
                   (new_status == "wyslana" and u["status"] != "wyslana")
        if reassign and not approved_by:
            raise ApprovalRequired("zmiana przydziału jednostki wymaga zgody operatora")
        inc_id = incident_id if incident_id is not None else u["incident_id"]
        if new_status in ("wolna", "powrot", "niedostepna"):
            inc_id = None
        if new_status == "wyslana" and inc_id is None:
            raise RuleViolation("wysłanie wymaga incident_id")
        if inc_id is not None:
            _raw_incident(c, inc_id)
        c.execute("UPDATE units SET status=?, incident_id=?, free_at=COALESCE(?,free_at), "
                  "lat=COALESCE(?,lat), lon=COALESCE(?,lon) WHERE id=?",
                  (new_status, inc_id, free_at, lat, lon, unit_id))
        audit(c, actor, "edit_dispatch", {"unit": unit_id, "status": new_status, "incident": inc_id, "approved_by": approved_by})


# ---------------------------------------------------------------- wolontariusze
_PROFILE_FIELDS = {"name", "profile", "labels", "lat", "lon", "max_distance_km", "available", "trust_level"}


def register_volunteer(phone, actor="system", c=None, **profile):
    """SMS START: szkic profilu ('oczekuje'). Ponowny START po STOP wraca do 'oczekuje'."""
    with _use(c) as c:
        _begin(c)
        v = _row(c, "SELECT * FROM volunteers WHERE phone=?", (phone,))
        if v:
            if v["status"] == "nieaktywny":
                c.execute("UPDATE volunteers SET status='oczekuje' WHERE id=?", (v["id"],))
                audit(c, actor, "register_volunteer", {"phone": phone, "restart": True}, {"id": v["id"]})
            return v["id"]
        vid = c.execute("INSERT INTO volunteers(phone) VALUES(?)", (phone,)).lastrowid
        audit(c, actor, "register_volunteer", {"phone": phone}, {"id": vid})
        if profile:
            update_volunteer_profile(vid, actor, c=c, **profile)
        return vid


def _check_number(fields, name, lo, hi, lo_open=False):
    if name not in fields:
        return
    v = fields[name]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)             or v < lo or v > hi or (lo_open and v == lo):
        raise RuleViolation(f"{name}: liczba z zakresu {'(' if lo_open else '['}{lo}, {hi}]")


def update_volunteer_profile(volunteer_id, actor="agent", c=None, **fields):
    bad = set(fields) - _PROFILE_FIELDS
    if bad or not fields:
        raise RuleViolation(f"dozwolone pola: {sorted(_PROFILE_FIELDS)}")
    if "labels" in fields:
        unknown = set(fields["labels"]) - set(SKILLS)
        if unknown:
            raise RuleViolation(f"nieznane umiejętności: {sorted(unknown)}")
    if "trust_level" in fields and fields["trust_level"] not in (1, 2, 3):
        raise RuleViolation("trust_level: 1..3")
    _check_number(fields, "max_distance_km", 0, 100, lo_open=True)
    _check_number(fields, "lat", -90, 90)
    _check_number(fields, "lon", -180, 180)
    if "available" in fields and (isinstance(fields["available"], float) or fields["available"] not in (0, 1)):
        raise RuleViolation("available: 0 | 1")
    for k in ("profile", "labels"):
        if k in fields:
            fields[k] = _dump(fields[k])
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM volunteers WHERE id=?", (volunteer_id,)), "wolontariusz", volunteer_id)
        sets = ",".join(f"{k}=?" for k in fields)
        c.execute(f"UPDATE volunteers SET {sets} WHERE id=?", [*fields.values(), volunteer_id])
        audit(c, actor, "update_volunteer_profile", {"id": volunteer_id, **fields})


def record_consent(volunteer_id, actor="agent", c=None):
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM volunteers WHERE id=?", (volunteer_id,)), "wolontariusz", volunteer_id)
        c.execute("UPDATE volunteers SET consent_at=? WHERE id=?", (_now(), volunteer_id))
        audit(c, actor, "record_consent", {"id": volunteer_id})


def activate_volunteer(volunteer_id, actor="agent", c=None):
    """'oczekuje' -> 'aktywny'; wymaga zgody i pozycji."""
    with _use(c) as c:
        v = _need(_row(c, "SELECT * FROM volunteers WHERE id=?", (volunteer_id,)), "wolontariusz", volunteer_id)
        if not v["consent_at"]:
            raise RuleViolation("brak zgody wolontariusza")
        if v["lat"] is None or v["lon"] is None:
            raise RuleViolation("brak pozycji wolontariusza")
        c.execute("UPDATE volunteers SET status='aktywny' WHERE id=?", (volunteer_id,))
        audit(c, actor, "activate_volunteer", {"id": volunteer_id})


def _vol_parse(r):
    r["labels"], r["profile"] = _j(r["labels"], []), _j(r["profile"], {})
    return r


def get_volunteer(volunteer_id=None, phone=None, c=None):
    with _use(c) as c:
        r = _row(c, "SELECT * FROM volunteers WHERE id=?", (volunteer_id,)) if volunteer_id is not None \
            else _row(c, "SELECT * FROM volunteers WHERE phone=?", (phone,))
        return _vol_parse(r) if r else None


def list_volunteers(status=None, c=None):
    with _use(c) as c:
        rows = _rows(c, "SELECT * FROM volunteers" + (" WHERE status=?" if status else "") + " ORDER BY id",
                     [status] if status else [])
    return [_vol_parse(r) for r in rows]


def find_volunteers(lat, lon, required_skills=None, limit=10, exclude_incident=None, strict_skills=True, eta_for=None, c=None):
    """Filtr twardy w bazie + ranking punktowy (bez modelu).
    Filtr: aktywny, dostępny, zgoda, w zasięgu max_distance_km, ma wymagane umiejętności, nie ma innego zadania.
    Wynik: 0,5 x bliskość + 0,3 x zgodność umiejętności + 0,2 x zaufanie.
    eta_for=<id zgłoszenia>: tryb do liczenia ETA, więc wolontariusze z zadaniem przy TYM zgłoszeniu nadal się liczą."""
    req = set(required_skills or [])
    with _use(c) as c:
        if eta_for is not None:
            rows = _rows(c, f"""SELECT * FROM volunteers v WHERE v.status='aktywny' AND v.available=1
                                AND v.consent_at IS NOT NULL AND v.lat IS NOT NULL
                                AND v.id NOT IN (SELECT volunteer_id FROM assignments
                                                 WHERE status IN {_in(ACTIVE_ASSIGNMENT)} AND incident_id<>?)""",
                         (*ACTIVE_ASSIGNMENT, eta_for))
        else:
            rows = _rows(c, f"""SELECT * FROM volunteers v WHERE v.status='aktywny' AND v.available=1
                                AND v.consent_at IS NOT NULL AND v.lat IS NOT NULL
                                AND v.id NOT IN (SELECT volunteer_id FROM assignments WHERE status IN {_in(ACTIVE_ASSIGNMENT)})
                                AND v.id NOT IN (SELECT volunteer_id FROM assignments WHERE incident_id=?)""",
                         (*ACTIVE_ASSIGNMENT, exclude_incident if exclude_incident is not None else -1))
    out = []
    for v in rows:
        _vol_parse(v)
        d = distance_km(lat, lon, v["lat"], v["lon"])
        reach = max(v["max_distance_km"], 0.1)          # stare/błędne dane (0) nie mogą dzielić przez zero
        if d > reach:
            continue
        match = len(req & set(v["labels"])) / len(req) if req else 1.0
        if strict_skills and match < 1.0:
            continue
        prox = max(0.0, 1 - d / reach)
        v["distance_km"] = round(d, 2)
        v["score"] = round(0.5 * prox + 0.3 * match + 0.2 * (v["trust_level"] - 1) / 2, 3)
        out.append(v)
    return sorted(out, key=lambda v: (-v["score"], v["distance_km"]))[:limit]


# ---------------------------------------------------------------- przydziały i cykl SMS
def _volunteer_gate(inc):
    """Powód, dla którego nie wolno teraz powiadamiać wolontariuszy (albo None)."""
    if inc["status"] in TERMINAL_INCIDENT:
        return "zgłoszenie jest zamknięte lub anulowane"
    if inc["volunteers_paused"]:
        return "operator wstrzymał wolontariuszy"
    if _scenario(inc) not in SCENARIOS_WITH_VOLUNTEERS:
        return "scenariusz nie przewiduje wolontariuszy (brak scenariusza lub 4: tylko służby)"
    return None


@functools.lru_cache(maxsize=None)
def _sms_config():
    with open(pathlib.Path(__file__).resolve().parents[1] / "config" / "sms_warnings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def _kind(inc):
    f = _j(inc["fields"], {}).get("kind")
    return f["value"] if f else None


def _task_sms(inc):
    """SMS z zadaniem. Ostrzeżenie zależy od rodzaju zdarzenia (config/sms_warnings.yaml), domyślnie brak."""
    cfg, kind = _sms_config(), _kind(inc)
    title = inc["short"] or inc["summary"] or cfg["kind_names"].get(kind) or "pomoc"
    where = inc["address"] or "okolica zgłoszenia"
    text = f"Zadanie: {title}. Miejsce: {where}. Odpisz TAK (przyjmuję) lub NIE."
    warning = (cfg.get("warnings") or {}).get(kind)
    return f"{text} {warning}" if warning else text


def notify_volunteers(incident_id, volunteer_ids, actor, c=None):
    """POST /incidents/{id}/volunteers/notify. Automatyczne w scenariuszach 1-3; operator może wstrzymać."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        why = _volunteer_gate(inc)
        if why:
            raise RuleViolation(why)
        sent = []
        for vid in volunteer_ids:
            v = _need(_row(c, "SELECT * FROM volunteers WHERE id=?", (vid,)), "wolontariusz", vid)
            if v["status"] != "aktywny" or not v["consent_at"]:
                raise RuleViolation(f"wolontariusz {vid} nie jest aktywny lub nie ma zgody")
            if c.execute("SELECT 1 FROM assignments WHERE incident_id=? AND volunteer_id=?", (incident_id, vid)).fetchone():
                continue
            d = distance_km(inc["lat"], inc["lon"], v["lat"], v["lon"]) \
                if inc["lat"] is not None and v["lat"] is not None else None
            now = _now()
            aid = c.execute("""INSERT INTO assignments(incident_id,volunteer_id,status,distance_km,proposed_at,notified_at)
                               VALUES(?,?,'powiadomiony',?,?,?)""", (incident_id, vid, d, now, now)).lastrowid
            log_sms("out", "wolontariusz", v["phone"], _task_sms(inc), vid, incident_id, aid, c=c)
            sent.append(vid)
        audit(c, actor, "notify_volunteers", {"incident": incident_id, "volunteers": volunteer_ids}, {"notified": sent})
        return sent


def fill_incident(incident_id, actor="system", auto=True, c=None):
    """Dobiera i powiadamia tylu kandydatów, ilu brakuje do volunteers_needed (+ EXTRA_CANDIDATES).
    auto=True: gdy nie wolno (wstrzymane, scenariusz 4, brak danych) po cichu zwraca []."""
    with _use(c) as c:
        _begin(c)
        inc = _raw_incident(c, incident_id)
        why = _volunteer_gate(inc)
        if not why and (inc["lat"] is None or inc["volunteers_needed"] <= 0):
            why = "brak pozycji zgłoszenia lub volunteers_needed"
        if why:
            if auto:
                return []
            raise RuleViolation(why)
        in_flight = c.execute("SELECT COUNT(*) FROM assignments WHERE incident_id=? AND status IN ('powiadomiony','zgoda','w_toku')",
                              (incident_id,)).fetchone()[0]
        done = c.execute("SELECT COUNT(*) FROM assignments WHERE incident_id=? AND status='zakonczony'", (incident_id,)).fetchone()[0]
        missing = inc["volunteers_needed"] + EXTRA_CANDIDATES - in_flight - done        # zakończeni też się liczą do obsady
        if missing <= 0:
            return []
        skills = _j(inc["evaluation"], {}).get("skills_required", [])
        cands = find_volunteers(inc["lat"], inc["lon"], skills, missing, exclude_incident=incident_id, c=c)
        return notify_volunteers(incident_id, [v["id"] for v in cands], actor, c) if cands else []


def list_assignments(incident_id=None, volunteer_id=None, status=None, c=None):
    where, args = [], []
    for k, v in (("incident_id", incident_id), ("volunteer_id", volunteer_id), ("status", status)):
        if v is not None:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM assignments" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id", args)


def start_assignment(assignment_id, actor="system", c=None):
    """zgoda -> w_toku (np. gdy wolontariusz dotarł; wywołuje symulacja lub operator)."""
    with _use(c) as c:
        _begin(c)
        a = _need(_row(c, "SELECT * FROM assignments WHERE id=?", (assignment_id,)), "przydział", assignment_id)
        if a["status"] != "zgoda":
            raise RuleViolation(f"przydział w stanie {a['status']}, oczekiwano zgoda")
        c.execute("UPDATE assignments SET status='w_toku', started_at=? WHERE id=?", (_now(), assignment_id))
        c.execute("UPDATE incidents SET status='w_toku' WHERE id=? AND status IN ('nowe','ocenione','przydzielone')", (a["incident_id"],))
        _bump(c, a["incident_id"])
        audit(c, actor, "start_assignment", {"id": assignment_id})


def expire_unanswered(now=None, actor="system", c=None):
    """Brak odpowiedzi przez ANSWER_TTL_MIN => 'brak_odpowiedzi' i kolejny kandydat. Zwraca id zgłoszeń."""
    now_dt = datetime.strptime(now, "%Y-%m-%d %H:%M:%S") if now else datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = _ts(now_dt - timedelta(minutes=ANSWER_TTL_MIN))
    with _use(c) as c:
        _begin(c)
        rows = _rows(c, "SELECT id,incident_id FROM assignments WHERE status='powiadomiony' AND notified_at<=?", (cutoff,))
        for r in rows:
            c.execute("UPDATE assignments SET status='brak_odpowiedzi', answered_at=? WHERE id=?", (_ts(now_dt), r["id"]))
        ids = sorted({r["incident_id"] for r in rows})
        if rows:
            audit(c, actor, "expire_unanswered", {"assignments": [r["id"] for r in rows]})
        for iid in ids:
            fill_incident(iid, actor, auto=True, c=c)
        return ids


# ---------------------------------------------------------------- SMS
def log_sms(direction, channel, phone, body, volunteer_id=None, incident_id=None, assignment_id=None, c=None):
    with _use(c) as c:
        return c.execute("""INSERT INTO sms(direction,channel,phone,body,volunteer_id,incident_id,assignment_id)
                            VALUES(?,?,?,?,?,?,?)""",
                         (direction, channel, phone, body, volunteer_id, incident_id, assignment_id)).lastrowid


def list_sms(phone=None, incident_id=None, channel=None, limit=100, c=None):
    where, args = [], []
    for k, v in (("phone", phone), ("incident_id", incident_id), ("channel", channel)):
        if v is not None:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM sms" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?",
                     [*args, limit])


def handle_sms(phone, text, channel, c=None):
    """POST /sms/inbound: {od, tekst, kanał}. Kanał 'wolontariusz' nigdy nie tworzy zgłoszeń."""
    if channel not in ("wolontariusz", "obywatel"):
        raise RuleViolation("kanał: wolontariusz | obywatel")
    text = (text or "").strip()
    with _use(c) as c:
        _begin(c)
        if channel == "obywatel":
            if not text:
                raise RuleViolation("pusty SMS")
            res = ingest_transcript(text, source="sms", reporter_phone=phone, actor="sms", c=c)
            log_sms("in", "obywatel", phone, text, incident_id=res["incident_id"], c=c)
            log_sms("out", "obywatel", phone, "Zgłoszenie przyjęte. Pomoc zostanie zorganizowana.",
                    incident_id=res["incident_id"], c=c)
            return {"changed": True, **res}
        return _volunteer_sms(c, phone, text)


def _reply(c, v, body, incident_id=None, assignment_id=None):
    log_sms("out", "wolontariusz", v["phone"], body, v["id"], incident_id, assignment_id, c=c)


# pierwsze słowo SMS-a, z pominięciem interpunkcji i spacji z przodu
_CMD_RE = re.compile(r"^\W*([A-Za-zĄĆĘŁŃÓŚŹŻąćęłńóśźż]+)")


def _set_reg_step(c, v, step):
    prof = _j(v["profile"], {})
    if step is None:
        prof.pop("reg_step", None)
    else:
        prof["reg_step"] = step
    c.execute("UPDATE volunteers SET profile=? WHERE id=?", (_dump(prof), v["id"]))


def _registration_sms(c, v, text, cmd):
    """Krok rejestracji (registration.py): zgoda -> pytania zamknięte (profil regułami) -> pytanie otwarte -> aktywacja.
    Krok w profile.reg_step; profil bez kroku (np. sprzed tej zmiany) zaczyna od zgody."""
    prof = _j(v["profile"], {})
    step = prof.get("reg_step", 0)
    who = f"volunteer:{v['id']}"
    if step == 0:
        if cmd == "TAK":
            record_consent(v["id"], who, c=c)
            _set_reg_step(c, v, 1)
            _reply(c, v, f"Dziękujemy. {len(reg.QUESTIONS)} krótkich pytań. {reg.question(1)}")
            return {"changed": True, "registration_step": 1}
        if cmd == "NIE":
            c.execute("UPDATE volunteers SET status='nieaktywny' WHERE id=?", (v["id"],))
            _set_reg_step(c, v, None)
            _reply(c, v, reg.CONSENT_NO)
            return {"changed": True, "volunteer_status": "nieaktywny"}
        _reply(c, v, reg.CONSENT)
        return {"changed": False, "registration_step": 0}
    if step <= len(reg.QUESTIONS):
        letters = reg.parse_letters(step, text)
        if not letters:
            _reply(c, v, f"Odpowiedz literą. {reg.question(step)}")
            return {"changed": False, "registration_step": step}
        change = reg.apply_answer(step, letters)
        fields = {"profile": {**prof, **change["profile"], "reg_step": step + 1}}
        if change["skills"]:
            fields["labels"] = sorted(set(_j(v["labels"], []) + change["skills"]))
        if "max_distance_km" in change:
            fields["max_distance_km"] = change["max_distance_km"]
        update_volunteer_profile(v["id"], who, c=c, **fields)
        _reply(c, v, reg.question(step + 1))
        return {"changed": True, "registration_step": step + 1}
    place = reg.find_district(text)
    if not place:
        _reply(c, v, reg.OPEN_RETRY)
        return {"changed": False, "registration_step": step}
    prof = {k: x for k, x in prof.items() if k != "reg_step"}
    update_volunteer_profile(v["id"], who, c=c, profile={**prof, "uwagi": (text or "").strip(), "rejon": place["name"]},
                             lat=place["lat"], lon=place["lon"])
    activate_volunteer(v["id"], who, c=c)
    _reply(c, v, reg.DONE)
    return {"changed": True, "volunteer_status": "aktywny"}


def _volunteer_sms(c, phone, text):
    # Ograniczenie PoC: pole `kanal` w SMS-ie jest deklaracją nadawcy i nie jest sprawdzane względem numeru
    # (numer wolontariusza może wysłać SMS jako 'obywatel'). W produkcji kanał wynika z numeru docelowego bramki.
    m = _CMD_RE.match(text or "")
    cmd = m.group(1).upper() if m else ""             # "Tak, jadę", "tak." i "TAK!" to wszystko TAK
    v = _row(c, "SELECT * FROM volunteers WHERE phone=?", (phone,))
    log_sms("in", "wolontariusz", phone, text, v["id"] if v else None, c=c)
    if cmd == "START":
        vid = register_volunteer(phone, actor="sms", c=c)
        v = _row(c, "SELECT * FROM volunteers WHERE id=?", (vid,))
        if v["status"] == "oczekuje":                   # nowy numer albo powrót po STOP: rejestracja od zgody
            _set_reg_step(c, v, 0)
            _reply(c, v, reg.CONSENT)
        else:
            _reply(c, v, "Jesteś już zarejestrowany. Komendy: TAK, NIE, KONIEC, PROBLEM, STOP.")
        return {"changed": True, "volunteer_id": vid, "volunteer_status": v["status"]}
    if not v:
        return {"changed": False}                   # numer niezarejestrowany: nic się nie zmienia
    if cmd == "STOP":
        c.execute("UPDATE volunteers SET status='nieaktywny' WHERE id=?", (v["id"],))
        touched = _rows(c, "SELECT DISTINCT incident_id FROM assignments WHERE volunteer_id=? AND status IN ('powiadomiony','zgoda','w_toku')",
                        (v["id"],))
        c.execute("UPDATE assignments SET status='przerwany', finished_at=? WHERE volunteer_id=? AND status IN ('powiadomiony','zgoda','w_toku')",
                  (_now(), v["id"]))
        for t in touched:
            fill_incident(t["incident_id"], "system", auto=True, c=c)
        audit(c, f"volunteer:{v['id']}", "sms_STOP", {})
        return {"changed": True, "volunteer_status": "nieaktywny"}
    if v["status"] == "oczekuje":
        return _registration_sms(c, v, text, cmd)
    if cmd not in ("TAK", "NIE", "KONIEC", "PROBLEM"):
        _reply(c, v, "Nie rozumiem. Odpisz TAK, NIE, KONIEC, PROBLEM lub STOP.")
        return {"changed": False}
    want = ("powiadomiony",) if cmd in ("TAK", "NIE") else ("zgoda", "w_toku")
    a = _row(c, f"SELECT * FROM assignments WHERE volunteer_id=? AND status IN {_in(want)} ORDER BY id DESC LIMIT 1",
             (v["id"], *want))
    if not a:
        return {"changed": False}
    iid, now = a["incident_id"], _now()
    inc = _raw_incident(c, iid)
    who = f"volunteer:{v['id']}"
    if cmd == "TAK":
        c.execute("UPDATE assignments SET status='zgoda', answered_at=? WHERE id=?", (now, a["id"]))
        _reply(c, v, f"Dziękujemy! {_task_sms(inc)}", iid, a["id"])
        accepted = c.execute("SELECT COUNT(*) FROM assignments WHERE incident_id=? AND status IN ('zgoda','w_toku')", (iid,)).fetchone()[0]
        c.execute("UPDATE incidents SET status='przydzielone' WHERE id=? AND status IN ('nowe','ocenione')", (iid,))   # już pierwsza zgoda = ktoś jedzie
        if inc["volunteers_needed"] and accepted >= inc["volunteers_needed"]:
            for o in _rows(c, "SELECT a.id,a.volunteer_id,v.phone FROM assignments a JOIN volunteers v ON v.id=a.volunteer_id "
                              "WHERE a.incident_id=? AND a.status='powiadomiony'", (iid,)):
                c.execute("UPDATE assignments SET status='przerwany', finished_at=? WHERE id=?", (now, o["id"]))
                log_sms("out", "wolontariusz", o["phone"], "Zadanie zostało już obsadzone. Dziękujemy za gotowość!",
                        o["volunteer_id"], iid, o["id"], c=c)
            c.execute("UPDATE incidents SET status='przydzielone' WHERE id=? AND status IN ('nowe','ocenione')", (iid,))
        res = {"state": "zgoda"}
    elif cmd == "NIE":
        c.execute("UPDATE assignments SET status='odmowa', answered_at=? WHERE id=?", (now, a["id"]))
        _reply(c, v, "Dziękujemy za odpowiedź.", iid, a["id"])
        res = {"state": "odmowa", "next": fill_incident(iid, "system", auto=True, c=c)}
    elif cmd == "KONIEC":
        c.execute("UPDATE assignments SET status='zakonczony', finished_at=? WHERE id=?", (now, a["id"]))
        _reply(c, v, "Dziękujemy! Zadanie zamknięte.", iid, a["id"])
        res = {"state": "zakonczony"}
        left = c.execute("SELECT COUNT(*) FROM assignments WHERE incident_id=? AND status IN ('proponowany','powiadomiony','zgoda','w_toku')",
                         (iid,)).fetchone()[0]
        done = c.execute("SELECT COUNT(*) FROM assignments WHERE incident_id=? AND status='zakonczony'", (iid,)).fetchone()[0]
        needed = max(inc["volunteers_needed"], 1)
        if _scenario(inc) in VOLUNTEER_ONLY_SCENARIOS and not left and done < needed:
            # jeden KONIEC nie zamyka zgłoszenia, które potrzebuje więcej osób: szukamy kolejnych, a gdy ich nie ma, sprawa wraca do operatora
            more = fill_incident(iid, "system", auto=True, c=c)
            res["next"] = more
            if not more:
                _add_suggestion(c, iid, "status", "zakonczone",
                                f"Zakończyło {done} z {needed} wolontariuszy, brak kolejnych kandydatów; operator decyduje o zamknięciu")
        elif _scenario(inc) in VOLUNTEER_ONLY_SCENARIOS and not left:
            if close_incident(iid, who, by_volunteer_sms=True, c=c):      # tylko wolontariusze: zamyka KONIEC
                res["incident_closed"] = True
        elif _scenario(inc) == 2:
            _add_suggestion(c, iid, "status", "zakonczone",
                            "Wolontariusz zakończył zadanie; zamknięcie zgłoszenia ze służbami decyduje operator")
    else:  # PROBLEM
        c.execute("UPDATE assignments SET status='przerwany', finished_at=? WHERE id=?", (now, a["id"]))
        c.execute("UPDATE incidents SET status='ocenione', volunteers_paused=1 WHERE id=?", (iid,))
        _add_suggestion(c, iid, "status", "ocenione",
                        f"PROBLEM od wolontariusza {v['id']}: sytuacja gorsza niż opisana, zgłoszenie wraca do operatora")
        _reply(c, v, "Przyjęliśmy zgłoszenie problemu. Operator został powiadomiony. Zachowaj bezpieczeństwo.", iid, a["id"])
        res = {"state": "przerwany", "escalated": True}
    _bump(c, iid)
    audit(c, who, f"sms_{cmd}", {"assignment": a["id"], "incident": iid}, res)
    return {"changed": True, "incident_id": iid, "assignment_id": a["id"], **res}
