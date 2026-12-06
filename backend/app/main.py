"""API (FastAPI) - jedyna ścieżka zapisu dla dashboardu i agenta. Kontrakty z dokumentacji architektury.
Start: uvicorn backend.app.main:app --reload     (dokumentacja interaktywna: /docs)
Cała logika i reguły są w repo.py; tu tylko walidacja wejścia i mapowanie błędów na HTTP:
  NotFound -> 404, RuleViolation -> 422, ApprovalRequired -> 403, Conflict (wersja) -> 409."""
import asyncio, contextlib, json, os, sys
from typing import Any, Optional
from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from . import agent_hook, auth, db, repo, simulation
from .auth import Principal

# Błędy domenowe -> kod HTTP. ApprovalRequired przed RuleViolation (podklasa).
ERROR_STATUS = [(repo.NotFound, 404), (repo.ApprovalRequired, 403), (repo.RuleViolation, 422), (repo.Conflict, 409),
                (simulation.ModelUnavailable, 503)]          # brak modelu w Ollamie: komunikat dla dyspozytora
# nazwa funkcji endpointu -> nazwa operacji w audycie (jak w repo)
AUDIT_ACTION = {"patch_incident": "update_incident_field", "dispatch": "dispatch_units", "close": "close_incident",
                "cancel": "cancel_incident", "patch_unit": "edit_dispatch", "evaluate": "evaluate_incident",
                "pause": "set_volunteers_paused", "notify": "notify_volunteers", "ingest": "ingest_transcript",
                "patch_volunteer": "update_volunteer_profile", "consent": "record_consent",
                "activate": "activate_volunteer", "start": "start_assignment", "sms_inbound": "handle_sms",
                "reevaluate": "run_rules", "simulation_load": "set_load"}
MAX_ARG_CHARS = 500


def _status_for(e):
    return next((code for cls, code in ERROR_STATUS if isinstance(e, cls)), None)


def _short(o):
    return {k: (v if len(json.dumps(v, default=str)) <= MAX_ARG_CHARS else str(v)[:MAX_ARG_CHARS] + "...")
            for k, v in o.items()} if isinstance(o, dict) else o


async def _audit_failure(request: Request, e: Exception, status: int):
    """Odrzucona akcja zostawia ślad w audycie. Osobne połączenie, bo transakcja żądania poszła na rollback.
    Sam zapis nie może rzucić błędu (loguje na stderr)."""
    try:
        try:
            body = _short(json.loads(await request.body() or b"{}"))
        except Exception:
            body = None
        p = auth.resolve(request.headers)
        who = p.actor((body or {}).get("actor") or (body or {}).get("author") or "unknown")
        route = request.scope.get("route")
        action = AUDIT_ACTION.get(route.name, route.name) if route else request.url.path
        args = {"path": request.url.path, "method": request.method, "body": body}
        result = {"error": type(e).__name__, "detail": str(e), "status": status}
        with db.conn() as c:
            repo.audit(c, who, action, args, result, "odrzucone")
    except Exception as ex:                                  # noqa: BLE001 - audyt nie może wywrócić odpowiedzi
        print(f"audyt odrzuconej akcji nie powiódł się: {ex!r}", file=sys.stderr)


class AuditedRoute(APIRoute):
    """Przechwytuje błędy domenowe, zapisuje je w audycie i puszcza dalej do handlerów poniżej."""
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request):
            try:
                return await original(request)
            except Exception as e:                           # noqa: BLE001
                status = _status_for(e)
                if status is not None:
                    await _audit_failure(request, e, status)
                raise
        return handler


def expire_loop_enabled():
    return os.environ.get("BHL_EXPIRE_LOOP", "1").lower() not in ("0", "false", "no", "off")


async def _expire_loop(interval):
    """Co `interval` s wygasza przydziały bez odpowiedzi (3 min), czyli przechodzi do kolejnego kandydata.
    Błąd jednego obiegu nie zabija pętli."""
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(repo.expire_unanswered)
        except Exception as e:                                  # noqa: BLE001
            print(f"expire_unanswered: {e!r}", file=sys.stderr)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    if auth.dev_mode():
        print("UWAGA: tryb deweloperski, brak BHL_OPERATOR_TOKEN i BHL_AGENT_TOKEN. API jest otwarte, a zgoda, source "
              "i actor pochodzą z ciała żądania. Przed demo na wspólnej sieci ustaw oba tokeny.", file=sys.stderr)
    else:
        print("Tryb zabezpieczony: wymagane X-Role i X-Token (operator|agent).", file=sys.stderr)
    task = None
    if expire_loop_enabled():                                   # BHL_EXPIRE_LOOP=0 wyłącza (testy); BHL_EXPIRE_INTERVAL w s
        task = asyncio.create_task(_expire_loop(float(os.environ.get("BHL_EXPIRE_INTERVAL", "30"))))
    app.state.expire_task = task
    try:
        yield
    finally:
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="c0c0nu7_w4t3r.ai", lifespan=lifespan)
app.router.route_class = AuditedRoute
db.init()


