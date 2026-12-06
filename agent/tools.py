"""Agent tools: schema, validation and handlers that call the backend API (agent/api.py).

Two tool sets from the architecture doc ("Narzędzia agenta"), chosen by the event channel,
so a volunteer never reaches dispatcher tools. Handlers only call narrow, validated API endpoints:
the backend enforces the rules (operator fields, versions, scenario gates, human approval) and
writes the audit log. Results are trimmed to what a small model needs.
classify_report calls the basal-omni classifier directly (it does not write anything).
"""
from dataclasses import dataclass
from typing import Callable

from basal import classify as basal

from . import api

LABEL_AXES = list(basal.QUESTIONS)  # event_type, life_danger, ... (single source of truth)


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict  # JSON schema: {"properties": {...}, "required": [...]}
    handler: Callable[..., object]
    needs_approval: bool = False  # human consent (ACP session/request_permission) before running

    def schema(self) -> dict:
        """Tool definition in the format Ollama expects."""
        params = {"type": "object", "properties": self.parameters.get("properties", {}),
                  "required": self.parameters.get("required", [])}
        return {"type": "function",
                "function": {"name": self.name, "description": self.description, "parameters": params}}


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
          "array": list, "object": dict}


def validate_args(tool: Tool, args: dict) -> str | None:
    """Return an error message for the model, or None if the arguments are valid."""
    if not isinstance(args, dict):
        return "arguments must be a JSON object"
    props = tool.parameters.get("properties", {})
    missing = [k for k in tool.parameters.get("required", []) if k not in args]
    if missing:
        return f"missing required argument(s): {', '.join(missing)}"
    unknown = [k for k in args if k not in props]
    if unknown:
        return f"unknown argument(s): {', '.join(unknown)}; allowed: {', '.join(props) or 'none'}"
    for k, v in args.items():
        spec = props[k]
        t = _TYPES.get(spec.get("type"))
        # bool is a subclass of int in Python; do not accept True as an integer
        if t and (not isinstance(v, t) or (spec.get("type") in ("integer", "number") and isinstance(v, bool))):
            return f"argument '{k}' must be of type {spec['type']}"
        if "enum" in spec and v not in spec["enum"]:
            return f"argument '{k}' must be one of: {', '.join(map(str, spec['enum']))}"
    return None


def _p(type_: str, desc: str, **extra) -> dict:
    return {"type": type_, "description": desc, **extra}


def _label(value, conf: float) -> dict:
    """A label in exactly the basal.classify() output format."""
    return {"value": value, "confidence": conf, "probabilities": {}}


PRIORITIES = ["P1", "P2", "P3", "P4"]
STATUSES = ["nowe", "ocenione", "przydzielone", "w_toku", "zakonczone", "anulowane"]
UNIT_TYPES = ["karetka", "straz", "policja"]
EDITABLE_FIELDS = ["priority", "kind", "scenario", "units_needed", "address", "victims", "volunteers_needed"]
INT_FIELDS = {"scenario", "units_needed", "volunteers_needed"}
OPEN = ("nowe", "ocenione", "przydzielone", "w_toku")
REVIEW_BELOW = 0.6                  # same threshold as the rules engine ("do sprawdzenia")
APPROVER = "operator"               # who approved: the agent only runs approved tools after approve() said yes


def _val(inc: dict, key: str):
    return (inc.get("fields", {}).get(key) or {}).get("value")


def _labels(inc: dict) -> dict:
    out = {}
    for axis, lab in (inc.get("labels") or {}).items():
        conf = lab.get("confidence")
        out[axis] = {"value": lab.get("value"), "confidence": conf}
        if conf is not None and conf < REVIEW_BELOW:
            out[axis]["to_review"] = True
    return out


def _row(inc: dict) -> dict:
    """One incident line for lists."""
    return {"id": inc["id"], "status": inc["status"], "priority": _val(inc, "priority"),
            "scenario": _val(inc, "scenario"), "title": inc.get("short") or (inc.get("summary") or "")[:80] or None,
            "address": inc.get("address"), "awaiting_ai": not inc.get("labels")}


def _incident(incident_id: int) -> dict:
    return api.get(f"/incidents/{incident_id}")


