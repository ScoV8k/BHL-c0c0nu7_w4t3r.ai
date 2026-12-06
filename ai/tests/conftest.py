import json
import pathlib
import sys
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ai.cleaner import Cleaner  # noqa: E402


def llm_json(address=None, kind=None, quote=None, victims="unknown", vquote=None, detail=None,
             clean_text="Opis zdarzenia.", summary="Streszczenie.", missing=()):
    return json.dumps({
        "clean_text": clean_text, "summary": summary,
        "address": {"value": address, "kind": kind or ("adres" if address else "brak"), "detail": detail, "quote": quote},
        "victims": {"value": victims, "quote": vquote}, "missing": list(missing),
    }, ensure_ascii=False)


class FakeClient:
    """Atrapa ollama.Client: oddaje kolejne odpowiedzi z listy (str albo wyjątek)."""

    def __init__(self, replies, gate: threading.Event | None = None):
        self.replies = list(replies)
        self.calls = []
        self.gate = gate
        self.entered = threading.Event()

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(5)
            self.gate = None  # blokuje tylko pierwsze wywołanie
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return {"message": {"content": reply}}


@pytest.fixture
def make_cleaner():
    def _make(replies, gate=None):
        client = FakeClient(replies, gate)
        return Cleaner(client=client, model="fake"), client
    return _make
