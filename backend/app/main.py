"""API (FastAPI) - jedyna ścieżka zapisu dla dashboardu i agenta.
Start: uvicorn backend.app.main:app --reload
Cała logika i reguły są w repo.py; tu tylko walidacja wejścia i mapowanie błędów na HTTP."""
from typing import Optional
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from . import db, repo

app = FastAPI(title="c0c0nu7_w4t3r.ai")
db.init()


@app.exception_handler(repo.NotFound)
def _nf(_: Request, e: repo.NotFound):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(repo.RuleViolation)
def _rv(_: Request, e: repo.RuleViolation):
    return JSONResponse({"detail": str(e)}, status_code=422)


# ---- modele wejścia
class ReportIn(BaseModel):
    source: str
    call_id: Optional[int] = None
    reporter_phone: Optional[str] = None
    raw_text: Optional[str] = None
    summary: Optional[str] = None
    address: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    geo_confidence: Optional[float] = None
    hazard: Optional[str] = None
    victims: Optional[str] = None
    actor: str = "agent"


class FieldsIn(BaseModel):
    fields: dict
    actor: str = "dispatcher"


class MergeIn(BaseModel):
    incident_id: int
    confidence: Optional[float] = None
    actor: str = "agent"


class ClassificationIn(BaseModel):
    model: Optional[str] = None
    missing_fields: list[str] = []
    answers: dict = {}
    actor: str = "agent"


class IncidentIn(BaseModel):
    priority: int = 4
    fields: dict = {}
    actor: str = "agent"


class PriorityIn(BaseModel):
    priority: int
    reason: Optional[str] = None
    actor: str = "agent"


class OptionIn(BaseModel):
    option: int
    reason: Optional[str] = None
    actor: str = "agent"


class StatusIn(BaseModel):
    status: str
    actor: str = "dispatcher"


class CloseIn(BaseModel):
    by: str = "agent"       # agent | dispatcher | volunteer:<id> | system


class DispatchIn(BaseModel):
    unit_id: int
    actor: str = "agent"


class SendVolunteersIn(BaseModel):
    volunteer_ids: Optional[list[int]] = None
    needed: Optional[int] = None
    actor: str = "agent"


class VolunteerIn(BaseModel):
    phone: str
    name: Optional[str] = None
    profile: Optional[str] = None
    skills: list[str] = []
    lat: Optional[float] = None
    lon: Optional[float] = None
    has_car: bool = False
    consent: bool = False


class SmsIn(BaseModel):
    phone: str
    body: str


class DecideIn(BaseModel):
    approve: bool
    decided_by: str   # człowiek: login dyżurnego


# ---- rozmowy
@app.post("/calls")
def create_call(caller_phone: Optional[str] = None, audio_path: Optional[str] = None):
    return {"id": repo.create_call(caller_phone, audio_path)}


@app.post("/calls/{call_id}/chunks")
def add_chunk(call_id: int, seq: int, text: str):
    return {"ok": True, "id": repo.add_chunk(call_id, seq, text)}


@app.get("/calls/{call_id}/transcript")
def transcript(call_id: int):
    return {"call_id": call_id, "text": repo.get_transcript(call_id)}


@app.post("/calls/{call_id}/end")
def end_call(call_id: int):
    repo.end_call(call_id)
    return {"ok": True}


# ---- zgłoszenia
@app.post("/reports")
def create_report(r: ReportIn):
    d = r.model_dump(exclude_none=True)
    return {"id": repo.create_report(d.pop("source"), d.pop("call_id", None), d.pop("reporter_phone", None),
                                     actor=d.pop("actor"), **d)}


@app.get("/reports")
def list_reports(incident_id: Optional[int] = None, unassigned: bool = False):
    return repo.list_reports(incident_id, unassigned)


@app.get("/reports/{report_id}")
def get_report(report_id: int):
    return {**repo.get_report(report_id), "classification": repo.get_classification(report_id)}


@app.patch("/reports/{report_id}")
def update_report(report_id: int, b: FieldsIn):
    repo.update_report(report_id, b.actor, **b.fields)
    return {"ok": True}


@app.post("/reports/{report_id}/merge")
def merge(report_id: int, b: MergeIn):
    repo.merge_report(report_id, b.incident_id, b.confidence, by=b.actor, actor=b.actor)
    return {"ok": True}


@app.post("/reports/{report_id}/unmerge")
def unmerge(report_id: int, actor: str = "dispatcher"):
    repo.unmerge_report(report_id, actor)
    return {"ok": True}


