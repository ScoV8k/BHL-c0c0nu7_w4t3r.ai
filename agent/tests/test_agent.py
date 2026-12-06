"""Unit tests for the agent loop, tools and Ollama client. No network: the LLM is scripted."""
import json

import httpx
import pytest

from agent import api, tools as T
from agent.agent import Agent, PROMPTS
from agent.events import new_incident_event
from agent.llm import OllamaChat, parse_message
from basal import classify as basal


class FakeLLM:
    """Returns scripted messages in order and records every request (the agent's input to the LLM)."""

    def __init__(self, *script):
        self.script = list(script)
        self.requests = []

    def chat(self, messages, tools):
        self.requests.append({"messages": [dict(m) for m in messages], "tools": tools})
        return self.script.pop(0)


def say(text):
    return {"content": text, "tool_calls": []}


def call(name, **args):
    return {"content": "", "tool_calls": [{"name": name, "arguments": args}]}


def tool_messages(req):
    return [m for m in req["messages"] if m["role"] == "tool"]


def tool_names(req):
    return {t["function"]["name"] for t in req["tools"]}


# ---------- loop: input and output ----------

def test_plain_answer_no_tools():
    llm = FakeLLM(say("Dzień dobry."))
    res = Agent(llm).run("Cześć")
    assert (res.reply, res.tool_calls, res.steps, res.stop_reason) == ("Dzień dobry.", [], 1, "answer")
    msgs = llm.requests[0]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert msgs[0]["content"] == PROMPTS["dispatcher"] and msgs[1]["content"] == "Cześć"
    assert tool_names(llm.requests[0]) == {t.name for t in T.DISPATCHER_TOOLS}


def test_tool_result_goes_back_to_model():
    llm = FakeLLM(call("get_resource_status"), say("Wolne karetki: 2."))
    res = Agent(llm).run("Ile jest wolnych karetek?")
    assert res.reply == "Wolne karetki: 2." and res.steps == 2
    assert [(c.name, c.status) for c in res.tool_calls] == [("get_resource_status", "ok")]
    second = llm.requests[1]["messages"]
    assert second[2]["role"] == "assistant" and second[2]["tool_calls"][0]["function"]["name"] == "get_resource_status"
    [tm] = tool_messages(llm.requests[1])
    assert tm["tool_name"] == "get_resource_status"
    assert json.loads(tm["content"])["karetka"]["wolna"] == 3      # counted by the DB (seed=42)


def test_several_calls_in_one_message():
    llm = FakeLLM({"content": "", "tool_calls": [{"name": "get_incident", "arguments": {"incident_id": 6}},
                                                 {"name": "compute_gap", "arguments": {"incident_id": 6}}]},
                  say("ok"))
    res = Agent(llm).run("Zgłoszenie 6?")
    assert [c.status for c in res.tool_calls] == ["ok", "ok"]
    assert len(tool_messages(llm.requests[1])) == 2
    assert res.tool_calls[1].result["gap_minutes"] == 18           # ETA 28 min, window 10 min (seed)
    assert res.tool_calls[0].result["rules"]["gap"]["unit"] == "karetka"


@pytest.mark.parametrize("args,err", [
    ({}, "missing required"),
    ({"incident_id": "14"}, "must be of type integer"),
    ({"incident_id": 14, "foo": 1}, "unknown argument"),
])
def test_invalid_args_are_rejected_and_reported(args, err):
    llm = FakeLLM(call("get_incident", **args), say("Popraw."))
    res = Agent(llm).run("x")
    rec = res.tool_calls[0]
    assert rec.status == "invalid" and err in rec.result
    assert err in json.loads(tool_messages(llm.requests[1])[0]["content"])["error"]


def test_enum_validation():
    llm = FakeLLM(call("dispatch_units", incident_id=14, unit_type="helikopter", count=1), say("x"))
    rec = Agent(llm, approve=lambda n, a: True).run("x").tool_calls[0]
    assert rec.status == "invalid" and "karetka" in rec.result


