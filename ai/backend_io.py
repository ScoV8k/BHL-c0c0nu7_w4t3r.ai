"""Połączenie z backendem (claude_database.md, „Dane dla LLM czyszczącego”).

Odczyt: repo.get_llm_input(incident_id) albo GET /incidents/{id}/llm_input.
Zapis: evaluate_payload() buduje treść POST /incidents/{id}/evaluate, ale niczego nie wysyła.
"""
from typing import Optional

from .pipeline import Pipeline
from .schemas import PipelineResult


def load_llm_input(incident_id: int, api_url: Optional[str] = None) -> dict:
    """{"incident_id", "source", "transcript", "chunks"}. Bez api_url czyta bazę przez repo
    (jak whisper/transcribe_to_db.py), z api_url przez HTTP."""
    if api_url:
        import httpx

        resp = httpx.get(f"{api_url.rstrip('/')}/incidents/{incident_id}/llm_input", timeout=10)
        resp.raise_for_status()
        return resp.json()
    from backend.app import repo

    return repo.get_llm_input(incident_id)


def clean_incident(incident_id: int, pipeline: Optional[Pipeline] = None,
                   api_url: Optional[str] = None) -> PipelineResult:
    """Cała rozmowa zgłoszenia przez LLM czyszczący (i basal, jeśli podłączony)."""
    data = load_llm_input(incident_id, api_url)
    pipe = pipeline or Pipeline()
    return pipe.on_transcript(data["incident_id"], data["transcript"], data["source"], seq=max(data["chunks"], 1))


def evaluate_payload(res: PipelineResult) -> dict:
    """Treść POST /incidents/{id}/evaluate w części potoku AI: summary, fields, labels.
    `result` (priorytet, scenariusz, luka) dokłada silnik reguł. Pola ze statusem
    „do_sprawdzenia” też idą: backend nie nadpisuje adresu, tylko dopisuje sugestię."""
    return {
        "summary": res.summary or None,
        "fields": {"address": res.fields.address.value, "victims": res.fields.victims.value},
        "labels": {axis: lab.model_dump() for axis, lab in res.labels.items()},
    }
