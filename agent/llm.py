"""Thin Ollama chat client with tool calling (POST /api/chat, no streaming).

chat(messages, tools) -> {"content": str, "tool_calls": [{"name": str, "arguments": dict}]}
"""
import json
import os

import httpx

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
AGENT_MODEL = os.environ.get("AGENT_MODEL", "Qwen-9B-uncensored:latest")


class OllamaChat:
    def __init__(self, model: str = AGENT_MODEL, url: str = OLLAMA_URL, think: bool = False,
                 temperature: float = 0.0, timeout: float = 120.0, transport=None):
        self.model = model
        self.think = think  # off by default: much faster, tool choice is good enough without it
        self.temperature = temperature
        self.client = httpx.Client(base_url=url, timeout=timeout, transport=transport)

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "think": self.think,
            "keep_alive": "30m",  # keep the model loaded during the demo
            "options": {"temperature": self.temperature},
        }
        r = self.client.post("/api/chat", json=payload)
        r.raise_for_status()
        return parse_message(r.json().get("message", {}))


def parse_message(msg: dict) -> dict:
    """Normalize an Ollama assistant message. Arguments may arrive as a dict or a JSON string."""
    calls = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function", {})
        args = fn.get("arguments") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                args = {"_raw": args}  # validation will reject it and tell the model
        calls.append({"name": fn.get("name", ""), "arguments": args})
    return {"content": msg.get("content") or "", "tool_calls": calls}
