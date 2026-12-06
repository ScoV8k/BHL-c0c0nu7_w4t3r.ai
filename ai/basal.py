"""Przekazanie do basal-omni.

Klasyfikator jest w `basal/classify.py` (serwer basal-serve przez HTTP). Tu jest interfejs
`Classifier` i adapter `BasalOmni`, który:
- wysyła do basala oczyszczony tekst (`BasalInput.text`), nie surową transkrypcję,
- przekazuje osie i wartości bez zmian: backend używa tych samych angielskich nazw (`backend/config/labels.yaml`),
  nieznane osie są pomijane, bo backend je odrzuca.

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


# Osie backendu mają te same nazwy i wartości co basal (backend/config/labels.yaml = basal/classify.py), więc bez tłumaczenia.
# Poza tą listą osie są pomijane z ostrzeżeniem; osie dodatkowe (critical_condition, trapped...) ustawia operator lub reguły.
AXES = ("event_type", "life_danger", "critical_time", "injured_people", "safe_for_volunteers", "hands_demand")


def to_backend_labels(raw: dict) -> dict[str, Label]:
    """{"event_type": {value, confidence, probabilities}, ...} -> {"event_type": Label, ...} (te same nazwy)."""
    out: dict[str, Label] = {}
    for axis, lab in raw.items():
        if axis not in AXES:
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
