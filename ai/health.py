"""Czy modele są dostępne, zanim cokolwiek uruchomimy. Komunikaty po polsku trafiają wprost do dyspozytora."""
import httpx

from . import config


class ModelUnavailable(RuntimeError):
    """Model nie działa albo nie jest pobrany. Treść = komunikat dla dyspozytora (z poleceniem naprawy)."""


def ollama_models(host: str = config.OLLAMA_HOST, timeout: float = 3.0) -> list[str]:
    """Nazwy modeli pobranych w Ollamie (GET /api/tags). Brak serwera -> ModelUnavailable."""
    try:
        r = httpx.get(f"{host.rstrip('/')}/api/tags", timeout=timeout)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise ModelUnavailable(f"Nie mogę połączyć się z Ollamą ({host}): {type(e).__name__}. "
                               "Uruchom: ollama serve") from e
    return [m.get("name", "") for m in r.json().get("models", [])]


def require_model(model: str = config.CLEANER_MODEL, host: str = config.OLLAMA_HOST, env: str = "CLEANER_MODEL") -> None:
    """Rzuca ModelUnavailable, gdy Ollama nie działa albo nie ma modelu `model` (nazwa bez tagu = :latest)."""
    names = ollama_models(host)
    wanted = {model, f"{model}:latest"} if ":" not in model else {model}
    if not wanted & set(names):
        have = ", ".join(names) or "brak"
        raise ModelUnavailable(f"Nie znaleziono modelu {model} w Ollamie ({host}); dostępne: {have}. "
                               f"Uruchom: ollama pull {model} (albo ustaw {env})")