def test_unknown_tool_does_not_crash():
    llm = FakeLLM(call("drop_database"), say("Nie mogę."))
    res = Agent(llm).run("x")
    assert res.tool_calls[0].status == "unknown_tool" and res.reply == "Nie mogę."


def test_tool_exception_becomes_error():
    llm = FakeLLM(call("get_incident", incident_id=999), say("Nie ma takiego zgłoszenia."))
    rec = Agent(llm).run("x").tool_calls[0]
    assert rec.status == "error" and "404" in rec.result and "999" in rec.result


# ---------- approval and channels ----------

def test_dangerous_tool_denied_by_default():
    ran = []
    tools = [T.Tool("dispatch_units", "d", {"properties": {}}, lambda: ran.append(1), needs_approval=True)]
    llm = FakeLLM(call("dispatch_units"), say("Operator odmówił."))
    res = Agent(llm, tools=tools).run("Wyślij karetkę")
    assert res.tool_calls[0].status == "denied" and ran == []
    assert "denied" in tool_messages(llm.requests[1])[0]["content"]


def test_dangerous_tool_runs_after_approval():
    asked = []
    llm = FakeLLM(call("dispatch_units", incident_id=7, unit_type="karetka", count=1), say("Wysłano."))
    res = Agent(llm, approve=lambda n, a: asked.append((n, a)) or True).run("Wyślij karetkę do 7")
    assert asked == [("dispatch_units", {"incident_id": 7, "unit_type": "karetka", "count": 1})]
    rec = res.tool_calls[0]
    assert rec.status == "ok" and len(rec.result["dispatched"]) == 1
    assert [u["callsign"] for u in api.get("/incidents/7")["units"]] == rec.result["dispatched"]   # written by the backend


def test_approval_flags_match_doc():
    assert {t.name for t in T.DISPATCHER_TOOLS if t.needs_approval} == {"dispatch_units", "edit_dispatch", "close_incident",
                                                                         "cancel_incident"}
    assert not any(t.needs_approval for t in T.VOLUNTEER_TOOLS)


def test_volunteer_channel_has_no_dispatcher_tools():
    llm = FakeLLM(call("dispatch_units", incident_id=14, unit_type="karetka", count=1), say("Nie."))
    res = Agent(llm, channel="volunteer", approve=lambda n, a: True).run("wyślij karetkę")
    sent = tool_names(llm.requests[0])
    assert sent == {t.name for t in T.VOLUNTEER_TOOLS}
    assert not sent & {t.name for t in T.DISPATCHER_TOOLS}
    assert res.tool_calls[0].status == "unknown_tool"
    assert llm.requests[0]["messages"][0]["content"] == PROMPTS["volunteer"]


def test_unknown_channel():
    with pytest.raises(ValueError):
        Agent(FakeLLM(), channel="obywatel")


# ---------- limits and audit ----------

def test_max_steps():
    llm = FakeLLM(*[call("queue_summary")] * 3)
    res = Agent(llm, max_steps=3).run("x")
    assert res.stop_reason == "max_steps" and res.steps == 3 and len(res.tool_calls) == 3 and res.reply


def test_audit_gets_every_call_including_rejected():
    log = []
    llm = FakeLLM({"content": "", "tool_calls": [{"name": "queue_summary", "arguments": {}},
                                                 {"name": "nope", "arguments": {}},
                                                 {"name": "close_incident", "arguments": {"incident_id": 14}}]},
                  say("ok"))
    Agent(llm, audit=log.append).run("x")
    assert [(r.name, r.status) for r in log] == [("queue_summary", "ok"), ("nope", "unknown_tool"),
                                                ("close_incident", "denied")]


def test_result_is_json_serializable():
    llm = FakeLLM(call("get_incident", incident_id=6), say("ok"))
    d = Agent(llm).run("x").to_dict()
    assert json.loads(json.dumps(d))["tool_calls"][0]["name"] == "get_incident"


# ---------- basal output in the agent ----------

