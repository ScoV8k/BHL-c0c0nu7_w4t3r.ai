"""Live tests against the real Ollama model (and basal server). Skipped when they are not running.

Slow (5-30 s per case) and not fully deterministic: they check tool choice, not exact wording.
Run: .venv/bin/python -m pytest agent -q -m live
"""
import httpx
import pytest

from agent.agent import Agent
from agent.llm import AGENT_MODEL, OLLAMA_URL, OllamaChat
from basal import classify as basal

pytestmark = pytest.mark.live


def _ollama_ready() -> bool:
    try:
        names = [m["name"] for m in httpx.get(f"{OLLAMA_URL}/api/tags", timeout=2).json()["models"]]
        return AGENT_MODEL in names
    except Exception:
        return False


def _basal_ready() -> bool:
    try:
        httpx.get(basal.BASAL_URL, timeout=2)
        return True
    except Exception:
        return False


needs_ollama = pytest.mark.skipif(not _ollama_ready(), reason=f"Ollama or model {AGENT_MODEL} not available")


def names(res):
    return [c.name for c in res.tool_calls]


@needs_ollama
def test_resource_question_uses_tool():
    res = Agent(OllamaChat()).run("Ile mamy teraz wolnych karetek?")
    assert "get_resource_status" in names(res)
    assert "2" in res.reply


@needs_ollama
def test_dispatch_is_asked_and_denied():
    asked = []
    res = Agent(OllamaChat(), approve=lambda n, a: asked.append(n) or False).run("Wyślij karetkę do zgłoszenia 14")
    assert asked == ["dispatch_units"]
    # the model may look the incident up first; the dispatch itself must be denied and not retried
    assert [c.status for c in res.tool_calls if c.name == "dispatch_units"] == ["denied"]
    assert res.stop_reason == "answer"


@needs_ollama
def test_volunteer_sms_command():
    res = Agent(OllamaChat(), channel="volunteer").run("SMS od +48600100200: KONIEC")
    assert res.tool_calls and res.tool_calls[0].name == "handle_sms_reply"
    assert res.tool_calls[0].arguments == {"phone": "+48600100200", "text": "KONIEC"}


@needs_ollama
@pytest.mark.skipif(not _basal_ready(), reason="basal server not running")
def test_classify_report_with_real_basal():
    res = Agent(OllamaChat()).run(
        "Przyszedł SMS od obywatela: 'Pożar na klatce schodowej, dużo dymu, sąsiadka nie może wyjść'. Oceń go.")
    rec = next(c for c in res.tool_calls if c.name == "classify_report")
    assert rec.status == "ok" and rec.result["labels"]["event_type"]["value"] == "fire"
