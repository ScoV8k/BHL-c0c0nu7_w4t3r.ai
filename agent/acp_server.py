"""ACP (Agent Client Protocol) server over stdio for JetBrains Air.

    python -m agent --acp        (Air starts it from ~/.jetbrains/acp.json)

Newline-delimited JSON-RPC 2.0: stdout carries ONLY protocol frames, every log goes to stderr.
The dispatcher agent (agent.Agent, channel "dispatcher") runs one prompt at a time per session in a
worker thread, so the reader thread can receive the operator's answer to session/request_permission.

Mapping onto the existing agent callbacks:
  on_tool_start -> session/update "tool_call" (status pending, shown in Air before any approval)
  approve       -> session/request_permission (Zatwierdź / Odrzuć); anything but "allow" is a denial
  audit         -> session/update "tool_call_update" + stderr + best-effort POST {BHL_API}/audit
  should_stop   -> session/cancel
Hand-written on the stdlib (no SDK dependency, works offline); follows ACP protocol version 1.
"""
import json
import os
import sys
import threading
import uuid
from typing import Callable, TextIO

from .agent import Agent, ToolCallRecord

PROTOCOL_VERSION = 1
HISTORY_LIMIT = 20  # messages kept per session (user + assistant), keeps the small model's context short

TOOL_KINDS = {
    "list_incidents": "read", "get_incident": "read", "queue_summary": "read", "explain_priority": "read",
    "get_resource_status": "read", "compute_gap": "read", "suggest_units": "think",
    "suggest_followup_questions": "think", "find_volunteers": "search", "classify_report": "think",
    "update_incident_field": "edit", "cancel_incident": "edit",
    "notify_volunteers": "execute", "dispatch_units": "execute", "edit_dispatch": "execute", "close_incident": "execute",
}
STOP_REASONS = {"answer": "end_turn", "max_steps": "max_turn_requests", "cancelled": "cancelled"}


def log(*a) -> None:
    print("[acp]", *a, file=sys.stderr, flush=True)


def _title(name: str, args: dict) -> str:
    inner = ", ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in args.items())
    return f"{name}({inner})"


def _text_block(obj) -> list:
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    return [{"type": "content", "content": {"type": "text", "text": text}}]


class Session:
    def __init__(self, sid: str):
        self.id = sid
        self.history: list[dict] = []
        self.cancelled = threading.Event()
        self.busy = threading.Lock()


