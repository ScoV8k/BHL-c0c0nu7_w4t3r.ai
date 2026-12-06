"""LLM czyszczący: jedna funkcja, która z transkrypcji (lub SMS) robi CleanerOutput.
Model przez Ollamę, odpowiedź wymuszona schematem JSON, temperatura 0."""
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Protocol

from pydantic import ValidationError

from . import config
from .schemas import CleanerOutput, Source

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "cleaner_pl.md"
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_SOURCE_LABEL = {
    "call": "rozmowa telefoniczna 112 (automatyczna transkrypcja, bez podziału na rozmówców)",
    "sms": "SMS od obywatela na numer alarmowy",
}


class LlmClient(Protocol):
    """To, czego używamy z ollama.Client. W testach podmieniane atrapą."""

    def chat(self, **kwargs: Any) -> Any: ...


@dataclass
class CleanerRun:
    output: Optional[CleanerOutput]
    attempts: int
    flags: list[str] = field(default_factory=list)


def _content(resp: Any) -> str:
    # ollama.ChatResponse pozwala na resp["message"]["content"]; atrapa w testach to zwykły dict.
    return resp["message"]["content"] or ""


# Słowa, które model wpisuje zamiast null.
_NULLISH = {"", "unknown", "null", "none", "brak", "nieznany", "nieznane", "nie podano", "nie wiadomo", "n/a", "-"}


def _tidy(out: CleanerOutput) -> CleanerOutput:
    """Puste napisy i ich zamienniki -> None, spójność kind/value, przycięcie streszczenia."""
    a, v = out.address, out.victims
    for obj, names in ((a, ("value", "detail", "quote")), (v, ("quote",))):
        for n in names:
            val = getattr(obj, n)
            if isinstance(val, str):
                val = val.strip()
                setattr(obj, n, None if val.lower().strip(" .") in _NULLISH else val)
    if a.value is not None and len(a.value.split()) > config.ADDRESS_MAX_WORDS:
        # model przepisał całe zdanie zamiast adresu („nie wiem gdzie jestem jakieś bloki…”)
        a.detail, a.value = a.detail or a.value, None
    if a.value is None:
        a.kind, a.quote = "brak", None
    elif a.kind == "brak":
        a.kind = "miejsce"
    if v.value is None:
        v.quote = None
    out.clean_text = out.clean_text.strip()
    out.summary = out.summary.strip()
    if len(out.summary) > config.SUMMARY_MAX_CHARS:
        out.summary = out.summary[: config.SUMMARY_MAX_CHARS - 1].rstrip() + "…"
    out.missing = [m.strip() for m in out.missing if m and m.strip()][:3]
    return out


class Cleaner:
    def __init__(self, client: Optional[LlmClient] = None, model: str = config.CLEANER_MODEL):
        if client is None:
            import ollama  # import tutaj, żeby testy z atrapą nie wymagały pakietu

            client = ollama.Client(host=config.OLLAMA_HOST)
        self.client = client
        self.model = model
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
        self.schema = CleanerOutput.model_json_schema()

    def _messages(self, transcript: str, previous: Optional[CleanerOutput], source: Source) -> list[dict]:
        prev = previous.model_dump_json() if previous else "brak"
        user = (
            f"ŹRÓDŁO: {_SOURCE_LABEL[source]}\n"
            f"POPRZEDNI WYNIK: {prev}\n"
            f"TRANSKRYPCJA:\n<<<\n{transcript}\n>>>"
        )
        return [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": user}]

    def run(self, transcript: str, previous: Optional[CleanerOutput] = None, source: Source = "call") -> CleanerRun:
        messages = self._messages(transcript, previous, source)
        flags: list[str] = []
        for attempt in range(1, config.MAX_ATTEMPTS + 1):
            try:
                resp = self.client.chat(
                    model=self.model,
                    messages=messages,
                    format=self.schema,
                    think=False,  # qwen3 domyślnie „myśli”; bez tego aktualizacja trwa kilka razy dłużej
                    keep_alive=config.KEEP_ALIVE,
                    options={
                        "temperature": config.TEMPERATURE,
                        "seed": config.SEED,
                        "num_ctx": config.NUM_CTX,
                        "num_predict": config.NUM_PREDICT,
                    },
                )
            except Exception as e:  # brak Ollamy, brak modelu, timeout
                log.error("LLM niedostępny: %s", e)
                return CleanerRun(None, attempt, flags + ["llm_unavailable"])
            raw = _THINK.sub("", _content(resp)).strip()
            try:
                out = CleanerOutput.model_validate_json(raw)
                return CleanerRun(_tidy(out), attempt, flags)
            except (ValidationError, json.JSONDecodeError, ValueError) as e:
                log.warning("Niepoprawny JSON (próba %d): %s", attempt, e)
                if "llm_retry" not in flags:
                    flags.append("llm_retry")
                messages = messages + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": "Odpowiedź nie pasuje do schematu. Zwróć tylko poprawny JSON z wymaganymi polami."},
                ]
        return CleanerRun(None, config.MAX_ATTEMPTS, flags + ["llm_invalid_json"])