def _labels(review_axis="hands_demand"):
    """Labels in the basal.classify() format: every axis sure, one uncertain."""
    out = {}
    for axis, q in basal.QUESTIONS.items():
        value = next(iter(q["criteria"])) if q["type"] == "choice" else False
        out[axis] = T._label(value, 1.0)
    out[review_axis] = T._label("high", 0.55)
    return out


def test_get_incident_returns_backend_labels_and_rules():
    rec = Agent(FakeLLM(call("get_incident", incident_id=6), say("ok"))).run("x").tool_calls[0]
    inc = rec.result
    assert inc["id"] == 6 and inc["priority"] == "P1" and inc["scenario"] == 2 and inc["version"] >= 1
    assert inc["labels"] and all(set(lab) <= {"value", "confidence", "to_review"} for lab in inc["labels"].values())
    assert inc["rules"]["skills_required"] == ["first_aid"]


def test_new_incident_event_contains_basal_labels():
    labels = _labels()
    text = new_incident_event(15, "Zalana piwnica", {"address": "Wał Miedzeszyński 45"}, labels,
                              {"priority": "P4", "scenario": 1, "reasons": ["woda bez zagrożenia życia"]})
    assert "#15" in text and "Zalana piwnica" in text and "address=Wał Miedzeszyński 45" in text
    for axis in basal.QUESTIONS:
        assert axis in text
    assert "life_danger = false (confidence 1.00)" in text
    assert "hands_demand = high (confidence 0.55) (to review)" in text
    assert text.count("(to review)") == 1
    assert "priority=P4" in text and "scenario=1" in text


def test_event_is_passed_to_model_unchanged():
    event = new_incident_event(6, "Zasłabnięcie", {}, _labels())
    llm = FakeLLM(say("P1, zasłabnięcie."))
    Agent(llm).run(event)
    assert llm.requests[0]["messages"][-1]["content"] == event


def test_classify_report_calls_basal(monkeypatch):
    fake = {"labels": {**_labels(), "event_type": T._label("medical", 0.9)}, "model": "basal-omni"}
    seen = []
    monkeypatch.setattr(basal, "classify", lambda text: seen.append(text) or fake)
    llm = FakeLLM(call("classify_report", text="Mężczyzna zasłabł"), say("medyczne"))
    rec = Agent(llm).run("Oceń SMS").tool_calls[0]
    assert seen == ["Mężczyzna zasłabł"] and rec.status == "ok" and rec.result == fake
    assert json.loads(tool_messages(llm.requests[1])[0]["content"])["labels"]["event_type"]["value"] == "medical"


# ---------- tools write only through the backend API ----------

def test_update_field_respects_version_and_operator():
    v = api.get("/incidents/7")["version"]
    llm = FakeLLM(call("update_incident_field", incident_id=7, field="victims", value="2-5", version=v),
                  call("update_incident_field", incident_id=7, field="victims", value="6+", version=v), say("ok"))
    first, stale = Agent(llm).run("x").tool_calls
    assert first.status == "ok" and api.get("/incidents/7")["victims"] == "2-5"
    assert stale.result["ok"] is False and "409" in stale.result["error"] and stale.result["current_version"] == v + 1


def test_queue_and_suggestions():
    llm = FakeLLM(call("queue_summary"), call("suggest_units", incident_id=6), call("explain_priority", incident_id=6), say("ok"))
    q, units, why = Agent(llm).run("x").tool_calls
    assert q.result["open"] >= 8 and q.result["top"][0]["priority"] == "P1"
    assert any(r.get("help_gap_min") == 18 for r in q.result["top"])
    assert units.status == "ok" and why.result["priority"] == "P1"


def test_find_and_notify_volunteers_via_api():
    llm = FakeLLM(call("find_volunteers", incident_id=7, limit=2), say("ok"))
    found = Agent(llm).run("x").tool_calls[0].result
    assert found and all("distance_km" in v for v in found)
    llm = FakeLLM(call("notify_volunteers", incident_id=7, volunteer_ids=[found[0]["id"]]), say("ok"))
    rec = Agent(llm).run("x").tool_calls[0]
    assert rec.status == "ok" and rec.result["notified"] == [found[0]["id"]]


