"""Agent w przebiegu zgłoszenia: po ocenie (potok AI + reguły) agent dostaje new_incident_event i robi odprawę
dla operatora (co się stało, priorytet i dlaczego, co dalej). Sam wybiera narzędzia (get_incident, compute_gap,
suggest_units, find_volunteers ...), które wołają API backendu (agent/api.py), więc pisze tą samą ścieżką co dashboard.

Akcje groźne (dispatch_units, edit_dispatch, close_incident) są tu zawsze odrzucane (deny_all): agent je proponuje,
a decyzję podejmuje operator w dashboardzie albo w Air (ACP, session/request_permission).

Dziennik audytowy: agent_briefing_start, każde wywołanie narzędzia (agent_tool), agent_briefing z odpowiedzią
albo z błędem (np. brak modelu AGENT_MODEL w Ollamie). Dashboard pokazuje odprawę w panelu zgłoszenia.

BHL_AGENT=0 wyłącza odprawy (testy backendu). Agent woła API pod BHL_API (domyślnie http://127.0.0.1:8000),
więc musi to być adres tego samego backendu.
"""
import os
import sys
import threading

from . import repo

ACTOR = "agent"


def enabled() -> bool:
    return os.environ.get("BHL_AGENT", "1") != "0"


def agent_model() -> str:
    from agent.llm import AGENT_MODEL
    return os.environ.get("AGENT_MODEL", AGENT_MODEL)


def require_agent_model() -> None:
    """ModelUnavailable z komunikatem, gdy w Ollamie nie ma modelu agenta (ten sam komunikat co dla CLEANER_MODEL)."""
    from agent.llm import OLLAMA_URL
    from ai.health import require_model
    require_model(agent_model(), os.environ.get("OLLAMA_URL", OLLAMA_URL), env="AGENT_MODEL")


def brief(incident_id: int, wait: bool = False):
    """Odprawa agenta dla świeżo ocenionego zgłoszenia. Domyślnie w tle (nie blokuje oceny); wait=True dla testów."""
    if not enabled():
        return None
    repo.log_tool_call(ACTOR, "agent_briefing_start", {"incident_id": incident_id}, {"model": agent_model()})
    if wait:
        return run(incident_id)
    threading.Thread(target=run, args=(incident_id,), daemon=True, name=f"agent-{incident_id}").start()
    return None


def _event(inc: dict) -> str:
    from agent.events import new_incident_event
    f = inc.get("fields", {})
    ev = inc.get("evaluation") or {}
    fields = {k: v for k, v in (("address", inc.get("address")), ("victims", inc.get("victims")),
                                ("located", inc.get("lat") is not None)) if v is not None}
    gap = ev.get("gap") or {}
    evaluation = {"priority": (f.get("priority") or {}).get("value"), "scenario": (f.get("scenario") or {}).get("value"),
                  "reasons": ev.get("reasons", [])}
    if gap.get("eta_min") is not None and gap.get("window_min") is not None:
        evaluation["gap_minutes"] = round(max(gap["eta_min"] - gap["window_min"], 0), 1)
    labels = {k: {"value": v.get("value"), "confidence": v.get("confidence") or 0.0} for k, v in (inc.get("labels") or {}).items()}
    return new_incident_event(inc["id"], inc.get("summary") or "", fields, labels, evaluation)


def _short(result, n=300):
    s = result if isinstance(result, str) else repr(result)
    return s if len(s) <= n else s[:n] + "…"


def run(incident_id: int, llm=None) -> dict:
    """Jeden przebieg agenta. Zwraca wpis odprawy (też zapisany w dzienniku). Nigdy nie rzuca: błąd = wpis z error."""
    from agent.agent import Agent, deny_all
    try:
        if llm is None:
            from agent.llm import OllamaChat
            require_agent_model()
            llm = OllamaChat(model=agent_model())
        event = _event(repo.get_incident(incident_id))

        def audit(rec):
            repo.log_tool_call(ACTOR, "agent_tool", {"incident_id": incident_id, "tool": rec.name, **rec.arguments},
                               {"status": rec.status, "result": _short(rec.result)})

        res = Agent(llm, channel="dispatcher", approve=deny_all, audit=audit).run(event)
        out = {"reply": res.reply, "tools": [r.name for r in res.tool_calls], "steps": res.steps,
               "stop_reason": res.stop_reason,
               "proposed": [{"tool": r.name, "arguments": r.arguments} for r in res.tool_calls if r.status == "denied"]}
        repo.log_tool_call(ACTOR, "agent_briefing", {"incident_id": incident_id}, out)
        return out
    except Exception as e:                                   # noqa: BLE001 - błąd ma trafić do panelu, nie zabić wątku
        print(f"[agent] odprawa #{incident_id}: {e}", file=sys.stderr)
        out = {"error": str(e)}
        try:
            repo.log_tool_call(ACTOR, "agent_briefing", {"incident_id": incident_id}, out, "błąd")
        except Exception:                                    # noqa: BLE001 - np. baza testu już usunięta
            pass
        return out