def _err(status):
    def handler(_: Request, e: Exception):
        return JSONResponse({"detail": str(e)}, status_code=status)
    return handler


for _cls, _code in ERROR_STATUS:
    app.add_exception_handler(_cls, _err(_code))


# ---- modele wejścia
class TranscriptIn(BaseModel):
    text: str
    incident_id: Optional[int] = None      # brak = nowe zgłoszenie
    seq: Optional[int] = None
    source: str = "call"
    reporter_phone: Optional[str] = None
    audio_path: Optional[str] = None


class EvaluateIn(BaseModel):
    summary: Optional[str] = None
    fields: dict = {}                      # {"address": ..., "victims": "1"}
    labels: dict = {}                      # {"life_danger": {"value": true, "confidence": 0.87}, ...}
    result: Optional[dict] = None          # wynik silnika reguł: priority, scenario, gap, skills_required, reasons
    actor: str = "ai"


class LoadIn(BaseModel):
    action: str                               # increase | reset
    type: str = "karetka"
    busy_min: float = 25
    actor: str = "operator"


class PatchIn(BaseModel):
    field: str = Field(alias="pole")
    value: Any = Field(alias="wartosc")
    source: str = Field(alias="zrodlo")
    version: int = Field(alias="wersja")
    author: str = "operator"
    model_config = {"populate_by_name": True}   # angielskie nazwy też działają


class CancelIn(BaseModel):
    reason: str
    actor: str = "operator"


class CloseIn(BaseModel):
    actor: str = "operator"
    approved_by: Optional[str] = None


class PauseIn(BaseModel):
    paused: bool
    author: str = "operator"


class DispatchIn(BaseModel):
    unit_ids: list[int]
    approved_by: Optional[str] = None
    actor: str = "agent"


class UnitPatchIn(BaseModel):
    status: Optional[str] = None
    incident_id: Optional[int] = None
    free_at: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    approved_by: Optional[str] = None
    actor: str = "operator"


class NotifyIn(BaseModel):
    volunteer_ids: Optional[list[int]] = None     # brak = dobór automatyczny (find_volunteers)
    actor: str = "agent"


class SmsInbound(BaseModel):
    od: str
    tekst: str
    kanal: str                                    # wolontariusz | obywatel


class VolunteerPatchIn(BaseModel):
    fields: dict
    actor: str = "agent"


class ToolCallIn(BaseModel):
    actor: str = "agent"
    action: str
    args: Optional[dict] = None
    result: Optional[Any] = None
    reason: Optional[str] = None


# ---- potok AI -> zgłoszenia
@app.post("/ingest/transcript", dependencies=[Depends(auth.principal)])
def ingest(b: TranscriptIn):
    return repo.ingest_transcript(b.text, b.incident_id, b.seq, b.source, b.reporter_phone, b.audio_path)


@app.get("/incidents/{incident_id}/llm_input", dependencies=[Depends(auth.principal)])
def llm_input(incident_id: int):
    """Wejście LLM czyszczącego: cały tekst rozmowy."""
    return repo.get_llm_input(incident_id)


@app.post("/incidents/{incident_id}/evaluate")
def evaluate(incident_id: int, b: EvaluateIn, p: Principal = Depends(auth.principal)):
    """Z `result`: zapisuje gotowy wynik (kompatybilność). Bez `result`, ale z etykietami: backend sam liczy ETA,
    uruchamia silnik reguł i (scenariusze 1-3) powiadamia wolontariuszy. Odpowiedź ma wtedy też `rules` i `notified`."""
    actor = p.actor(b.actor)
    if b.result is None and b.labels:
        out = repo.evaluate_with_rules(incident_id, b.summary, b.fields, b.labels, actor)
        if not p.is_operator and not str(actor).startswith("operator"):
            agent_hook.brief(incident_id)          # potok (ai.worker) ocenił zgłoszenie: agent robi odprawę w tle
        return out
    return repo.evaluate_incident(incident_id, b.summary, b.fields, b.labels, b.result, actor)


@app.post("/incidents/{incident_id}/reevaluate")
def reevaluate(incident_id: int, actor: str = "agent", p: Principal = Depends(auth.principal)):
    """Przelicza reguły na zapisanych etykietach (np. po zmianie obciążenia floty lub poprawce operatora)."""
    return repo.run_rules(incident_id, p.actor(actor))


# ---- zgłoszenia
@app.get("/incidents", dependencies=[Depends(auth.principal)])
def incidents(status: Optional[str] = None, max_priority: Optional[int] = None):
    return repo.list_incidents(status, max_priority)


