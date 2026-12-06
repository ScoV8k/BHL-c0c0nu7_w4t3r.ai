"""Warstwa zapytań: wąskie, walidowane funkcje na bazie. Używa jej API (main.py), więc dashboard
i agent mają jedną ścieżkę zapisu. Żadnego SQL od modelu.

Zasady wymuszane tutaj (nie w modelu):
- podniesienie priorytetu: od razu; obniżenie, wysyłka jednostek/wolontariuszy, zamknięcie
  incydentu ze służbami: tylko przez `approvals` (decide_approval = człowiek),
- każdy zapis trafia do audit_log w tej samej transakcji,
- liczniki jednostek liczy baza (widok unit_counts).

Każda funkcja przyjmuje opcjonalne `c` (otwarte połączenie), żeby dało się je składać w jedną transakcję.
"""
import contextlib, json, math
from datetime import datetime, timedelta, timezone
from . import db

HAZARDS = {"water", "fire_smoke", "gas", "electric", "collapse", "medical", "supplies", "property", "info"}
INCIDENT_STATUSES = ["new", "analysis", "assigned", "in_progress", "done"]
OVERBOOK = 1.0            # zaproszenia = potrzebna liczba x 1,0
INVITE_TTL_MIN = 10       # brak odpowiedzi -> kolejna fala
SMS_COMMANDS = {"START", "TAK", "NIE", "JESTEM", "KONIEC", "POMOC", "STOP"}


class NotFound(LookupError): pass
class RuleViolation(ValueError): pass


def _now(offset_min=0):
    return (datetime.now(timezone.utc) + timedelta(minutes=offset_min)).strftime("%Y-%m-%d %H:%M:%S")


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


def audit(c, actor, tool, args=None, result=None, ok=True):
    c.execute("INSERT INTO audit_log(actor,tool,args,result,ok) VALUES(?,?,?,?,?)",
              (actor, tool, json.dumps(args, ensure_ascii=False, default=str),
               json.dumps(result, ensure_ascii=False, default=str), int(ok)))