def test_volunteer_channel_sms_goes_to_state_machine():
    llm = FakeLLM({"content": "", "tool_calls": [{"name": "register_volunteer", "arguments": {"phone": "+48500999111", "name": "Ola"}}]}, say("ok"))
    rec = Agent(llm, channel="volunteer").run("START").tool_calls[0]
    vid = rec.result["volunteer_id"]
    assert api.get(f"/volunteers/{vid}")["name"] == "Ola"
    llm = FakeLLM(call("update_volunteer_profile", volunteer_id=vid, skills=["teleport"]), say("ok"))
    assert Agent(llm, channel="volunteer").run("x").tool_calls[0].status == "error"   # backend validates skills


def test_close_needs_approval_and_goes_through_backend():
    llm = FakeLLM(call("close_incident", incident_id=7, note="ok"), say("ok"))
    assert Agent(llm).run("x").tool_calls[0].status == "denied" and api.get("/incidents/7")["status"] == "ocenione"
    llm = FakeLLM(call("close_incident", incident_id=7, note="ok"), say("ok"))
    assert Agent(llm, approve=lambda n, a: True).run("x").tool_calls[0].status == "ok"
    assert api.get("/incidents/7")["status"] == "zakonczone"
    assert any(a["action"] == "close_incident" for a in api.get("/audit", limit=10))


def test_classify_report_basal_down(monkeypatch):
    def down(text):
        raise ValueError("basal-omni unavailable: ConnectError")
    monkeypatch.setattr(basal, "classify", down)
    llm = FakeLLM(call("classify_report", text="x"), say("Klasyfikator nie działa."))
    res = Agent(llm).run("x")
    assert res.tool_calls[0].status == "error" and "unavailable" in res.tool_calls[0].result
    assert res.reply == "Klasyfikator nie działa."


# ---------- Ollama client: request and response format ----------

def test_ollama_request_and_response():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "get_incident", "arguments": {"incident_id": 14}}},
            {"function": {"name": "queue_summary", "arguments": "{}"}}]}})

    llm = OllamaChat(model="m", transport=httpx.MockTransport(handler))
    schemas = [T.DISPATCHER_TOOLS[0].schema()]
    out = llm.chat([{"role": "user", "content": "x"}], schemas)
    assert seen["path"] == "/api/chat"
    b = seen["body"]
    assert (b["model"], b["stream"], b["think"], b["tools"]) == ("m", False, False, schemas)
    assert b["messages"] == [{"role": "user", "content": "x"}]
    assert out == {"content": "", "tool_calls": [{"name": "get_incident", "arguments": {"incident_id": 14}},
                                                 {"name": "queue_summary", "arguments": {}}]}


def test_parse_message_bad_json_arguments():
    out = parse_message({"content": None, "tool_calls": [{"function": {"name": "x", "arguments": "{bad"}}]})
    assert out == {"content": "", "tool_calls": [{"name": "x", "arguments": {"_raw": "{bad"}}]}


def test_tool_schema_shape():
    s = next(t for t in T.DISPATCHER_TOOLS if t.name == "dispatch_units").schema()
    assert s["type"] == "function" and s["function"]["name"] == "dispatch_units"
    assert s["function"]["parameters"]["type"] == "object"
    assert s["function"]["parameters"]["required"] == ["incident_id", "unit_type", "count"]


def test_empty_bhl_api_falls_back_to_default(monkeypatch):
    import importlib
    monkeypatch.setenv("BHL_API", "")
    try:
        assert importlib.reload(api).API == "http://127.0.0.1:8000"
    finally:
        monkeypatch.delenv("BHL_API")
        importlib.reload(api)          # moduł jak przed testem (fixture backend i tak ustawia klienta od nowa)