def _compact(inc: dict) -> dict:
    ev = inc.get("evaluation") or {}
    return {
        "id": inc["id"], "status": inc["status"], "version": inc["version"], "source": inc.get("source"),
        "title": inc.get("short"), "summary": inc.get("summary"), "address": inc.get("address"),
        "located": inc.get("lat") is not None, "victims": inc.get("victims"),
        "priority": _val(inc, "priority"), "kind": _val(inc, "kind"), "scenario": _val(inc, "scenario"),
        "units_needed": _val(inc, "units_needed"), "volunteers_needed": inc.get("volunteers_needed"),
        "volunteers_paused": bool(inc.get("volunteers_paused")), "units_approved": bool(inc.get("units_approved")),
        "labels": _labels(inc),
        "rules": {"reasons": ev.get("reasons", []), "gap": ev.get("gap"), "skills_required": ev.get("skills_required", []),
                  "units_by_type": ev.get("units_by_type", {})},
        "volunteers": [{"id": a["volunteer_id"], "name": a.get("name") or a.get("phone"), "status": a["status"]}
                       for a in inc.get("assignments", [])],
        "units": [{"id": u["id"], "callsign": u["callsign"], "type": u["type"], "status": u["status"]}
                  for u in inc.get("units", [])],
        "notes": [x.get("note") for x in (inc.get("suggestions") or [])[-3:]],
    }


# ---------- dispatcher handlers (GET/POST/PATCH on the backend API) ----------

def list_incidents(status: str | None = None, max_priority: str | None = None):
    # GET /incidents?status=&max_priority=
    rank = PRIORITIES.index(max_priority) + 1 if max_priority else None
    return [_row(i) for i in api.get("/incidents", status=status, max_priority=rank)]


def get_incident(incident_id: int):
    # GET /incidents/{id}
    return _compact(_incident(incident_id))


def queue_summary():
    # GET /incidents (already sorted by priority_rank, then newest)
    rows = [i for i in api.get("/incidents") if i["status"] in OPEN]
    top = []
    for i in rows[:5]:
        r = _row(i)
        gap = (i.get("evaluation") or {}).get("gap") or {}
        if gap.get("eta_min") is not None and gap.get("window_min") is not None and gap["eta_min"] > gap["window_min"]:
            r["help_gap_min"] = round(gap["eta_min"] - gap["window_min"], 1)
        top.append(r)
    return {"open": len(rows), "awaiting_ai": sum(1 for i in rows if not i.get("labels")), "top": top}


def explain_priority(incident_id: int):
    # GET /incidents/{id} -> fields.priority + labels + evaluation.reasons
    i = _incident(incident_id)
    pr = i.get("fields", {}).get("priority") or {}
    return {"priority": pr.get("value"), "set_by": pr.get("source"), "labels": _labels(i),
            "reasons": (i.get("evaluation") or {}).get("reasons", [])}


def get_resource_status():
    # GET /resources (counts come from the DB view unit_counts, never from the model)
    return api.get("/resources")["counts"]


def compute_gap(incident_id: int):
    # GET /incidents/{id} -> evaluation.gap / eta (the rules engine computed it; ETA is a simulation)
    ev = _incident(incident_id).get("evaluation") or {}
    gap = ev.get("gap")
    if not gap or gap.get("window_min") is None:
        return {"gap_minutes": 0, "note": "brak okna krytycznego dla tej kategorii", "eta": ev.get("eta")}
    return {**gap, "gap_minutes": round(max(gap["eta_min"] - gap["window_min"], 0), 1)}


def _free_units(inc: dict, unit_type: str) -> list[dict]:
    units = [u for u in api.get("/resources")["units"] if u["type"] == unit_type
             and (u["status"] == "wolna" or (u["status"] == "wyslana" and u["incident_id"] is None))]
    if inc.get("lat") is not None:
        for u in units:
            u["distance_km"] = round(((u["lat"] - inc["lat"]) ** 2 + ((u["lon"] - inc["lon"]) * 0.61) ** 2) ** 0.5 * 111, 1)
        units.sort(key=lambda u: (u["status"] != "wolna", u["distance_km"]))
    return units


