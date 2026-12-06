"""Agent tools: schema, validation and (for now) mocked handlers.

Two tool sets from the architecture doc ("Narzędzia agenta"), chosen by the event channel,
so a volunteer never reaches dispatcher tools. Every handler marked MOCK returns canned data
in the backend's vocabulary (claude_database.md) and must later call the named API endpoint.
classify_report is real: it calls the basal-omni classifier.

Labels use basal's English keys (basal.classify.QUESTIONS). The DB uses Polish keys, so the
real API-backed tools will need a mapping.
"""
from dataclasses import dataclass
from typing import Callable

from basal import classify as basal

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


# ---------- mock data (backend vocabulary, English basal labels) ----------

MOCK_INCIDENTS = {
    14: {"id": 14, "status": "ocenione", "source": "call",
         "summary": "Mężczyzna ok. 60 lat zasłabł na ul. Długiej 12, nie reaguje.",
         "address": "Długa 12", "victims": "1",
         "fields": {"priority": {"value": "P1", "source": "ai"}, "kind": {"value": "medyczne", "source": "ai"},
                    "scenario": {"value": 2, "source": "ai"}, "units_needed": {"value": 1, "source": "ai"}},
         "labels": {"event_type": _label("medical", 0.99), "life_danger": _label(True, 1.0),
                    "critical_time": _label(True, 0.94), "injured_people": _label("1", 0.99),
                    "safe_for_volunteers": _label(True, 0.98), "hands_demand": _label("low", 0.99)},
         "evaluation": {"reasons": ["life_danger", "critical_time", "ETA sluzb 28 min > okno 10 min"],
                        "gap": {"unit": "karetka", "eta_min": 28, "window_min": 10},
                        "skills_required": ["pierwsza_pomoc"]},
         "version": 3},
    15: {"id": 15, "status": "ocenione", "source": "sms",
         "summary": "Zalana piwnica po ulewie, nikt nie jest ranny, potrzebna pomoc przy wynoszeniu rzeczy.",
         "address": "Wał Miedzeszyński 45", "victims": "0",
         "fields": {"priority": {"value": "P4", "source": "ai"}, "kind": {"value": "skutki_zywiolu", "source": "ai"},
                    "scenario": {"value": 1, "source": "ai"}, "units_needed": {"value": 0, "source": "ai"}},
         "labels": {"event_type": _label("aftermath_of_natural_disaster", 0.99), "life_danger": _label(False, 1.0),
                    "critical_time": _label(False, 1.0), "injured_people": _label("0", 1.0),
                    "safe_for_volunteers": _label(True, 0.91), "hands_demand": _label("high", 0.55)},
         "evaluation": {"reasons": ["skutki_zywiolu", "brak zagrozenia zycia"], "gap": None,
                        "skills_required": ["sprzatanie", "noszenie"]},
         "version": 1},
}

PRIORITIES = ["P1", "P2", "P3", "P4"]
STATUSES = ["nowe", "ocenione", "przydzielone", "w_toku", "zakonczone", "anulowane"]
UNIT_TYPES = ["karetka", "straz", "policja"]
EDITABLE_FIELDS = ["priority", "kind", "scenario", "units_needed", "address", "victims", "volunteers_needed"]


def _incident(incident_id: int) -> dict:
    if incident_id not in MOCK_INCIDENTS:
        raise KeyError(f"incident {incident_id} not found")
    return MOCK_INCIDENTS[incident_id]


# ---------- dispatcher handlers ----------

def list_incidents(status: str | None = None, max_priority: str | None = None):
    # MOCK: GET /incidents?status=&max_priority=
    rows = [{"id": i["id"], "status": i["status"], "priority": i["fields"]["priority"]["value"],
             "summary": i["summary"]} for i in MOCK_INCIDENTS.values()]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if max_priority:
        rows = [r for r in rows if PRIORITIES.index(r["priority"]) <= PRIORITIES.index(max_priority)]
    return rows


def get_incident(incident_id: int):
    # MOCK: GET /incidents/{id}
    return _incident(incident_id)


def queue_summary():
    # MOCK: built from GET /incidents (sorted by priority_rank)
    return {"open": 2, "top": [{"id": 14, "priority": "P1", "summary": MOCK_INCIDENTS[14]["summary"],
                                "note": "luka w pomocy 18 min, scenariusz 2"},
                               {"id": 15, "priority": "P4", "summary": MOCK_INCIDENTS[15]["summary"],
                                "note": "scenariusz 1, wolontariusze"}]}


def explain_priority(incident_id: int):
    # MOCK: GET /incidents/{id} -> fields.priority + labels + evaluation.reasons
    i = _incident(incident_id)
    return {"priority": i["fields"]["priority"]["value"], "labels": i["labels"],
            "reasons": i["evaluation"]["reasons"]}


def get_resource_status():
    # MOCK: GET /resources (counts come from the DB view unit_counts, never from the model)
    return {"karetka": {"wolna": 2, "wyslana": 2, "na_miejscu": 0, "niedostepna": 1},
            "straz": {"wolna": 4, "wyslana": 1},
            "policja": {"wolna": 3, "wyslana": 1}}


def compute_gap(incident_id: int):
    # MOCK: rules engine (person C), ETA is a simulation
    gap = _incident(incident_id)["evaluation"]["gap"]
    if not gap:
        return {"gap_minutes": 0, "note": "brak okna krytycznego dla tej kategorii"}
    return {**gap, "gap_minutes": gap["eta_min"] - gap["window_min"]}


