"""Przekazanie do basal-omni. Sam klasyfikator powstaje osobno; tu jest tylko interfejs.

Podłączenie: Pipeline(classifier=TwojBasal()), gdzie TwojBasal ma metodę classify.
Zwracane etykiety mają kształt z PDF: {"rodzaj_zdarzenia": Label(value="medyczne", confidence=0.91), ...}.
"""
from typing import Protocol

from .schemas import BasalInput, Label


class Classifier(Protocol):
    def classify(self, inp: BasalInput) -> dict[str, Label]: ...


class NullClassifier:
    """Zaślepka do czasu, aż basal-omni będzie gotowy."""

    def classify(self, inp: BasalInput) -> dict[str, Label]:
        return {}
