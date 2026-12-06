"""Label a 112 report with the basal-omni decision model (System One).

Interface: classify(text) -> {"labels": {...}, "model": ...}

Label axes and value keys follow the architecture doc (section "Etykiety i reguły")
and the rules YAML, so the rules engine can read them directly. Each label has
"value" and "confidence" (as in the "Wynik potoku AI" contract) plus "probabilities".
Thresholds (e.g. confidence < 0.6 -> "do sprawdzenia") and priority live in the
rules engine, not here.

basal-omni runs as a local server (basal-serve, see ai/README.md) called over HTTP.
If it is unreachable, classify() raises ValueError. The Ollama fallback (_ollama, forced
JSON, confidence 0.5) is kept in the file but currently not called.

Questions and option descriptions sent to the model are in English; reports are
usually Polish. Value keys stay Polish because the rules YAML uses them.
"""
import json
import os
import sys

import httpx

BASAL_URL = os.environ.get("BASAL_URL", "http://127.0.0.1:8000")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = ""#deprecated os.environ.get("OLLAMA_MODEL", "qwen3:8b")
TIMEOUT = float(os.environ.get("CLASSIFY_TIMEOUT", "30"))
FALLBACK_CONFIDENCE = 0.5  # below the 0.6 review threshold on purpose

# Option keys match the rules YAML (umiejetnosci_wg_rodzaju, poszkodowani_2_5, ...).
EVENT_TYPES = {
    "medical": "health problem: fainting, heart attack, loss of consciousness, illness, childbirth",
    "accident": "road accident, fall, work injury or another accident involving people",
    "fire": "fire, smoke, explosion",
    "missing_person": "missing person, search for a child or an elderly person",
    "aftermath_of_natural_disaster": "aftermath of a natural disaster: flood, flooded basement, storm, fallen trees, snow",
    "daily_help": "minor everyday help: shopping, transport, care, an animal in trouble",
    "other": "another report that fits none of the categories",
}

VICTIMS = {
    "0": "nobody is injured, or the report is not about injured people at all",
    "1": "one person injured or harmed",
    "2-5": "two to five people injured or harmed",
    "6+": "six or more people injured, also when the caller says many people are injured",
}

HANDS = {
    "low": "one or two people are enough",
    "high": "many people are needed, e.g. a search in the field or cleanup after a flood",
}

QUESTIONS = {
    "event_type": {
        "type": "choice",
        "instructions": "What type of incident does the report describe?",
        "criteria": EVENT_TYPES,
    },
    "life_danger": {
        "type": "noul",
        "instructions": "Is anyone's life in danger in the described situation?",
    },
    "critical_time": {
        "type": "noul",
        "instructions": (
            "Must help arrive within a few minutes because every minute of delay worsens the "
            "victim's condition (e.g. cardiac arrest, fainting, heavy bleeding)?"
        ),
    },
    "injured_people": {
        "type": "choice",
        "instructions": "How many people are injured or harmed according to the report?",
        "criteria": VICTIMS,
    },
    "safe_for_volunteers": {
        "type": "noul",
        "instructions": (
            "Can an ordinary volunteer without equipment safely help on site? "
            "Answer no if there is fire or smoke, violence, chemicals, crashed vehicles on the "
            "road or a risk of collapse. Giving first aid to someone who fainted or fell is safe."
        ),
    },
    "hands_demand": {
        "type": "choice",
        "instructions": "How many people are needed to help on site?",
        "criteria": HANDS,
    },
}

CHOICE_OPTIONS = {k: list(q["criteria"]) for k, q in QUESTIONS.items() if q["type"] == "choice"}


def _label(ans: dict) -> dict:
    """Normalize one basal answer (noul or choice) to {value, confidence, probabilities}."""
    probs = {k: round(float(v), 4) for k, v in ans.get("probabilities", {}).items()}
    if ans["type"] == "noul":
        p_true = float(ans.get("noul", probs.get("true", 0.0)))
        value = p_true >= 0.5
        conf = float(ans.get("confidence", max(p_true, 1 - p_true)))
    else:
        value = ans["choice"]
        conf = float(ans.get("confidence", probs.get(value, 0.0)))
    return {"value": value, "confidence": round(conf, 4), "probabilities": probs}


def _basal(text: str) -> dict:
    r = httpx.post(
        f"{BASAL_URL}/v1/systemone",
        # lang = language of the report, not of the questions. "en" with Polish reports
        # gave clearly worse answers (e.g. a cat on a tree marked time-critical).
        json={"state": text, "lang": "pl", "questions": QUESTIONS},
        timeout=TIMEOUT,
    )
    r.raise_for_status()
    answers = r.json()["answers"]
    return {"labels": {k: _label(answers[k]) for k in QUESTIONS}, "model": "basal-omni"}


FALLBACK_SCHEMA = {
    "type": "object",
    "properties": {
        k: ({"type": "string", "enum": CHOICE_OPTIONS[k]} if k in CHOICE_OPTIONS else {"type": "boolean"})
        for k in QUESTIONS
    },
    "required": list(QUESTIONS),
}


def _ollama(text: str, model: str = "", url: str = "") -> dict:
    """Plan z CLAUDE.md, gdy basal nie działa: ten sam LLM z wymuszonym JSON-em. Pewność FALLBACK_CONFIDENCE (0.5),
    bo model nie daje prawdopodobieństw: każda etykieta jest "do sprawdzenia". Wołane z ai.basal.OllamaLabels."""
    model, url = model or OLLAMA_MODEL, url or OLLAMA_URL
    if not model:
        raise ValueError("brak nazwy modelu Ollamy dla etykiet")
    lines = []
    for k, q in QUESTIONS.items():
        opts = q.get("criteria")
        hint = "; ".join(f"{o} = {d}" for o, d in opts.items()) if opts else "true or false"
        lines.append(f"- {k}: {q['instructions']} ({hint})")
    prompt = (
        "You assist a 112 emergency dispatcher. Assess the report and answer only with JSON with these fields:\n"
        + "\n".join(lines)
        + f"\n\nReport (may be in Polish):\n{text}"
    )
    r = httpx.post(
        f"{url.rstrip('/')}/api/generate",
        json={"model": model, "prompt": prompt, "format": FALLBACK_SCHEMA, "think": False,
              "stream": False, "options": {"temperature": 0}},
        timeout=TIMEOUT * 4,
    )
    r.raise_for_status()
    d = json.loads(r.json()["response"])
    labels = {k: {"value": d[k], "confidence": FALLBACK_CONFIDENCE, "probabilities": {}} for k in QUESTIONS}
    return {"labels": labels, "model": f"ollama:{model}"}


def classify(text: str) -> dict:
    try:
        return _basal(text)
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise ValueError(f"basal-omni unavailable: {e!r}") from e


if __name__ == "__main__":
    txt = " ".join(sys.argv[1:]) or sys.stdin.read()
    print(json.dumps(classify(txt), ensure_ascii=False, indent=2))
