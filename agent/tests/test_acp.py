"""ACP server tests: the server talks newline-delimited JSON-RPC over pipes, like JetBrains Air. No network."""
import io
import json
import os
import queue
import subprocess
import sys
import threading
import pathlib

import pytest

from agent.acp_server import AcpServer
from agent.tests.test_agent import FakeLLM, call, say

ROOT = pathlib.Path(__file__).resolve().parents[2]


class Client:
    """Fake ACP client: writes requests into the server's stdin, collects every stdout frame."""

    def __init__(self, llm):
        r_in, w_in = os.pipe()
        r_out, w_out = os.pipe()
        self.to_server = os.fdopen(w_in, "w", buffering=1)
        self.from_server = os.fdopen(r_out, "r")
        self.server = AcpServer(os.fdopen(r_in, "r"), os.fdopen(w_out, "w", buffering=1), llm_factory=lambda: llm)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self.frames: queue.Queue = queue.Queue()
        self.raw: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()

    def _run(self):
        self.server.serve()
        self.server.out.close()

    def _read(self):
        for line in self.from_server:
            self.raw.append(line)
            self.frames.put(json.loads(line))

    def send(self, **msg):
        self.to_server.write(json.dumps({"jsonrpc": "2.0", **msg}) + "\n")

    def next(self, timeout=5):
        return self.frames.get(timeout=timeout)

    def until_response(self, req_id, on_request=None):
        """Collect frames until the response to req_id; answer server requests with on_request(frame)."""
        seen = []
        while True:
            f = self.next()
            seen.append(f)
            if "method" in f and "id" in f and on_request:
                self.send(id=f["id"], result=on_request(f))
            elif f.get("id") == req_id and "method" not in f:
                return f, seen

    def open_session(self):
        self.send(id=1, method="initialize", params={"protocolVersion": 1, "clientCapabilities": {}})
        init, _ = self.until_response(1)
        self.send(id=2, method="session/new", params={"cwd": "/tmp", "mcpServers": []})
        new, _ = self.until_response(2)
        return init, new["result"]["sessionId"]

    def prompt(self, sid, text, req_id=3, on_request=None):
        self.send(id=req_id, method="session/prompt",
                  params={"sessionId": sid, "prompt": [{"type": "text", "text": text}]})
        return self.until_response(req_id, on_request)


def updates(frames, kind):
    return [f["params"]["update"] for f in frames
            if f.get("method") == "session/update" and f["params"]["update"]["sessionUpdate"] == kind]


def test_initialize_and_session():
    c = Client(FakeLLM())
    init, sid = c.open_session()
    assert init["result"]["protocolVersion"] == 1
    assert init["result"]["agentCapabilities"]["loadSession"] is False
    assert sid.startswith("sess_")


def test_prompt_streams_tool_call_and_answer():
    c = Client(FakeLLM(call("queue_summary"), say("Najpilniejsze jest #14 (P1).")))
    _, sid = c.open_session()
    resp, frames = c.prompt(sid, "Co jest teraz najpilniejsze?")
    assert resp["result"] == {"stopReason": "end_turn"}
    start, = updates(frames, "tool_call")
    done, = updates(frames, "tool_call_update")
    assert start["title"].startswith("queue_summary") and start["kind"] == "read" and start["status"] == "pending"
    assert done["toolCallId"] == start["toolCallId"] and done["status"] == "completed"
    assert done["rawOutput"]["open"] >= 1  # seeded backend (seed=42)
    msg, = updates(frames, "agent_message_chunk")
    assert msg["content"]["text"] == "Najpilniejsze jest #14 (P1)."
    for line in c.raw:  # stdout carries only JSON-RPC 2.0 frames
        assert json.loads(line)["jsonrpc"] == "2.0"


@pytest.mark.parametrize("option,status", [("allow", "completed"), ("reject", "failed")])
def test_dangerous_tool_asks_permission(option, status):
    llm = FakeLLM(call("dispatch_units", incident_id=7, unit_type="karetka", count=1), say("Gotowe."))
    c = Client(llm)
    _, sid = c.open_session()
    asked = []

    def answer(req):
        asked.append(req)
        return {"outcome": {"outcome": "selected", "optionId": option}}

    resp, frames = c.prompt(sid, "Wyślij karetkę do 7", on_request=answer)
    assert resp["result"]["stopReason"] == "end_turn"
    req, = asked
    assert req["method"] == "session/request_permission"
    assert req["params"]["toolCall"]["rawInput"] == {"incident_id": 7, "unit_type": "karetka", "count": 1}
    assert {o["kind"] for o in req["params"]["options"]} == {"allow_once", "reject_once"}
    start, = updates(frames, "tool_call")
    done, = updates(frames, "tool_call_update")
    assert req["params"]["toolCall"]["toolCallId"] == start["toolCallId"] == done["toolCallId"]
    assert done["status"] == status
    tool_msg = [m for m in llm.requests[1]["messages"] if m["role"] == "tool"][0]
    assert ("denied" in tool_msg["content"]) == (option == "reject")


def test_history_is_kept_within_session():
    llm = FakeLLM(say("Pierwsza."), say("Druga."))
    c = Client(llm)
    _, sid = c.open_session()
    c.prompt(sid, "raz", req_id=3)
    c.prompt(sid, "dwa", req_id=4)
    roles = [(m["role"], m["content"]) for m in llm.requests[1]["messages"][1:]]
    assert roles == [("user", "raz"), ("assistant", "Pierwsza."), ("user", "dwa")]


def test_cancel_while_waiting_for_permission():
    c = Client(FakeLLM(call("close_incident", incident_id=14)))
    _, sid = c.open_session()
    c.send(id=3, method="session/prompt", params={"sessionId": sid, "prompt": [{"type": "text", "text": "zamknij 14"}]})
    while True:  # wait for the permission request, then cancel instead of answering
        f = c.next()
        if f.get("method") == "session/request_permission":
            c.send(method="session/cancel", params={"sessionId": sid})
            c.send(id=f["id"], result={"outcome": {"outcome": "cancelled"}})
            break
    resp, frames = c.until_response(3)
    assert resp["result"]["stopReason"] == "cancelled"
    assert updates(frames, "tool_call_update")[0]["status"] == "failed"


def test_unknown_method_and_session():
    c = Client(FakeLLM())
    c.send(id=9, method="session/load", params={})
    resp, _ = c.until_response(9)
    assert resp["error"]["code"] == -32601
    resp, _ = c.prompt("nope", "hej", req_id=10)
    assert resp["error"]["code"] == -32602


def test_cli_stdout_is_protocol_only():
    """python -m agent --acp: initialize + session/new without any LLM call; stdout must be pure JSON-RPC."""
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}},
            {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": "/tmp", "mcpServers": []}}]
    p = subprocess.run([sys.executable, "-m", "agent", "--acp"], cwd=ROOT, capture_output=True, text=True, timeout=30,
                       input="".join(json.dumps(r) + "\n" for r in reqs))
    lines = p.stdout.splitlines()
    assert [json.loads(l)["id"] for l in lines] == [1, 2], p.stderr
    assert "[acp] ready" in p.stderr