def list_audit(limit=100, tool=None, c=None):
    with _use(c) as c:
        if tool:
            return _rows(c, "SELECT * FROM audit_log WHERE tool=? ORDER BY id DESC LIMIT ?", (tool, limit))
        return _rows(c, "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


def distance_m(lat1, lon1, lat2, lon2):
    """Haversine w metrach."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


# ---------------------------------------------------------------- rozmowy
def create_call(caller_phone=None, audio_path=None, actor="system", c=None):
    with _use(c) as c:
        cid = c.execute("INSERT INTO calls(caller_phone,audio_path) VALUES(?,?)", (caller_phone, audio_path)).lastrowid
        audit(c, actor, "create_call", {"caller_phone": caller_phone}, {"id": cid})
        return cid


def add_chunk(call_id, seq, text, actor="system", c=None):
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM calls WHERE id=?", (call_id,)), "rozmowa", call_id)
        cur = c.execute("INSERT OR REPLACE INTO transcript_chunks(call_id,seq,text) VALUES(?,?,?)", (call_id, seq, text))
        audit(c, actor, "add_chunk", {"call_id": call_id, "seq": seq}, {"id": cur.lastrowid})
        return cur.lastrowid


def get_transcript(call_id, c=None):
    with _use(c) as c:
        rows = _rows(c, "SELECT text FROM transcript_chunks WHERE call_id=? ORDER BY seq", (call_id,))
        return " ".join(r["text"] for r in rows)


def end_call(call_id, actor="system", c=None):
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM calls WHERE id=?", (call_id,)), "rozmowa", call_id)
        c.execute("UPDATE calls SET ended_at=? WHERE id=?", (_now(), call_id))
        audit(c, actor, "end_call", {"call_id": call_id})


def set_call_summary(call_id, summary, actor="agent", c=None):
    """Podsumowanie rozmowy (jedno pole tekstowe, nadpisywane w miarę napływu fragmentów)."""
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM calls WHERE id=?", (call_id,)), "rozmowa", call_id)
        c.execute("UPDATE calls SET summary=? WHERE id=?", (summary, call_id))
        audit(c, actor, "set_call_summary", {"call_id": call_id, "len": len(summary or "")})


def get_call(call_id, c=None):
    with _use(c) as c:
        return _need(_row(c, "SELECT * FROM calls WHERE id=?", (call_id,)), "rozmowa", call_id)


# ---------------------------------------------------------------- zgłoszenia
_REPORT_FIELDS = {"raw_text", "summary", "address", "lat", "lon", "geo_confidence", "hazard", "victims"}


def create_report(source, call_id=None, reporter_phone=None, actor="system", c=None, **fields):
    if source not in ("call", "sms"):
        raise RuleViolation("source: call | sms")
    bad = set(fields) - _REPORT_FIELDS
    if bad:
        raise RuleViolation(f"nieznane pola: {sorted(bad)}")
    if fields.get("hazard") and fields["hazard"] not in HAZARDS:
        raise RuleViolation(f"hazard poza listą: {fields['hazard']}")
    with _use(c) as c:
        cols = ["source", "call_id", "reporter_phone", *fields]
        vals = [source, call_id, reporter_phone, *fields.values()]
        rid = c.execute(f"INSERT INTO reports({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals).lastrowid
        audit(c, actor, "create_report", {"source": source, **fields}, {"id": rid})
        return rid


def get_report(report_id, c=None):
    with _use(c) as c:
        return _need(_row(c, "SELECT * FROM reports WHERE id=?", (report_id,)), "zgłoszenie", report_id)


def list_reports(incident_id=None, unassigned=False, limit=200, c=None):
    with _use(c) as c:
        if unassigned:
            return _rows(c, "SELECT * FROM reports WHERE incident_id IS NULL ORDER BY id DESC LIMIT ?", (limit,))
        if incident_id is not None:
            return _rows(c, "SELECT * FROM reports WHERE incident_id=? ORDER BY id", (incident_id,))
        return _rows(c, "SELECT * FROM reports ORDER BY id DESC LIMIT ?", (limit,))


def update_report(report_id, actor="dispatcher", c=None, **fields):
    """Poprawka pól przez operatora."""
    bad = set(fields) - _REPORT_FIELDS
    if bad or not fields:
        raise RuleViolation(f"dozwolone pola: {sorted(_REPORT_FIELDS)}")
    with _use(c) as c:
        get_report(report_id, c)
        sets = ",".join(f"{k}=?" for k in fields)
        c.execute(f"UPDATE reports SET {sets} WHERE id=?", [*fields.values(), report_id])
        audit(c, actor, "update_report", {"id": report_id, **fields})


def merge_report(report_id, incident_id, confidence=None, by="system", actor="system", c=None):
    with _use(c) as c:
        get_report(report_id, c)
        _need(_row(c, "SELECT id FROM incidents WHERE id=?", (incident_id,)), "incydent", incident_id)
        c.execute("UPDATE reports SET incident_id=?, merge_confidence=?, merged_by=? WHERE id=?",
                  (incident_id, confidence, by, report_id))
        audit(c, actor, "merge_report", {"report": report_id, "incident": incident_id, "confidence": confidence})


def unmerge_report(report_id, actor="dispatcher", c=None):
    with _use(c) as c:
        get_report(report_id, c)
        c.execute("UPDATE reports SET incident_id=NULL, merge_confidence=NULL, merged_by=NULL WHERE id=?", (report_id,))
        audit(c, actor, "unmerge_report", {"report": report_id})


def find_duplicate_candidates(lat, lon, hazard, within_m=300, within_min=60, c=None):
    """Kandydaci do deduplikacji: incydenty do 300 m, do 60 min, ten sam typ zagrożenia."""
    since = _now(-within_min)
    with _use(c) as c:
        rows = _rows(c, """SELECT * FROM incidents WHERE merged_into IS NULL AND status!='done'
                           AND hazard=? AND lat IS NOT NULL AND created_at>=?""", (hazard, since))
    out = []
    for r in rows:
        d = distance_m(lat, lon, r["lat"], r["lon"])
        if d <= within_m:
            out.append({**r, "distance_m": round(d)})
    return sorted(out, key=lambda r: r["distance_m"])


# ---------------------------------------------------------------- klasyfikacja
_Q_FIELDS = {"q1_life_threat_now", "q2_unconscious_bleeding", "q3_trapped", "q4_hazard", "q5_victims",
             "q6_vulnerable", "q7_worsening", "q8_harm_when", "q9_need", "q10_on_site"}


def save_classification(report_id, model=None, missing_fields=None, actor="agent", c=None, **answers):
    bad = set(answers) - _Q_FIELDS
    if bad:
        raise RuleViolation(f"nieznane pola: {sorted(bad)}")
    for k in ("q1_life_threat_now", "q2_unconscious_bleeding", "q3_trapped", "q6_vulnerable"):
        v = answers.get(k)
        if v is not None and not 0 <= v <= 1:
            raise RuleViolation(f"{k}: prawdopodobieństwo 0..1")
    with _use(c) as c:
        get_report(report_id, c)
        cols = ["report_id", "model", "missing_fields", *answers]
        vals = [report_id, model, json.dumps(missing_fields or []), *answers.values()]
        cid = c.execute(f"INSERT INTO classifications({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals).lastrowid
        audit(c, actor, "save_classification", {"report": report_id, **answers}, {"id": cid})
        return cid


def get_classification(report_id, c=None):
    """Najnowsza klasyfikacja zgłoszenia (lub None)."""
    with _use(c) as c:
        r = _row(c, "SELECT * FROM classifications WHERE report_id=? ORDER BY id DESC LIMIT 1", (report_id,))
        if r:
            r["missing_fields"] = json.loads(r["missing_fields"] or "[]")
        return r


# ---------------------------------------------------------------- incydenty
_INCIDENT_EDIT = {"title", "summary", "address", "lat", "lon", "hazard", "volunteers_needed", "priority_reason", "confidence"}


def create_incident(priority=4, actor="system", c=None, **fields):
    if not 1 <= priority <= 4:
        raise RuleViolation("priority 1..4")
    bad = set(fields) - _INCIDENT_EDIT
    if bad:
        raise RuleViolation(f"nieznane pola: {sorted(bad)}")
    with _use(c) as c:
        cols = ["priority", *fields]
        iid = c.execute(f"INSERT INTO incidents({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                        [priority, *fields.values()]).lastrowid
        audit(c, actor, "create_incident", {"priority": priority, **fields}, {"id": iid})
        return iid


def get_incident(incident_id, c=None):
    with _use(c) as c:
        inc = _need(_row(c, "SELECT * FROM incidents WHERE id=?", (incident_id,)), "incydent", incident_id)
        inc["reports"] = _rows(c, "SELECT id,source,summary,address,created_at FROM reports WHERE incident_id=? ORDER BY id", (incident_id,))
        inc["assignments"] = _row(c, "SELECT * FROM incident_assignment_counts WHERE incident_id=?", (incident_id,))
        return inc


def list_incidents(status=None, max_priority=None, include_merged=False, c=None):
    where, args = [], []
    if status:
        where.append("status=?"); args.append(status)
    if max_priority:
        where.append("priority<=?"); args.append(max_priority)
    if not include_merged:
        where.append("merged_into IS NULL")
    sql = "SELECT * FROM incidents" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY priority, id DESC"
    with _use(c) as c:
        return _rows(c, sql, args)


def update_incident(incident_id, actor="dispatcher", c=None, **fields):
    bad = set(fields) - _INCIDENT_EDIT
    if bad or not fields:
        raise RuleViolation(f"dozwolone pola: {sorted(_INCIDENT_EDIT)}")
    with _use(c) as c:
        get_incident(incident_id, c)
        sets = ",".join(f"{k}=?" for k in fields)
        c.execute(f"UPDATE incidents SET {sets}, updated_at=? WHERE id=?", [*fields.values(), _now(), incident_id])
        audit(c, actor, "update_incident", {"id": incident_id, **fields})


def set_status(incident_id, status, actor="dispatcher", c=None):
    """Ręczna zmiana statusu. 'done' tylko przez close_incident."""
    if status not in INCIDENT_STATUSES or status == "done":
        raise RuleViolation("status: new | analysis | assigned | in_progress (done: close_incident)")
    with _use(c) as c:
        get_incident(incident_id, c)
        c.execute("UPDATE incidents SET status=?, updated_at=? WHERE id=?", (status, _now(), incident_id))
        audit(c, actor, "set_status", {"id": incident_id, "status": status})


def set_priority(incident_id, priority, reason=None, actor="agent", c=None):
    """Podniesienie (mniejsza liczba) wykonuje się od razu. Obniżenie -> {'pending_approval': id}."""
    if not 1 <= priority <= 4:
        raise RuleViolation("priority 1..4")
    with _use(c) as c:
        inc = get_incident(incident_id, c)
        if priority < inc["priority"]:
            c.execute("UPDATE incidents SET priority=?, priority_reason=COALESCE(?,priority_reason), updated_at=? WHERE id=?",
                      (priority, reason, _now(), incident_id))
            audit(c, actor, "raise_priority", {"id": incident_id, "from": inc["priority"], "to": priority, "reason": reason})
            return {"priority": priority}
        if priority == inc["priority"]:
            return {"priority": priority}
        return {"pending_approval": request_approval("lower_priority", incident_id, {"priority": priority}, reason, actor, c)}


def set_option(incident_id, option, reason=None, actor="agent", c=None):
    """Wybór opcji 1/2/3 zawsze przez zgodę koordynatora."""
    if option not in (1, 2, 3):
        raise RuleViolation("option 1|2|3")
    with _use(c) as c:
        get_incident(incident_id, c)
        return {"pending_approval": request_approval("set_option", incident_id, {"option": option}, reason, actor, c)}


def request_close(incident_id, by="agent", actor=None, c=None):
    """Zamknięcie: opcja 3 (tylko wolontariusze) może zamknąć wolontariusz/system od razu, reszta -> zgoda."""
    actor = actor or by
    with _use(c) as c:
        inc = get_incident(incident_id, c)
        if inc["status"] == "done":
            raise RuleViolation("incydent już zamknięty")
        if inc["handling_option"] == 3 and by.startswith(("volunteer", "system")):
            _close(c, incident_id, actor)
            return {"closed": True}
        return {"pending_approval": request_approval("close_incident", incident_id, {}, None, actor, c)}


def _close(c, incident_id, actor):
    c.execute("UPDATE incidents SET status='done', closed_at=?, updated_at=? WHERE id=?", (_now(), _now(), incident_id))
    c.execute("UPDATE units SET status='free', incident_id=NULL WHERE incident_id=?", (incident_id,))
    audit(c, actor, "close_incident", {"id": incident_id})


# ---------------------------------------------------------------- jednostki
def list_units(type=None, status=None, c=None):
    where, args = [], []
    for k, v in (("type", type), ("status", status)):
        if v:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM units" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id", args)


def unit_counts(c=None):
    """{'ambulance': {'free': 4, ...}, ...}; liczy baza (widok unit_counts)."""
    with _use(c) as c:
        out = {}
        for r in c.execute("SELECT type,status,n FROM unit_counts"):
            out.setdefault(r["type"], {})[r["status"]] = r["n"]
        return out


def request_dispatch(incident_id, unit_id, actor="agent", c=None):
    """Wysyłka jednostki: zawsze przez zgodę."""
    with _use(c) as c:
        get_incident(incident_id, c)
        u = _need(_row(c, "SELECT * FROM units WHERE id=?", (unit_id,)), "jednostka", unit_id)
        if u["status"] != "free":
            raise RuleViolation(f"jednostka {u['callsign']} nie jest wolna ({u['status']})")
        return {"pending_approval": request_approval("dispatch_units", incident_id, {"unit_id": unit_id}, None, actor, c)}


def release_unit(unit_id, actor="dispatcher", c=None):
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM units WHERE id=?", (unit_id,)), "jednostka", unit_id)
        c.execute("UPDATE units SET status='free', incident_id=NULL WHERE id=?", (unit_id,))
        audit(c, actor, "release_unit", {"id": unit_id})


# ---------------------------------------------------------------- wolontariusze
def register_volunteer(phone, name=None, profile=None, skills=None, lat=None, lon=None, has_car=False,
                       consent=False, actor="system", c=None):
    """Rejestracja z ankiety SMS. Bez zgody RODO wolontariusz zostaje 'registered' i nie dostaje zaproszeń."""
    with _use(c) as c:
        ex = _row(c, "SELECT id FROM volunteers WHERE phone=?", (phone,))
        if ex:
            raise RuleViolation("numer już zarejestrowany")
        vid = c.execute("""INSERT INTO volunteers(phone,name,profile,skills,has_car,lat,lon,consent,status)
                           VALUES(?,?,?,?,?,?,?,?,?)""",
                        (phone, name, profile, json.dumps(skills or []), int(has_car), lat, lon, int(consent),
                         "active" if consent else "registered")).lastrowid
        audit(c, actor, "register_volunteer", {"phone": phone, "consent": consent}, {"id": vid})
        return vid


def get_volunteer(volunteer_id=None, phone=None, c=None):
    with _use(c) as c:
        r = _row(c, "SELECT * FROM volunteers WHERE id=?", (volunteer_id,)) if volunteer_id is not None \
            else _row(c, "SELECT * FROM volunteers WHERE phone=?", (phone,))
        if r:
            r["skills"] = json.loads(r["skills"] or "[]")
        return r


def update_volunteer_profile(volunteer_id, actor="agent", c=None, **fields):
    """Profilowanie przez agenta: tylko profil, umiejętności, lokalizacja, dostępność."""
    allowed = {"profile", "skills", "lat", "lon", "available", "has_car"}
    bad = set(fields) - allowed
    if bad or not fields:
        raise RuleViolation(f"dozwolone pola: {sorted(allowed)}")
    if "skills" in fields:
        fields["skills"] = json.dumps(fields["skills"])
    with _use(c) as c:
        _need(_row(c, "SELECT id FROM volunteers WHERE id=?", (volunteer_id,)), "wolontariusz", volunteer_id)
        sets = ",".join(f"{k}=?" for k in fields)
        c.execute(f"UPDATE volunteers SET {sets} WHERE id=?", [*fields.values(), volunteer_id])
        audit(c, actor, "update_volunteer_profile", {"id": volunteer_id, **{k: v for k, v in fields.items()}})


def nearby_volunteers(lat, lon, limit=10, skill=None, c=None):
    """Aktywni, dostępni, ze zgodą, bez już zaproszonych na aktywne zadanie; od najbliższych."""
    with _use(c) as c:
        rows = _rows(c, """SELECT v.* FROM volunteers v WHERE v.status='active' AND v.available=1 AND v.consent=1
                           AND v.lat IS NOT NULL AND v.id NOT IN
                             (SELECT volunteer_id FROM assignments WHERE state IN ('sent','confirmed','in_progress','escalated'))""")
    out = []
    for r in rows:
        r["skills"] = json.loads(r["skills"] or "[]")
        if skill and skill not in r["skills"]:
            continue
        r["distance_m"] = round(distance_m(lat, lon, r["lat"], r["lon"]))
        out.append(r)
    return sorted(out, key=lambda r: r["distance_m"])[:limit]


# ---------------------------------------------------------------- przydziały
def request_send_volunteers(incident_id, volunteer_ids=None, needed=None, actor="agent", c=None):
    """Prosi o zgodę na wysłanie zaproszeń. Bez volunteer_ids wybiera ceil(needed x 1,5) najbliższych."""
    with _use(c) as c:
        inc = get_incident(incident_id, c)
        if inc["handling_option"] == 1:
            raise RuleViolation("opcja 1 = tylko służby, bez wolontariuszy")
        if not volunteer_ids:
            n = needed or inc["volunteers_needed"]
            if not n or inc["lat"] is None:
                raise RuleViolation("brak volunteers_needed lub lokalizacji incydentu")
            volunteer_ids = [v["id"] for v in nearby_volunteers(inc["lat"], inc["lon"], math.ceil(n * OVERBOOK), c=c)]
        if not volunteer_ids:
            raise RuleViolation("brak dostępnych wolontariuszy")
        return {"pending_approval": request_approval("send_volunteers", incident_id,
                                                     {"volunteer_ids": volunteer_ids, "wave": 1}, None, actor, c)}


def _send_invites(c, incident_id, volunteer_ids, wave, actor):
    sent = []
    for vid in volunteer_ids:
        v = _row(c, "SELECT * FROM volunteers WHERE id=?", (vid,))
        if not v or v["status"] != "active" or not v["consent"]:
            continue
        cur = c.execute("""INSERT OR IGNORE INTO assignments(incident_id,volunteer_id,wave,expires_at) VALUES(?,?,?,?)""",
                        (incident_id, vid, wave, _now(INVITE_TTL_MIN)))
        if cur.rowcount:
            log_sms(c=c, direction="out", channel="volunteer", phone=v["phone"], volunteer_id=vid,
                    incident_id=incident_id, assignment_id=cur.lastrowid,
                    body="Zadanie w Twojej okolicy. Odpisz TAK (przyjmuję) lub NIE.")
            sent.append(vid)
    c.execute("UPDATE incidents SET status='assigned', updated_at=? WHERE id=? AND status IN ('new','analysis')",
              (_now(), incident_id))
    audit(c, actor, "send_volunteers", {"incident": incident_id, "wave": wave}, {"invited": sent})
    return sent


def list_assignments(incident_id=None, volunteer_id=None, state=None, c=None):
    where, args = [], []
    for k, v in (("incident_id", incident_id), ("volunteer_id", volunteer_id), ("state", state)):
        if v is not None:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM assignments" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id", args)


def expire_unanswered(now=None, actor="system", c=None):
    """Zaproszenia bez odpowiedzi po TTL -> 'unconfirmed'. Zwraca id incydentów, które potrzebują kolejnej fali."""
    now = now or _now()
    with _use(c) as c:
        rows = _rows(c, "SELECT id,incident_id FROM assignments WHERE state='sent' AND expires_at<=?", (now,))
        for r in rows:
            c.execute("UPDATE assignments SET state='unconfirmed' WHERE id=?", (r["id"],))
        if rows:
            audit(c, actor, "expire_unanswered", {"ids": [r["id"] for r in rows]})
        return sorted({r["incident_id"] for r in rows})


# Maszyna stanów wolontariusza: (stan obecny, komenda) -> nowy stan
_TRANSITIONS = {("sent", "TAK"): "confirmed", ("sent", "NIE"): "unconfirmed",
                ("confirmed", "JESTEM"): "in_progress", ("in_progress", "KONIEC"): "done",
                ("confirmed", "POMOC"): "escalated", ("in_progress", "POMOC"): "escalated"}


def handle_volunteer_sms(phone, body, c=None):
    """Kanał wolontariuszy. Nigdy nie tworzy zgłoszeń. Numer spoza bazy nic nie zmienia."""
    cmd = (body or "").strip().upper().split()[0] if (body or "").strip() else ""
    with _use(c) as c:
        v = _row(c, "SELECT * FROM volunteers WHERE phone=?", (phone,))
        log_sms(c=c, direction="in", channel="volunteer", phone=phone, body=body or "",
                command=cmd if cmd in SMS_COMMANDS else None, volunteer_id=v["id"] if v else None)
        if not v or cmd not in SMS_COMMANDS:
            return {"changed": False}
        if cmd == "STOP":
            c.execute("UPDATE volunteers SET status='stopped', available=0 WHERE id=?", (v["id"],))
            audit(c, f"volunteer:{v['id']}", "sms_STOP", {})
            return {"changed": True, "volunteer_status": "stopped"}
        if cmd == "START":
            if v["consent"]:
                c.execute("UPDATE volunteers SET status='active', available=1 WHERE id=?", (v["id"],))
                audit(c, f"volunteer:{v['id']}", "sms_START", {})
                return {"changed": True, "volunteer_status": "active"}
            return {"changed": False}
        a = _row(c, """SELECT * FROM assignments WHERE volunteer_id=? AND state IN ('sent','confirmed','in_progress')
                       ORDER BY id DESC LIMIT 1""", (v["id"],))
        new = _TRANSITIONS.get((a["state"], cmd)) if a else None
        if not new:
            return {"changed": False}
        extra = ", finished_at=?" if new == "done" else ""
        c.execute(f"UPDATE assignments SET state=?, responded_at=?{extra} WHERE id=?",
                  (new, _now(), *([_now()] if extra else []), a["id"]))
        c.execute("UPDATE incidents SET status='in_progress', updated_at=? WHERE id=? AND status IN ('new','analysis','assigned') AND ?='in_progress'",
                  (_now(), a["incident_id"], new))
        audit(c, f"volunteer:{v['id']}", f"sms_{cmd}", {"assignment": a["id"]}, {"state": new})
        return {"changed": True, "state": new, "assignment_id": a["id"], "incident_id": a["incident_id"]}


# ---------------------------------------------------------------- SMS
def log_sms(direction, channel, phone, body, command=None, volunteer_id=None, incident_id=None,
            assignment_id=None, c=None):
    with _use(c) as c:
        return c.execute("""INSERT INTO sms(direction,channel,phone,body,command,volunteer_id,incident_id,assignment_id)
                            VALUES(?,?,?,?,?,?,?,?)""",
                         (direction, channel, phone, body, command, volunteer_id, incident_id, assignment_id)).lastrowid


def list_sms(phone=None, incident_id=None, limit=100, c=None):
    where, args = [], []
    for k, v in (("phone", phone), ("incident_id", incident_id)):
        if v is not None:
            where.append(f"{k}=?"); args.append(v)
    with _use(c) as c:
        return _rows(c, "SELECT * FROM sms" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?",
                     [*args, limit])


# ---------------------------------------------------------------- zgody
def request_approval(action, incident_id, payload=None, reason=None, requested_by="agent", c=None):
    with _use(c) as c:
        aid = c.execute("INSERT INTO approvals(action,incident_id,payload,reason,requested_by) VALUES(?,?,?,?,?)",
                        (action, incident_id, json.dumps(payload or {}), reason, requested_by)).lastrowid
        audit(c, requested_by, "request_approval", {"action": action, "incident": incident_id, "payload": payload}, {"id": aid})
        return aid


def list_approvals(status="pending", c=None):
    with _use(c) as c:
        rows = _rows(c, "SELECT * FROM approvals WHERE status=? ORDER BY id", (status,)) if status \
            else _rows(c, "SELECT * FROM approvals ORDER BY id")
        for r in rows:
            r["payload"] = json.loads(r["payload"] or "{}")
        return rows


def decide_approval(approval_id, approve, decided_by, c=None):
    """Jedyne miejsce, gdzie wykonują się akcje groźne. Wywołuje człowiek (dashboard lub ACP request_permission)."""
    with _use(c) as c:
        a = _need(_row(c, "SELECT * FROM approvals WHERE id=?", (approval_id,)), "zgoda", approval_id)
        if a["status"] != "pending":
            raise RuleViolation(f"zgoda już rozstrzygnięta: {a['status']}")
        c.execute("UPDATE approvals SET status=?, decided_by=?, decided_at=? WHERE id=?",
                  ("approved" if approve else "rejected", decided_by, _now(), approval_id))
        result = {"executed": False}
        if approve:
            p, iid = json.loads(a["payload"] or "{}"), a["incident_id"]
            act = a["action"]
            if act == "lower_priority":
                c.execute("UPDATE incidents SET priority=?, priority_reason=COALESCE(?,priority_reason), updated_at=? WHERE id=?",
                          (p["priority"], a["reason"], _now(), iid))
            elif act == "set_option":
                c.execute("UPDATE incidents SET handling_option=?, updated_at=? WHERE id=?", (p["option"], _now(), iid))
            elif act == "close_incident":
                _close(c, iid, decided_by)
            elif act == "dispatch_units":
                c.execute("UPDATE units SET status='dispatched', incident_id=? WHERE id=? AND status='free'", (iid, p["unit_id"]))
                c.execute("UPDATE incidents SET status='assigned', updated_at=? WHERE id=? AND status IN ('new','analysis')", (_now(), iid))
            elif act == "send_volunteers":
                result["invited"] = _send_invites(c, iid, p["volunteer_ids"], p.get("wave", 1), decided_by)
            elif act == "merge":
                merge_report(p["report_id"], iid, p.get("confidence"), by=decided_by, actor=decided_by, c=c)
            result["executed"] = True
        audit(c, decided_by, "decide_approval", {"id": approval_id, "approve": approve, "action": a["action"]}, result)
        return result
