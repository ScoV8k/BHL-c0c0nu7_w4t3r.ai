"""Dispatcher agent: one local LLM (Ollama) picking tools in a loop with a step limit.

The model decides and orchestrates; code validates arguments, asks a human before dangerous
actions and audits every call. Tools come from tools.TOOLSETS by channel, so the volunteer
channel never sees dispatcher tools.
"""
import json
import sys
from dataclasses import asdict, dataclass, field
from typing import Callable

from .tools import TOOLSETS, Tool, validate_args

SYSTEM_PROMPT = """Jesteś asystentem operatora numeru alarmowego 112 w Polsce.
Zawsze odpowiadaj po polsku, krótko i konkretnie.
Używaj narzędzi (tools) do sprawdzenia każdego faktu na temat zdarzeń, jednostek i wolontariuszy. Nigdy nie zmyślaj liczb, identyfikatorów ani statusów.
Etykiety zdarzeń pochodzą z modelu basal-omni; etykiety oznaczone jako „to review” (do weryfikacji) są niepewne – wyraźnie o tym poinformuj.
Priorytet i scenariusz pochodzą z silnika reguł; wyjaśniasz je, ale nie zmieniasz ich samodzielnie.
Priorytety: P1 zagrożenie życia, P2 pilny, P3 normalny, P4 niski.
Scenariusze: 1 = tylko wolontariusze (bez jednostek służb), 2 = wolontariusz zabezpiecza czas oczekiwania do przyjazdu służb,
3 = wielu wolontariuszy (poszukiwania, usuwanie skutków klęsk żywiołowych), 4 = tylko służby (jednostki dysponowane za zgodą operatora).
Sugeruj działania dopasowane do scenariusza: w scenariuszach 1 i 3 proponuj find_volunteers / notify_volunteers, a nie jednostki służb.
Zadysponowanie jednostek oraz zamknięcie zdarzenia wymagają zgody operatora; jeśli wynik narzędzia wskazuje na odmowę,
poinformuj o tym operatora i nie ponawiaj próby.
Jeśli narzędzie zwróci błąd, popraw argumenty jednorazowo lub wyjaśnij problem operatorowi."""

VOLUNTEER_PROMPT = """Obsługujesz wiadomości SMS od wolontariuszy systemu wsparcia 112 w Polsce.
Odpowiadaj po polsku, w jednym lub dwóch krótkich zdaniach odpowiednich dla wiadomości SMS.
Każda wiadomość to SMS z telefonu wolontariusza. Przed udzieleniem odpowiedzi zawsze wykonaj akcję za pomocą odpowiedniego narzędzia:
- START -> register_volunteer(phone)
- TAK, NIE, KONIEC, STOP -> handle_sms_reply(phone, text) z komendą zapisaną wielkimi literami
- PROBLEM lub opis pogorszenia sytuacji -> report_problem(phone, description)
Następnie krótko potwierdź, co zostało zrobione. Nie możesz tworzyć zdarzeń ani niczego dysponować."""

PROMPTS = {"dispatcher": SYSTEM_PROMPT, "volunteer": VOLUNTEER_PROMPT}


def deny_all(name: str, args: dict) -> bool:
    """Default approval: refuse. Real approval comes from ACP session/request_permission."""
    return False


@dataclass
class ToolCallRecord:
    name: str
    arguments: dict
    status: str  # ok | error | denied | invalid | unknown_tool
    result: object = None
    call_id: str = ""  # stable id of this call within a run (ACP toolCallId)


@dataclass
class AgentResult:
    reply: str
    tool_calls: list = field(default_factory=list)
    steps: int = 0
    stop_reason: str = "answer"  # answer | max_steps | cancelled

    def to_dict(self) -> dict:
        return asdict(self)


class Agent:
    def __init__(self, llm, channel: str = "dispatcher", approve: Callable[[str, dict], bool] = deny_all,
                 audit: Callable[[ToolCallRecord], None] | None = None, max_steps: int = 6,
                 tools: list[Tool] | None = None,
                 on_tool_start: Callable[[str, str, dict], None] | None = None,
                 should_stop: Callable[[], bool] | None = None):
        if channel not in TOOLSETS:
            raise ValueError(f"unknown channel {channel!r}; use one of {list(TOOLSETS)}")
        self.llm = llm
        self.channel = channel
        self.tools = {t.name: t for t in (tools if tools is not None else TOOLSETS[channel])}
        self.approve = approve
        self.audit = audit or (lambda rec: None)
        self.max_steps = max_steps
        self.on_tool_start = on_tool_start or (lambda call_id, name, args: None)  # ACP: show the call before approval
        self.should_stop = should_stop or (lambda: False)  # ACP: session/cancel

    def run(self, event: str, history: list[dict] | None = None) -> AgentResult:
        messages = [{"role": "system", "content": PROMPTS[self.channel]}, *(history or []),
                    {"role": "user", "content": event}]
        schemas = [t.schema() for t in self.tools.values()]
        result = AgentResult(reply="")
        for step in range(1, self.max_steps + 1):
            if self.should_stop():
                result.stop_reason = "cancelled"
                result.reply = "Przerwano na prośbę operatora."
                return result
            result.steps = step
            msg = self.llm.chat(messages, schemas)
            if not msg["tool_calls"]:
                result.reply = msg["content"].strip()
                return result
            messages.append({"role": "assistant", "content": msg["content"],
                             "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}}
                                            for c in msg["tool_calls"]]})
            for i, call in enumerate(msg["tool_calls"]):
                call_id = f"call_{step}_{i}"
                self.on_tool_start(call_id, call["name"], call["arguments"])
                rec = self._execute(call["name"], call["arguments"])
                rec.call_id = call_id
                result.tool_calls.append(rec)
                self.audit(rec)
                payload = rec.result if rec.status == "ok" else {"error": rec.result, "status": rec.status}
                messages.append({"role": "tool", "tool_name": rec.name,
                                 "content": json.dumps(payload, ensure_ascii=False, default=str)})
        result.stop_reason = "max_steps"
        result.reply = "Nie udało się dokończyć zadania w limicie kroków. Sprawdź listę wywołanych narzędzi."
        return result

    def _execute(self, name: str, args: dict) -> ToolCallRecord:
        tool = self.tools.get(name)
        if tool is None:
            return ToolCallRecord(name, args, "unknown_tool",
                                  f"tool '{name}' is not available here; available: {', '.join(self.tools)}")
        error = validate_args(tool, args)
        if error:
            return ToolCallRecord(name, args, "invalid", error)
        if tool.needs_approval and not self.approve(name, args):
            return ToolCallRecord(name, args, "denied", "denied by operator, do not retry")
        try:
            return ToolCallRecord(name, args, "ok", tool.handler(**args))
        except Exception as e:  # a tool must never crash the agent
            print(f"tool {name} failed: {e!r}", file=sys.stderr)
            return ToolCallRecord(name, args, "error", f"{type(e).__name__}: {e}")