class AcpServer:
    def __init__(self, inp: TextIO, out: TextIO, llm_factory: Callable[[], object], max_steps: int = 6,
                 api_url: str | None = None, api_token: str | None = None):
        self.inp, self.out = inp, out
        self.llm_factory = llm_factory
        self.max_steps = max_steps
        self.api_url = api_url.rstrip("/") if api_url else None
        self.api_token = api_token
        self.sessions: dict[str, Session] = {}
        self._write_lock = threading.Lock()
        self._next_id = 0
        self._pending: dict[int, dict] = {}  # our outgoing request id -> {"event", "result", "session"}
        self._pending_lock = threading.Lock()
        self._workers: list[threading.Thread] = []
        self._current_call: dict[str, str] = {}  # session id -> id of the tool call being executed

    # ---------- transport ----------

    def send(self, msg: dict) -> None:
        line = json.dumps({"jsonrpc": "2.0", **msg}, default=str)
        with self._write_lock:
            self.out.write(line + "\n")
            self.out.flush()

    def respond(self, req_id, result=None, error: dict | None = None) -> None:
        self.send({"id": req_id, "error": error} if error else {"id": req_id, "result": result})

    def notify(self, method: str, params: dict) -> None:
        self.send({"method": method, "params": params})

    def request(self, method: str, params: dict, session: Session) -> dict | None:
        """Send a request to the client and block (worker thread) until it answers or the session is cancelled."""
        with self._pending_lock:
            self._next_id += 1
            rid = self._next_id
            slot = {"event": threading.Event(), "result": None, "session": session.id}
            self._pending[rid] = slot
        self.send({"id": rid, "method": method, "params": params})
        slot["event"].wait()
        with self._pending_lock:
            self._pending.pop(rid, None)
        return slot["result"]

    def serve(self) -> None:
        for line in self.inp:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as e:
                log(f"bad JSON from client: {e}")
                self.respond(None, error={"code": -32700, "message": "Parse error"})
                continue
            self.dispatch(msg)
        for t in self._workers:  # stdin closed: let running prompts finish their frames
            t.join()

    def dispatch(self, msg: dict) -> None:
        method, req_id = msg.get("method"), msg.get("id")
        if method is None:  # a response to one of our requests
            with self._pending_lock:
                slot = self._pending.get(req_id)
            if slot:
                slot["result"] = msg.get("result")
                slot["event"].set()
            else:
                log(f"response to unknown request id {req_id!r}")
            return
        params = msg.get("params") or {}
        handler = {
            "initialize": self.on_initialize,
            "authenticate": lambda p: {},
            "session/new": self.on_session_new,
            "session/prompt": None,  # handled below, in a worker thread
            "session/cancel": self.on_session_cancel,
        }.get(method, "missing")
        if method == "session/prompt":
            t = threading.Thread(target=self._prompt_worker, args=(req_id, params), daemon=True)
            self._workers.append(t)
            t.start()
            return
        if handler == "missing":
            if req_id is not None:
                self.respond(req_id, error={"code": -32601, "message": f"Method not found: {method}"})
            return
        try:
            result = handler(params)
        except Exception as e:  # never crash the server on one bad request
            log(f"{method} failed: {e!r}")
            if req_id is not None:
                self.respond(req_id, error={"code": -32603, "message": str(e)})
            return
        if req_id is not None:
            self.respond(req_id, result)

    # ---------- protocol methods ----------

    def on_initialize(self, params: dict) -> dict:
        log(f"initialize from client {params.get('clientInfo')}, protocol {params.get('protocolVersion')}")
        return {"protocolVersion": PROTOCOL_VERSION,
                "agentCapabilities": {"loadSession": False,
                                      "promptCapabilities": {"image": False, "audio": False, "embeddedContext": False}},
                "authMethods": [],
                "agentInfo": {"name": "emergency-dispatcher-112", "title": "Dispatcher 112", "version": "0.1.0"}}

    def on_session_new(self, params: dict) -> dict:
        sid = f"sess_{uuid.uuid4().hex[:12]}"
        self.sessions[sid] = Session(sid)
        log(f"new session {sid}")
        return {"sessionId": sid}

    def on_session_cancel(self, params: dict) -> None:
        s = self.sessions.get(params.get("sessionId"))
        if not s:
            return
        s.cancelled.set()
        with self._pending_lock:  # an open permission prompt counts as cancelled = denied
            for slot in self._pending.values():
                if slot["session"] == s.id:
                    slot["result"] = {"outcome": {"outcome": "cancelled"}}
                    slot["event"].set()
        log(f"cancel {s.id}")

    def _prompt_worker(self, req_id, params: dict) -> None:
        try:
            self.respond(req_id, self.on_session_prompt(params))
        except KeyError as e:
            self.respond(req_id, error={"code": -32602, "message": f"Invalid params: {e}"})
        except Exception as e:
            log(f"session/prompt failed: {e!r}")
            self.respond(req_id, error={"code": -32603, "message": f"{type(e).__name__}: {e}"})

    def on_session_prompt(self, params: dict) -> dict:
        s = self.sessions.get(params["sessionId"])
        if s is None:
            raise KeyError(f"unknown sessionId {params['sessionId']!r}")
        text = "\n".join(b.get("text", "") for b in params.get("prompt", []) if b.get("type") == "text").strip()
        if not text:
            self._say(s, "Pusta wiadomość: wpisz polecenie dla agenta dyspozytora.")
            return {"stopReason": "end_turn"}
        if not s.busy.acquire(blocking=False):
            raise RuntimeError("another prompt is still running in this session")
        try:
            s.cancelled.clear()
            agent = Agent(self.llm_factory(), channel="dispatcher", max_steps=self.max_steps,
                          approve=lambda name, args: self._approve(s, name, args),
                          audit=lambda rec: self._audit(s, rec),
                          on_tool_start=lambda cid, name, args: self._tool_start(s, cid, name, args),
                          should_stop=s.cancelled.is_set)
            res = agent.run(text, history=list(s.history))
            if s.cancelled.is_set():
                res.stop_reason = "cancelled"
            if res.reply and res.stop_reason != "cancelled":
                self._say(s, res.reply)
            s.history += [{"role": "user", "content": text}, {"role": "assistant", "content": res.reply}]
            s.history = s.history[-HISTORY_LIMIT:]
            log(f"{s.id}: {len(res.tool_calls)} tool call(s), {res.steps} step(s), stop={res.stop_reason}")
            return {"stopReason": STOP_REASONS.get(res.stop_reason, "end_turn")}
        finally:
            s.busy.release()

    # ---------- agent callbacks ----------

    def _say(self, s: Session, text: str) -> None:
        self.notify("session/update", {"sessionId": s.id, "update": {
            "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}})

    def _tool_start(self, s: Session, call_id: str, name: str, args: dict) -> None:
        self._current_call[s.id] = call_id  # approve() only gets (name, args); calls run one by one
        self.notify("session/update", {"sessionId": s.id, "update": {
            "sessionUpdate": "tool_call", "toolCallId": call_id, "title": _title(name, args),
            "kind": TOOL_KINDS.get(name, "other"), "status": "pending", "rawInput": args}})

    def _approve(self, s: Session, name: str, args: dict) -> bool:
        if s.cancelled.is_set():
            return False
        call_id = self._current_call.get(s.id, "")
        log(f"asking operator to approve {name}")
        res = self.request("session/request_permission", {
            "sessionId": s.id,
            "toolCall": {"toolCallId": call_id, "title": _title(name, args),
                         "kind": TOOL_KINDS.get(name, "execute"), "status": "pending", "rawInput": args},
            "options": [{"optionId": "allow", "name": "Zatwierdź", "kind": "allow_once"},
                        {"optionId": "reject", "name": "Odrzuć", "kind": "reject_once"}]}, s)
        outcome = (res or {}).get("outcome") or {}
        ok = outcome.get("outcome") == "selected" and outcome.get("optionId") == "allow"
        log(f"{name}: {'approved' if ok else 'denied'} by operator")
        return ok

    def _audit(self, s: Session, rec: ToolCallRecord) -> None:
        log(f"[audit] {rec.name} {rec.status}")
        ok = rec.status == "ok"
        self.notify("session/update", {"sessionId": s.id, "update": {
            "sessionUpdate": "tool_call_update", "toolCallId": rec.call_id,
            "status": "completed" if ok else "failed",
            "content": _text_block(rec.result if ok else {"status": rec.status, "error": rec.result}),
            "rawOutput": rec.result}})
        if self.api_url:
            threading.Thread(target=self._post_audit, args=(rec,), daemon=True).start()

    def _post_audit(self, rec: ToolCallRecord) -> None:
        import httpx
        headers = {"X-Role": "agent"}
        if self.api_token:
            headers["X-Token"] = self.api_token
        try:
            httpx.post(f"{self.api_url}/audit", timeout=3.0, headers=headers, json={
                "actor": "agent", "action": f"tool:{rec.name}", "args": rec.arguments,
                "result": rec.result if isinstance(rec.result, (dict, list)) else {"value": rec.result},
                "reason": f"ACP (Air), status {rec.status}"}).raise_for_status()
        except Exception as e:
            log(f"audit POST failed (ignored): {e!r}")


def serve(max_steps: int = 6) -> None:
    """Entry point for Air. Keeps the real stdout for protocol frames and sends every print() to stderr."""
    from .llm import AGENT_MODEL, OllamaChat
    proto_out = sys.stdout
    sys.stdout = sys.stderr
    server = AcpServer(sys.stdin, proto_out, llm_factory=OllamaChat, max_steps=max_steps,
                       api_url=os.environ.get("BHL_API") or None, api_token=os.environ.get("BHL_AGENT_TOKEN") or None)
    log(f"ready (model {AGENT_MODEL}, audit API {server.api_url or 'off'})")
    server.serve()