def suggest_units(incident_id: int):
    # rules engine result (evaluation.units_by_type) + nearest free units from GET /resources
    i = _incident(incident_id)
    ev = i.get("evaluation") or {}
    need = dict(ev.get("units_by_type") or {})
    n = _val(i, "units_needed") or 0
    if not need and n:
        need = {(ev.get("gap") or {}).get("unit") or "karetka": n}
    out = []
    for t, count in need.items():
        free = _free_units(i, t)[:count]
        out.append({"type": t, "count": count, "nearest_free": [{"callsign": u["callsign"], "distance_km": u.get("distance_km"),
                                                                "queued": u["status"] != "wolna"} for u in free]})
    return {"scenario": _val(i, "scenario"), "units": out, "already_dispatched": len(i.get("units", []))}


def suggest_followup_questions(incident_id: int):
    # from missing fields and uncertain labels of GET /incidents/{id}
    i = _incident(incident_id)
    q = []
    if not i.get("address"):
        q.append("Proszę podać dokładny adres: ulica, numer, miejscowość.")
    elif i.get("lat") is None:
        q.append("Czy może Pan/Pani doprecyzować adres (punkt orientacyjny, skrzyżowanie)?")
    if i.get("victims") is None:
        q.append("Ile osób jest poszkodowanych?")
    review = {k for k, v in _labels(i).items() if v.get("to_review")}
    asks = {"life_danger": "Czy ktoś jest nieprzytomny albo ma trudności z oddychaniem?",
            "critical_time": "Czy stan poszkodowanego się pogarsza?",
            "safe_for_volunteers": "Czy na miejscu jest ogień, prąd, gaz albo inne zagrożenie?",
            "injured_people": "Ile dokładnie osób potrzebuje pomocy?",
            "trapped": "Czy ktoś jest uwięziony albo nie może sam wyjść?"}
    q += [asks[k] for k in asks if k in review]
    return q or ["Czy sytuacja się zmieniła od początku rozmowy?"]


def update_incident_field(incident_id: int, field: str, value: str, version: int):
    # PATCH /incidents/{id} {pole, wartosc, zrodlo: "ai", wersja}; API refuses to overwrite operator fields
    v: object = value
    if field in INT_FIELDS:
        v = int(value)
    try:
        return api.patch(f"/incidents/{incident_id}", {"pole": field, "wartosc": v, "zrodlo": "ai", "wersja": version,
                                                       "author": "agent"})
    except api.ApiError as e:
        if str(e).startswith("409"):
            return {"ok": False, "error": str(e), "current_version": _incident(incident_id)["version"]}
        raise


def cancel_incident(incident_id: int, reason: str):
    # POST /incidents/{id}/cancel {reason}; nothing is deleted
    api.post(f"/incidents/{incident_id}/cancel", {"reason": reason, "actor": "agent"})
    return {"ok": True, "incident_id": incident_id, "status": "anulowane"}


def find_volunteers(incident_id: int, limit: int = 3):
    # GET /volunteers/find (hard filter + ranking in code, no model)
    i = _incident(incident_id)
    if i.get("lat") is None:
        return {"error": "incident has no position (unknown address): ask the caller for the address first"}
    skills = ",".join((i.get("evaluation") or {}).get("skills_required", []))
    rows = api.get("/volunteers/find", lat=i["lat"], lon=i["lon"], skills=skills, limit=limit)
    return [{"id": v["id"], "name": v.get("name"), "skills": v.get("labels"), "distance_km": v.get("distance_km"),
             "score": v.get("score")} for v in rows]


def notify_volunteers(incident_id: int, volunteer_ids: list):
    # POST /incidents/{id}/volunteers/notify (scenarios 1-3 only, enforced by the API)
    return api.post(f"/incidents/{incident_id}/volunteers/notify", {"volunteer_ids": volunteer_ids, "actor": "agent"})


def dispatch_units(incident_id: int, unit_type: str, count: int):
    # POST /incidents/{id}/dispatch {unit_ids, approved_by}; runs only after the operator approved (Agent.approve)
    i = _incident(incident_id)
    free = _free_units(i, unit_type)[:count]
    if len(free) < count:
        return {"ok": False, "error": f"only {len(free)} free unit(s) of type {unit_type}"}
    api.post(f"/incidents/{incident_id}/dispatch", {"unit_ids": [u["id"] for u in free], "approved_by": APPROVER,
                                                    "actor": "agent"})
    return {"ok": True, "incident_id": incident_id, "dispatched": [u["callsign"] for u in free]}