@app.post("/reports/{report_id}/classification")
def save_classification(report_id: int, b: ClassificationIn):
    return {"id": repo.save_classification(report_id, b.model, b.missing_fields, b.actor, **b.answers)}


@app.get("/duplicates")
def duplicates(lat: float, lon: float, hazard: str, within_m: int = 300, within_min: int = 60):
    return repo.find_duplicate_candidates(lat, lon, hazard, within_m, within_min)


# ---- incydenty
@app.post("/incidents")
def create_incident(b: IncidentIn):
    return {"id": repo.create_incident(b.priority, b.actor, **b.fields)}


@app.get("/incidents")
def incidents(status: Optional[str] = None, max_priority: Optional[int] = None, include_merged: bool = False):
    return repo.list_incidents(status, max_priority, include_merged)


@app.get("/incidents/{incident_id}")
def incident(incident_id: int):
    return repo.get_incident(incident_id)


@app.patch("/incidents/{incident_id}")
def update_incident(incident_id: int, b: FieldsIn):
    repo.update_incident(incident_id, b.actor, **b.fields)
    return {"ok": True}


@app.post("/incidents/{incident_id}/status")
def set_status(incident_id: int, b: StatusIn):
    repo.set_status(incident_id, b.status, b.actor)
    return {"ok": True}


@app.post("/incidents/{incident_id}/priority")
def set_priority(incident_id: int, b: PriorityIn):
    return repo.set_priority(incident_id, b.priority, b.reason, b.actor)


@app.post("/incidents/{incident_id}/option")
def set_option(incident_id: int, b: OptionIn):
    return repo.set_option(incident_id, b.option, b.reason, b.actor)


@app.post("/incidents/{incident_id}/close")
def close(incident_id: int, b: CloseIn):
    return repo.request_close(incident_id, b.by)


@app.post("/incidents/{incident_id}/dispatch")
def dispatch(incident_id: int, b: DispatchIn):
    return repo.request_dispatch(incident_id, b.unit_id, b.actor)


@app.post("/incidents/{incident_id}/volunteers")
def send_volunteers(incident_id: int, b: SendVolunteersIn):
    return repo.request_send_volunteers(incident_id, b.volunteer_ids, b.needed, b.actor)


@app.get("/incidents/{incident_id}/assignments")
def incident_assignments(incident_id: int, state: Optional[str] = None):
    return repo.list_assignments(incident_id=incident_id, state=state)


# ---- jednostki
@app.get("/units")
def units(type: Optional[str] = None, status: Optional[str] = None):
    return repo.list_units(type, status)


@app.get("/units/counts")
def unit_counts():
    return repo.unit_counts()


@app.post("/units/{unit_id}/release")
def release(unit_id: int, actor: str = "dispatcher"):
    repo.release_unit(unit_id, actor)
    return {"ok": True}


# ---- wolontariusze (dostęp dla dyspozytora; wolontariusz używa tylko /sms/volunteer)
@app.post("/volunteers")
def register(b: VolunteerIn):
    return {"id": repo.register_volunteer(**b.model_dump())}


@app.get("/volunteers/nearby")
def nearby(lat: float, lon: float, limit: int = 10, skill: Optional[str] = None):
    return repo.nearby_volunteers(lat, lon, limit, skill)


@app.get("/volunteers/{volunteer_id}")
def volunteer(volunteer_id: int):
    v = repo.get_volunteer(volunteer_id)
    if not v:
        raise HTTPException(404, f"wolontariusz {volunteer_id} nie istnieje")
    return v


@app.patch("/volunteers/{volunteer_id}")
def update_volunteer(volunteer_id: int, b: FieldsIn):
    repo.update_volunteer_profile(volunteer_id, b.actor, **b.fields)
    return {"ok": True}


# ---- SMS (symulator)
@app.post("/sms/volunteer")
def sms_volunteer(b: SmsIn):
    return repo.handle_volunteer_sms(b.phone, b.body)


@app.get("/sms")
def sms(phone: Optional[str] = None, incident_id: Optional[int] = None, limit: int = 100):
    return repo.list_sms(phone, incident_id, limit)


@app.post("/assignments/expire")
def expire():
    return {"incidents_needing_next_wave": repo.expire_unanswered()}


# ---- zgody i audyt
@app.get("/approvals")
def approvals(status: Optional[str] = "pending"):
    return repo.list_approvals(status)


@app.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, b: DecideIn):
    return repo.decide_approval(approval_id, b.approve, b.decided_by)


@app.get("/audit")
def audit(limit: int = 100, tool: Optional[str] = None):
    return repo.list_audit(limit, tool)