@app.get("/incidents/{incident_id}", dependencies=[Depends(auth.principal)])
def incident(incident_id: int):
    return repo.get_incident(incident_id)


@app.patch("/incidents/{incident_id}")
def patch_incident(incident_id: int, b: PatchIn, p: Principal = Depends(auth.principal)):
    source, rejected = p.source(b.source)
    if rejected:
        raise repo.ApprovalRequired("source=operator wymaga tokenu operatora")
    return repo.update_field(incident_id, b.field, b.value, source, b.version, p.actor(b.author))


@app.post("/incidents/{incident_id}/cancel")
def cancel(incident_id: int, b: CancelIn, p: Principal = Depends(auth.operator_only)):
    """Tylko człowiek: anulowanie zwalnia jednostki i odwołuje wolontariuszy SMS-em."""
    repo.cancel_incident(incident_id, b.reason, p.actor(b.actor))
    return {"ok": True}


@app.post("/incidents/{incident_id}/close")
def close(incident_id: int, b: CloseIn, p: Principal = Depends(auth.principal)):
    repo.close_incident(incident_id, p.actor(b.actor), p.approver(b.approved_by))
    return {"ok": True}


@app.post("/incidents/{incident_id}/volunteers/pause")
def pause(incident_id: int, b: PauseIn, p: Principal = Depends(auth.operator_only)):
    repo.set_volunteers_paused(incident_id, b.paused, p.actor(b.author))
    return {"ok": True}


@app.post("/incidents/{incident_id}/dispatch")
def dispatch(incident_id: int, b: DispatchIn, p: Principal = Depends(auth.principal)):
    repo.dispatch_units(incident_id, b.unit_ids, p.approver(b.approved_by), p.actor(b.actor))
    return {"ok": True}


# ---- zasoby
@app.get("/resources", dependencies=[Depends(auth.principal)])
def resources():
    return repo.get_resources()


@app.patch("/units/{unit_id}")
def patch_unit(unit_id: int, b: UnitPatchIn, p: Principal = Depends(auth.principal)):
    repo.edit_dispatch(unit_id, p.actor(b.actor), b.status, b.incident_id, b.free_at, b.lat, b.lon, p.approver(b.approved_by))
    return {"ok": True}


@app.post("/simulation/load")
def simulation_load(b: LoadIn, p: Principal = Depends(auth.operator_only)):
    """Przycisk "zwiększ obciążenie" (scena C): zajmuje wolne jednostki typu `type` na `busy_min` minut (symulacja);
    action=reset zwalnia tylko sztucznie zajęte. Potem POST /incidents/{id}/reevaluate."""
    return repo.set_load(b.action, b.type, b.busy_min, p.actor(b.actor))


class SimCallIn(BaseModel):
    audio: Optional[str] = None                   # nazwa pliku z data/audio; brak = losowy


class SimVolunteerIn(BaseModel):
    task: bool = True                             # po rejestracji: zadanie (powiadomienie, TAK, KONIEC)


@app.get("/simulation/audio", dependencies=[Depends(auth.principal)])
def simulation_audio():
    return {"files": simulation.list_audio()}


@app.post("/simulation/call", dependencies=[Depends(auth.operator_only)])
def simulation_call(b: SimCallIn):
    """Przycisk "Nowe zgłoszenie z nagrania": Whisper na pliku audio -> potok AI -> reguły (w tle). Zwraca zadanie."""
    return simulation.start_call(b.audio)


@app.post("/simulation/volunteer", dependencies=[Depends(auth.operator_only)])
def simulation_volunteer(b: SimVolunteerIn):
    """Przycisk "Rozmowa z wolontariuszem": zmockowana rejestracja SMS i jedno zadanie (w tle). Zwraca zadanie."""
    return simulation.start_volunteer(b.task)


@app.post("/incidents/{incident_id}/analyze", dependencies=[Depends(auth.operator_only)])
def analyze(incident_id: int):
    """Potok AI (LLM czyszczący + basal-omni albo etykiety z LLM) na całej rozmowie, potem reguły (w tle).
    Brak modelu w Ollamie: 503 z komunikatem. Stan: GET /simulation/jobs/{id}."""
    return simulation.start_analyze(incident_id)


@app.get("/simulation/jobs/{job_id}", dependencies=[Depends(auth.principal)])
def simulation_job(job_id: str):
    return simulation.get_job(job_id)


# ---- wolontariusze
@app.get("/volunteers", dependencies=[Depends(auth.principal)])
def volunteers(status: Optional[str] = None):
    return repo.list_volunteers(status)


@app.get("/volunteers/find", dependencies=[Depends(auth.principal)])
def find_volunteers(lat: float, lon: float, skills: str = "", limit: int = 10):
    """Filtr twardy + ranking (bez modelu). skills = lista po przecinku."""
    return repo.find_volunteers(lat, lon, [s for s in skills.split(",") if s], limit)


