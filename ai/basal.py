"""Przekazanie do basal-omni.

Klasyfikator jest w `basal/classify.py` (serwer basal-serve przez HTTP). Tu jest interfejs
`Classifier` i adapter `BasalOmni`, który:
- wysyła do basala oczyszczony tekst (`BasalInput.text`), nie surową transkrypcję,
- tłumaczy angielskie osie i wartości basala na nazwy z backendu i reguł
  (`backend/app/repo.py`: LABEL_AXES, KINDS), bo backend odrzuca nieznane osie.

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


# oś basala -> (oś backendu, mapa wartości; None = wartość bez zmian)
AXES: dict[str, tuple[str, Optional[dict]]] = {
    "event_type": ("rodzaj_zdarzenia", {
        "medical": "medyczne", "accident": "wypadek", "fire": "pozar", "missing_person": "zaginiecie",
        "aftermath_of_natural_disaster": "skutki_zywiolu", "daily_help": "pomoc_codzienna", "other": "inne",
    }),
    "life_danger": ("zagrozenie_zycia", None),
    "critical_time": ("czas_krytyczny", None),
    "injured_people": ("poszkodowani", None),  # już "0" | "1" | "2-5" | "6+"
    "safe_for_volunteers": ("bezpieczne_dla_wolontariusza", None),
    "hands_demand": ("potrzebne_rece", {"low": "mało", "high": "dużo"}),  # wartości jak w backend/seed.py
}


def to_backend_labels(raw: dict) -> dict[str, Label]:
    """{"event_type": {value, confidence, probabilities}, ...} -> {"rodzaj_zdarzenia": Label, ...}."""
    out: dict[str, Label] = {}
    for axis, lab in raw.items():
        if axis not in AXES:
            log.warning("basal: nieznana oś %s, pomijam", axis)
            continue
        name, values = AXES[axis]
        tr = (lambda v: values.get(v, v)) if values else (lambda v: v)
        probs = {str(tr(k)): float(p) for k, p in (lab.get("probabilities") or {}).items()}
        out[name] = Label(value=tr(lab["value"]), confidence=lab["confidence"], probabilities=probs)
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