def edit_dispatch(incident_id: int, unit_type: str, count: int):
    # PATCH /units/{id} (release) or POST /incidents/{id}/dispatch (add); runs only after approval
    i = _incident(incident_id)
    mine = [u for u in i.get("units", []) if u["type"] == unit_type]
    if count < len(mine):
        for u in mine[count:]:
            api.patch(f"/units/{u['id']}", {"status": "wolna", "approved_by": APPROVER, "actor": "agent"})
        return {"ok": True, "released": [u["callsign"] for u in mine[count:]]}
    if count > len(mine):
        return dispatch_units(incident_id, unit_type, count - len(mine))
    return {"ok": True, "note": "no change"}


def close_incident(incident_id: int, note: str = ""):
    # POST /incidents/{id}/close {approved_by}; runs only after approval
    api.post(f"/incidents/{incident_id}/close", {"actor": "agent", "approved_by": APPROVER})
    return {"ok": True, "incident_id": incident_id, "status": "zakonczone"}


def classify_report(text: str):
    # basal-omni labels. Raises ValueError when the basal server is down (agent reports it).
    return basal.classify(text)


# ---------- volunteer handlers (volunteer SMS channel only) ----------

def _sms(phone: str, text: str):
    return api.post("/sms/inbound", {"od": phone, "tekst": text, "kanal": "wolontariusz"})


def register_volunteer(phone: str, name: str = ""):
    # SMS "START" -> POST /sms/inbound (creates profile "oczekuje")
    res = _sms(phone, "START")
    if name and res.get("volunteer_id"):
        api.patch(f"/volunteers/{res['volunteer_id']}", {"fields": {"name": name}, "actor": "agent"})
    return res


def update_volunteer_profile(volunteer_id: int, skills: list | None = None, max_distance_km: float | None = None):
    # PATCH /volunteers/{id} (skills = labels in the DB, validated by the API)
    fields = {k: v for k, v in (("labels", skills), ("max_distance_km", max_distance_km)) if v is not None}
    if not fields:
        return {"ok": False, "error": "nothing to change: give skills or max_distance_km"}
    return api.patch(f"/volunteers/{volunteer_id}", {"fields": fields, "actor": "agent"})


def record_consent(volunteer_id: int):
    # POST /volunteers/{id}/consent
    return api.post(f"/volunteers/{volunteer_id}/consent", actor="agent")


def handle_sms_reply(phone: str, text: str):
    # POST /sms/inbound {od, tekst, kanal: "wolontariusz"}; the API runs the state machine
    return _sms(phone, text)


def report_problem(phone: str, description: str):
    # SMS "PROBLEM" -> POST /sms/inbound: assignment aborted, incident back to the operator queue
    return _sms(phone, f"PROBLEM {description}")


_ID = _p("integer", "Incident id")

