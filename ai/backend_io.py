"""Połączenie z backendem (claude_database.md, „Dane dla LLM czyszczącego”).

Odczyt: repo.get_llm_input(incident_id) albo GET /incidents/{id}/llm_input.
Zapis: send_evaluation() wysyła evaluate_payload() na POST /incidents/{id}/evaluate z tokenem agenta (BHL_AGENT_TOKEN).
Ciągłe uruchamianie po rozmowie i po SMS: ai/worker.py.
"""
import os
from typing import Optional

from .pipeline import Pipeline
from .schemas import PipelineResult


def auth_headers() -> dict:
    """Nagłówki roli agenta (backend/app/auth.py): X-Role + X-Token z BHL_AGENT_TOKEN. Bez tokenu w env: tryb deweloperski
    backendu, wtedy nagłówek roli jest nieszkodliwy."""
    h = {"X-Role": "agent"}
    token = os.environ.get("BHL_AGENT_TOKEN")
    if token:
        h["X-Token"] = token
    return h


def http_client(api_url: str):
    import httpx

    return httpx.Client(base_url=api_url.rstrip("/"), headers=auth_headers(), timeout=30)


def load_llm_input(incident_id: int, api_url: Optional[str] = None, http=None) -> dict:
    """{"incident_id", "source", "transcript", "chunks"}. Bez api_url czyta bazę przez repo
    (jak whisper/transcribe_to_db.py), z api_url (albo gotowym klientem `http`) przez HTTP z tokenem agenta."""
    if api_url or http:
        http = http or http_client(api_url)
        resp = http.get(f"/incidents/{incident_id}/llm_input")
        resp.raise_for_status()
        return resp.json()
    from backend.app import repo

    return repo.get_llm_input(incident_id)


def clean_incident(incident_id: int, pipeline: Optional[Pipeline] = None,
                   api_url: Optional[str] = None, http=None) -> PipelineResult:
    """Cała rozmowa zgłoszenia przez LLM czyszczący (i basal, jeśli podłączony)."""
    data = load_llm_input(incident_id, api_url, http)
    pipe = pipeline or Pipeline()
    return pipe.on_transcript(data["incident_id"], data["transcript"], data["source"], seq=max(data["chunks"], 1))


def send_evaluation(incident_id: int, res: PipelineResult, api_url: Optional[str] = None, http=None) -> dict:
    """POST /incidents/{id}/evaluate z wynikiem potoku (bez `result`: priorytet, ETA i scenariusz liczy backend).
    Błąd HTTP (np. 401 przy złym tokenie, 422 przy zamkniętym zgłoszeniu) podnosi wyjątek, nie jest połykany."""
    http = http or http_client(api_url)
    resp = http.post(f"/incidents/{incident_id}/evaluate", json=evaluate_payload(res))
    resp.raise_for_status()
    return resp.json()


def process_incident(incident_id: int, pipeline: Optional[Pipeline] = None, api_url: Optional[str] = None,
                     http=None) -> tuple[PipelineResult, dict]:
    """Pobierz rozmowę -> potok AI -> zapisz wynik w backendzie. Zwraca (wynik potoku, odpowiedź backendu)."""
    res = clean_incident(incident_id, pipeline, api_url, http)
    return res, send_evaluation(incident_id, res, api_url, http)


def evaluate_payload(res: PipelineResult) -> dict:
    """Treść POST /incidents/{id}/evaluate w części potoku AI: summary, fields, labels.
    `result` (priorytet, scenariusz, luka) dokłada silnik reguł. Pola ze statusem
    „do_sprawdzenia” też idą: backend nie nadpisuje adresu, tylko dopisuje sugestię."""
    return {
        "summary": res.summary or None,
        "fields": {"address": res.fields.address.value, "victims": res.fields.victims.value},
        "labels": {axis: lab.model_dump() for axis, lab in res.labels.items()},
    }
