"""Przekazanie do basal-omni.

Klasyfikator jest w `basal/classify.py` (serwer basal-serve przez HTTP). Tu jest interfejs
`Classifier` i adapter `BasalOmni`, który:
- wysyła do basala oczyszczony tekst (`BasalInput.text`), nie surową transkrypcję,
- przekazuje osie i wartości basala bez zmian: to te same angielskie nazwy co w backendzie
  i regułach (`backend/config/labels.yaml`, `repo.py`: LABEL_AXES, KINDS). Backend odrzuca
  nieznane osie i wartości (422), więc niczego tu nie tłumaczymy.

Podłączenie: Pipeline(classifier=BasalOmni()).
"""
import logging
from typing import Callable, Optional, Protocol

from .schemas import BasalInput, Label

log = logging.getLogger(__name__)


class Classifier(Protocol):
    def classify(self, inp: BasalInput) -> dict[str, Label]: ...


class NullClassifier:
    """Bez klasyfikacji (testy, eval cleanera, brak serwera basal)."""

    def classify(self, inp: BasalInput) -> dict[str, Label]:
        return {}


def to_backend_labels(raw: dict) -> dict[str, Label]:
    """{"event_type": {value, confidence, probabilities}, ...} -> {"event_type": Label, ...}, nazwy bez zmian."""
    from basal.classify import QUESTIONS

    out: dict[str, Label] = {}
    for axis, lab in raw.items():
        if axis not in QUESTIONS:
            log.warning("basal: nieznana oś %s, pomijam", axis)
            continue
        probs = {str(k): float(p) for k, p in (lab.get("probabilities") or {}).items()}
        out[axis] = Label(value=lab["value"], confidence=lab["confidence"], probabilities=probs)
    return out


class BasalOmni:
    """Adapter do `basal.classify.classify`. Błąd serwera przechodzi wyżej:
    potok zapisuje wtedy flagę `basal_error` i `labels = {}`."""

    def __init__(self, classify_fn: Optional[Callable[[str], dict]] = None):
        if classify_fn is None:
            from basal.classify import classify as classify_fn
        self._classify = classify_fn

    def classify(self, inp: BasalInput) -> dict[str, Label]:
        if not inp.text.strip():
            return {}
        res = self._classify(inp.text)
        return to_backend_labels(res["labels"])


class OllamaLabels:
    """Etykiety z tego samego LLM co LLM czyszczący (wymuszony JSON), gdy basal-omni nie jest uruchomiony.
    Pewność 0.5 z założenia (basal/classify.py, FALLBACK_CONFIDENCE): silnik reguł traktuje je zachowawczo."""

    def __init__(self, model: Optional[str] = None, host: Optional[str] = None,
                 classify_fn: Optional[Callable[..., dict]] = None):
        from . import config
        self.model, self.host = model or config.CLEANER_MODEL, host or config.OLLAMA_HOST
        if classify_fn is None:
            from basal.classify import _ollama as classify_fn
        self._classify = classify_fn

    def classify(self, inp: BasalInput) -> dict[str, Label]:
        if not inp.text.strip():
            return {}
        res = self._classify(inp.text, model=self.model, url=self.host)
        return to_backend_labels(res["labels"])
