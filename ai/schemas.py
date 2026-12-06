"""Kontrakty potoku AI. CleanerOutput to schemat wymuszany na LLM (format=JSON schema),
PipelineResult to wynik po każdym fragmencie, BasalInput to wejście dla basal-omni."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

# Wartości jak w backend/schema.sql (incidents.victims, schemat v3) i w PDF; null = nie wiadomo.
Victims = Literal["0", "1", "2-5", "6+"]
AddressKind = Literal["adres", "miejsce", "brak"]
FieldStatus = Literal["ok", "do_sprawdzenia", "brak"]
Source = Literal["call", "sms"]


# ---- odpowiedź LLM
class LlmAddress(BaseModel):
    value: Optional[str] = Field(description="Ulica z numerem (np. 'Długa 12') albo nazwa miejsca; null gdy nie padł")
    kind: AddressKind
    detail: Optional[str] = Field(description="Piętro, mieszkanie, klatka, punkt orientacyjny; null gdy brak")
    quote: Optional[str] = Field(description="Dosłowny fragment transkrypcji, z którego wynika adres")


class LlmVictims(BaseModel):
    value: Optional[Victims] = Field(description="Liczba poszkodowanych; null gdy nie wiadomo")
    quote: Optional[str] = Field(description="Dosłowny fragment transkrypcji, z którego wynika liczba osób")


class CleanerOutput(BaseModel):
    clean_text: str
    summary: str
    address: LlmAddress
    victims: LlmVictims
    missing: list[str] = Field(default_factory=list)


# ---- wynik potoku
class AddressField(LlmAddress):
    status: FieldStatus
    since_seq: Optional[int] = None


class VictimsField(LlmVictims):
    status: FieldStatus
    since_seq: Optional[int] = None


class Fields(BaseModel):
    address: AddressField
    victims: VictimsField


class Transcript(BaseModel):
    raw: str
    clean_text: str
    dropped: list[str] = Field(default_factory=list)


class BasalInput(BaseModel):
    incident_id: Optional[int]      # None, gdy zgłoszenia jeszcze nie ma w bazie
    seq: int
    source: Source
    text: str                       # clean_text
    summary: str
    fields: dict[str, Optional[str]]  # {"address": ..., "victims": ...}


class Label(BaseModel):
    value: str | bool
    confidence: float = Field(ge=0, le=1)
    probabilities: dict[str, float] = Field(default_factory=dict)  # pełny rozkład z basala, np. na dashboard


class Meta(BaseModel):
    model: str
    latency_ms: int
    attempts: int
    skipped_seqs: list[int] = Field(default_factory=list)


class PipelineResult(BaseModel):
    incident_id: Optional[int]
    seq: int
    source: Source
    revision: int
    created_at: str
    transcript: Transcript
    summary: str
    fields: Fields
    missing: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    basal_input: Optional[BasalInput] = None   # None, gdy LLM jeszcze nic nie dał
    labels: dict[str, Label] = Field(default_factory=dict)
    meta: Meta


def empty_fields() -> Fields:
    return Fields(
        address=AddressField(value=None, kind="brak", detail=None, quote=None, status="brak"),
        victims=VictimsField(value=None, quote=None, status="brak"),
    )
