"""Sprawdzenie, czy Ollama ma model (ai/health.py)."""
import httpx
import pytest

from ai import health


def fake_get(models=None, error=None):
    def get(url, timeout):
        if error:
            raise error
        return httpx.Response(200, json={"models": [{"name": n} for n in models]}, request=httpx.Request("GET", url))
    return get


def test_model_present(monkeypatch):
    monkeypatch.setattr(health.httpx, "get", fake_get(["qwen3:4b", "llama3:latest"]))
    health.require_model("qwen3:4b", "http://x")
    health.require_model("llama3", "http://x")                    # bez tagu = :latest


def test_model_missing_names_the_fix(monkeypatch):
    monkeypatch.setattr(health.httpx, "get", fake_get(["llama3:latest"]))
    with pytest.raises(health.ModelUnavailable, match=r"Nie znaleziono modelu qwen3:4b.*dostępne: llama3:latest.*ollama pull qwen3:4b"):
        health.require_model("qwen3:4b", "http://x")


def test_ollama_not_running(monkeypatch):
    monkeypatch.setattr(health.httpx, "get", fake_get(error=httpx.ConnectError("refused")))
    with pytest.raises(health.ModelUnavailable, match="Nie mogę połączyć się z Ollamą.*ollama serve"):
        health.require_model("qwen3:4b", "http://x")