def suggest_units(incident_id: int):
    # MOCK: rules engine
    i = _incident(incident_id)
    n = i["fields"]["units_needed"]["value"]
    return {"units": [{"type": "karetka", "count": n}] if n else [], "scenario": i["fields"]["scenario"]["value"]}


def suggest_followup_questions(incident_id: int):
    # MOCK: could later be the LLM itself; kept as a tool to keep the loop uniform
    _incident(incident_id)
    return ["Czy poszkodowany oddycha?", "Czy ktoś jest przy poszkodowanym?", "Dokładny adres i piętro?"]


def update_incident_field(incident_id: int, field: str, value: str, version: int):
    # MOCK: PATCH /incidents/{id} {pole, wartosc, zrodlo: "ai", wersja}; API refuses to overwrite operator fields
    i = _incident(incident_id)
    if version != i["version"]:
        return {"ok": False, "error": "409 stale version", "current_version": i["version"]}
    return {"ok": True, "incident_id": incident_id, "field": field, "value": value, "source": "ai",
            "version": version + 1}


def cancel_incident(incident_id: int, reason: str):
    # MOCK: POST /incidents/{id}/cancel {reason}; nothing is deleted
    _incident(incident_id)
    return {"ok": True, "incident_id": incident_id, "status": "anulowane", "reason": reason}


def find_volunteers(incident_id: int, limit: int = 3):
    # MOCK: GET /volunteers/find (hard filter + ranking in code, no model)
    _incident(incident_id)
    return [{"id": 3, "name": "Anna", "skills": ["pierwsza_pomoc", "samochod"], "distance_km": 0.8, "score": 0.91},
            {"id": 7, "name": "Piotr", "skills": ["pierwsza_pomoc"], "distance_km": 1.6, "score": 0.78},
            {"id": 9, "name": "Ola", "skills": ["sprzatanie", "noszenie"], "distance_km": 2.1, "score": 0.64}][:limit]


def notify_volunteers(incident_id: int, volunteer_ids: list):
    # MOCK: POST /incidents/{id}/volunteers/notify (scenarios 1-3 only, enforced by the API)
    scenario = _incident(incident_id)["fields"]["scenario"]["value"]
    if scenario == 4:
        return {"ok": False, "error": "422 scenario 4: services only, no volunteers"}
    return {"ok": True, "notified": volunteer_ids, "status": "powiadomiony"}


def dispatch_units(incident_id: int, unit_type: str, count: int):
    # MOCK: POST /incidents/{id}/dispatch {..., approved_by}; needs human approval
    _incident(incident_id)
    return {"ok": True, "incident_id": incident_id, "dispatched": [{"type": unit_type, "count": count}],
            "status": "przydzielone"}


def edit_dispatch(incident_id: int, unit_type: str, count: int):
    # MOCK: POST /incidents/{id}/dispatch (edit); needs human approval
    _incident(incident_id)
    return {"ok": True, "incident_id": incident_id, "units": [{"type": unit_type, "count": count}]}


def close_incident(incident_id: int, note: str = ""):
    # MOCK: POST /incidents/{id}/close {approved_by}; needs human approval
    _incident(incident_id)
    return {"ok": True, "incident_id": incident_id, "status": "zakonczone"}


def classify_report(text: str):
    # REAL: basal-omni labels. Raises ValueError when the basal server is down (agent reports it).
    return basal.classify(text)


# ---------- volunteer handlers (volunteer SMS channel only) ----------

def register_volunteer(phone: str, name: str = ""):
    # MOCK: SMS "START" -> POST /sms/inbound (creates profile "oczekuje")
    return {"ok": True, "volunteer_id": 21, "phone": phone, "status": "oczekuje"}


def update_volunteer_profile(volunteer_id: int, skills: list | None = None, max_distance_km: float | None = None):
    # MOCK: PATCH /volunteers/{id}
    return {"ok": True, "volunteer_id": volunteer_id, "skills": skills or [], "max_distance_km": max_distance_km}


def record_consent(volunteer_id: int):
    # MOCK: POST /volunteers/{id}/consent
    return {"ok": True, "volunteer_id": volunteer_id, "consent": True}


def handle_sms_reply(phone: str, text: str):
    # MOCK: POST /sms/inbound {od, tekst, kanal: "wolontariusz"}; the API runs the state machine
    effects = {"TAK": "zgoda", "NIE": "odmowa", "KONIEC": "zakonczony", "STOP": "nieaktywny"}
    return {"ok": True, "phone": phone, "command": text, "new_status": effects.get(text, "bez zmian")}


def report_problem(phone: str, description: str):
    # MOCK: SMS "PROBLEM" -> incident back to the operator queue (note in suggestions)
    return {"ok": True, "phone": phone, "note": description, "incident_back_to_operator": True}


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
    Tool("suggest_units", "Suggested number and type of units for an incident.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, suggest_units),
    Tool("suggest_followup_questions", "Questions the operator can still ask the caller.",
         {"properties": {"incident_id": _ID}, "required": ["incident_id"]}, suggest_followup_questions),
    Tool("update_incident_field", "Change one incident field as AI. Never overwrites operator fields.",
         {"properties": {"incident_id": _ID, "field": _p("string", "Field name", enum=EDITABLE_FIELDS),
                         "value": _p("string", "New value"),
                         "version": _p("integer", "Current incident version (from get_incident)")},
          "required": ["incident_id", "field", "value", "version"]}, update_incident_field),
    Tool("cancel_incident", "Cancel an incident with a reason (nothing is deleted).",
         {"properties": {"incident_id": _ID, "reason": _p("string", "Why it is cancelled")},
          "required": ["incident_id", "reason"]}, cancel_incident),
    Tool("find_volunteers", "Find and rank volunteers for an incident.",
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