DISPATCHER_TOOLS = [
    Tool("list_incidents", "List incidents, optionally filtered by status and highest priority to include.",
         {"properties": {"status": _p("string", "Incident status", enum=STATUSES),
                         "max_priority": _p("string", "Include priorities up to this one", enum=PRIORITIES)}},
         list_incidents),
    Tool("get_incident", "Get one incident with summary, fields, basal labels and rules result.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, get_incident),
    Tool("queue_summary", "What is most urgent in the queue right now.", {"properties": {}}, queue_summary),
    Tool("explain_priority", "Which labels and rules produced the incident's priority.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, explain_priority),
    Tool("get_resource_status", "Unit counts by type and status (free, dispatched, on site).",
         {"properties": {}}, get_resource_status),
    Tool("compute_gap", "Services ETA, critical window and help gap in minutes for an incident.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, compute_gap),
    Tool("suggest_units", "Units the rules engine wants for an incident and the nearest free ones.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, suggest_units),
    Tool("suggest_followup_questions", "Questions the operator can still ask the caller.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, suggest_followup_questions),
    Tool("update_incident_field", "Change one incident field as AI. Never overwrites operator fields.",
         {"properties": {"incident_id": _ID, "field": _p("string", "Field name", enum=EDITABLE_FIELDS),
                         "value": _p("string", "New value: priority P1-P4; kind medical|accident|fire|missing_person|"
                                     "aftermath_of_natural_disaster|daily_help|other; scenario 1-4; victims 0|1|2-5|6+; "
                                     "units_needed / volunteers_needed a number; address as text"),
                         "version": _p("integer", "Current incident version (from get_incident)")},
          "required": ["incident_id", "field", "value", "version"]}, update_incident_field),
    Tool("cancel_incident", "Cancel an incident with a reason (nothing is deleted). Releases units and volunteers. "
         "Requires operator approval.",
         {"properties": {"incident_id": _ID, "reason": _p("string", "Why it is cancelled")},
          "required": ["incident_id", "reason"]}, cancel_incident, needs_approval=True),
    Tool("find_volunteers", "Find and rank volunteers near the incident who have the required skills.",
         {"properties": {"incident_id": _ID, "limit": _p("integer", "Max candidates")},
          "required": ["incident_id"]}, find_volunteers),
    Tool("notify_volunteers", "Send SMS to chosen volunteers (scenarios 1-3).",
         {"properties": {"incident_id": _ID, "volunteer_ids": _p("array", "Volunteer ids", items={"type": "integer"})},
          "required": ["incident_id", "volunteer_ids"]}, notify_volunteers),
    Tool("dispatch_units", "Dispatch service units to an incident. Requires operator approval.",
         {"properties": {"incident_id": _ID, "unit_type": _p("string", "Unit type", enum=UNIT_TYPES),
                         "count": _p("integer", "Number of units")},
          "required": ["incident_id", "unit_type", "count"]}, dispatch_units, needs_approval=True),
    Tool("edit_dispatch", "Change units dispatched to an incident. Requires operator approval.",
         {"properties": {"incident_id": _ID, "unit_type": _p("string", "Unit type", enum=UNIT_TYPES),
                         "count": _p("integer", "New number of units")},
          "required": ["incident_id", "unit_type", "count"]}, edit_dispatch, needs_approval=True),
    Tool("close_incident", "Close an incident handled by services. Requires operator approval.",
         {"properties": {"incident_id": _ID, "note": _p("string", "Closing note")},
          "required": ["incident_id"]}, close_incident, needs_approval=True),
    Tool("classify_report", "Label a report text with the basal-omni model (event type, life danger, ...).",
         {"properties": {"text": _p("string", "Report text, usually Polish")}, "required": ["text"]},
         classify_report),
]

VOLUNTEER_TOOLS = [
    Tool("register_volunteer", "Register a new volunteer after SMS START.",
         {"properties": {"phone": _p("string", "Phone number"), "name": _p("string", "Name")},
          "required": ["phone"]}, register_volunteer),
    Tool("update_volunteer_profile", "Update volunteer skills or max distance.",
         {"properties": {"volunteer_id": _p("integer", "Volunteer id"),
                         "skills": _p("array", "Skills", items={"type": "string"}),
                         "max_distance_km": _p("number", "Max distance in km")},
          "required": ["volunteer_id"]}, update_volunteer_profile),
    Tool("record_consent", "Record the volunteer's consent to contact and data.",
         {"properties": {"volunteer_id": _p("integer", "Volunteer id")}, "required": ["volunteer_id"]},
         record_consent),
    Tool("handle_sms_reply", "Handle a volunteer SMS command: TAK, NIE, KONIEC, STOP.",
         {"properties": {"phone": _p("string", "Phone number"),
                         "text": _p("string", "Command", enum=["TAK", "NIE", "KONIEC", "STOP"])},
          "required": ["phone", "text"]}, handle_sms_reply),
    Tool("report_problem", "Volunteer reports the situation is worse than described (PROBLEM).",
         {"properties": {"phone": _p("string", "Phone number"), "description": _p("string", "What is wrong")},
          "required": ["phone", "description"]}, report_problem),
]

TOOLSETS = {"dispatcher": DISPATCHER_TOOLS, "volunteer": VOLUNTEER_TOOLS}