@app.get("/volunteers/{volunteer_id}", dependencies=[Depends(auth.principal)])
def volunteer(volunteer_id: int):
    v = repo.get_volunteer(volunteer_id)
    if not v:
        raise repo.NotFound(f"wolontariusz {volunteer_id} nie istnieje")
    return v


@app.patch("/volunteers/{volunteer_id}")
def patch_volunteer(volunteer_id: int, b: VolunteerPatchIn, p: Principal = Depends(auth.principal)):
    repo.update_volunteer_profile(volunteer_id, p.actor(b.actor), **b.fields)
    return {"ok": True}


@app.post("/volunteers/{volunteer_id}/consent")
def consent(volunteer_id: int, actor: str = "agent", p: Principal = Depends(auth.principal)):
    repo.record_consent(volunteer_id, p.actor(actor))
    return {"ok": True}


@app.post("/volunteers/{volunteer_id}/activate")
def activate(volunteer_id: int, actor: str = "agent", p: Principal = Depends(auth.principal)):
    repo.activate_volunteer(volunteer_id, p.actor(actor))
    return {"ok": True}


@app.post("/incidents/{incident_id}/volunteers/notify")
def notify(incident_id: int, b: NotifyIn, p: Principal = Depends(auth.principal)):
    actor = p.actor(b.actor)
    if b.volunteer_ids is not None:
        return {"notified": repo.notify_volunteers(incident_id, b.volunteer_ids, actor)}
    return {"notified": repo.fill_incident(incident_id, actor, auto=False)}


@app.get("/incidents/{incident_id}/assignments", dependencies=[Depends(auth.principal)])
def assignments(incident_id: int, status: Optional[str] = None):
    return repo.list_assignments(incident_id=incident_id, status=status)


@app.post("/assignments/{assignment_id}/start")
def start(assignment_id: int, actor: str = "system", p: Principal = Depends(auth.principal)):
    repo.start_assignment(assignment_id, p.actor(actor))
    return {"ok": True}


@app.post("/assignments/expire", dependencies=[Depends(auth.principal)])
def expire():
    """Wołane cyklicznie (np. co 30 s): brak odpowiedzi po 3 min => kolejny kandydat."""
    return {"incidents": repo.expire_unanswered()}


# ---- SMS (symulator)
@app.post("/sms/inbound")
def sms_inbound(b: SmsInbound):
    return repo.handle_sms(b.od, b.tekst, b.kanal)


@app.get("/sms", dependencies=[Depends(auth.principal)])
def sms(phone: Optional[str] = None, incident_id: Optional[int] = None, channel: Optional[str] = None, limit: int = 100):
    return repo.list_sms(phone, incident_id, channel, limit)


# ---- audyt i zdarzenia na żywo
@app.get("/audit", dependencies=[Depends(auth.principal)])
def audit(limit: int = 100, action: Optional[str] = None, since_id: int = 0):
    return repo.list_audit(limit, action, since_id)


@app.post("/audit")
def audit_tool_call(b: ToolCallIn, p: Principal = Depends(auth.principal)):
    """Agent zgłasza wywołania narzędzi tylko do odczytu (zapisy loguje sama warstwa repo)."""
    repo.log_tool_call(p.actor(b.actor), b.action, b.args, b.result, b.reason)
    return {"ok": True}


@app.get("/health")
def health():
    """Bez uwierzytelnienia: tryb pracy ('dev' = brak tokenów, wszystko otwarte)."""
    return {"ok": True, "auth": "dev" if auth.dev_mode() else "secured"}


@app.websocket("/ws")
async def ws(sock: WebSocket):
    """Zdarzenia na żywo = nowe wpisy dziennika audytowego (każda zmiana w systemie zostawia wpis).
    W trybie z tokenami pierwsza wiadomość klienta musi być JSON-em {"role": "operator|agent", "token": "...",
    "operator": "login"} (5 s). Tokenu nie przyjmujemy w adresie, bo adresy trafiają do logów serwera i proxy."""
    await sock.accept()
    if not auth.dev_mode():
        try:
            hello = await asyncio.wait_for(sock.receive_json(), timeout=5)
        except Exception:                                       # noqa: BLE001 - brak/zły format/timeout/rozłączenie
            hello = None
        if not isinstance(hello, dict) or auth.ws_principal(hello) is None:
            await sock.close(code=4401)
            return
    last = await asyncio.to_thread(lambda: max([r["id"] for r in repo.list_audit(1)] or [0]))
    try:
        while True:
            rows = await asyncio.to_thread(repo.list_audit, 200, None, last)
            for r in reversed(rows):
                await sock.send_json(r)
                last = r["id"]
            await asyncio.sleep(0.5)
    except (WebSocketDisconnect, RuntimeError):
        pass
