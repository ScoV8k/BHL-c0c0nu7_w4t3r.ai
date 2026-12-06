"""Stan rozmowy i scalanie pól między kolejnymi przebiegami LLM.

Zasady (PDF, „Etykiety i reguły”, „Człowiek w pętli”):
- znane pole nie wraca do null, gdy nowy fragment o nim milczy,
- wartość bez dosłownego cytatu z transkrypcji dostaje status „do_sprawdzenia”,
- zmiana adresu w trakcie rozmowy jest przyjmowana, ale oznaczana do sprawdzenia.
"""
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from . import config
from .schemas import AddressField, CleanerOutput, Fields, PipelineResult, Source, VictimsField, empty_fields

_NON_WORD = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    return " ".join(_NON_WORD.sub(" ", text).split())


def quote_found(quote: Optional[str], transcript: str) -> bool:
    """Cytat jest w transkrypcji dosłownie albo zgadza się co najmniej 75% jego słów."""
    if not quote:
        return False
    q, t = normalize(quote), normalize(transcript)
    if not q:
        return False
    if q in t:
        return True
    words = q.split()
    t_words = set(t.split())
    return sum(w in t_words for w in words) / len(words) >= config.QUOTE_MIN_COVERAGE


def _same_address(a: Optional[str], b: Optional[str]) -> bool:
    return normalize(a or "") == normalize(b or "")


def merge_fields(prev: Optional[Fields], new: CleanerOutput, transcript: str, seq: int) -> tuple[Fields, list[str]]:
    prev = prev or empty_fields()
    flags: list[str] = []

    # ---- adres
    pa, na = prev.address, new.address
    if na.value is None:
        address = pa  # nowy przebieg milczy: zostaje to, co było (albo „brak”)
    else:
        verified = quote_found(na.quote, transcript)
        if not verified:
            flags.append("address_quote_not_found")
        if pa.value is not None and _same_address(pa.value, na.value):
            address = AddressField(
                value=pa.value, kind=na.kind, detail=na.detail or pa.detail, quote=na.quote or pa.quote,
                status="ok" if (verified or pa.status == "ok") else "do_sprawdzenia", since_seq=pa.since_seq,
            )
        elif pa.value is not None and pa.status == "ok" and not verified:
            address = pa  # niepotwierdzona zmiana nie wypiera potwierdzonego adresu
        else:
            changed = pa.value is not None
            if changed:
                flags.append("address_conflict")
            address = AddressField(
                **na.model_dump(), status="ok" if verified and not changed else "do_sprawdzenia", since_seq=seq,
            )

    # ---- poszkodowani
    pv, nv = prev.victims, new.victims
    if nv.value == "unknown":
        victims = pv
    else:
        verified = quote_found(nv.quote, transcript)
        if not verified:
            flags.append("victims_quote_not_found")
        if nv.value == pv.value:
            victims = VictimsField(
                value=pv.value, quote=nv.quote or pv.quote,
                status="ok" if (verified or pv.status == "ok") else "do_sprawdzenia", since_seq=pv.since_seq,
            )
        else:
            victims = VictimsField(**nv.model_dump(), status="ok" if verified else "do_sprawdzenia", since_seq=seq)

    return Fields(address=address, victims=victims), flags


@dataclass
class CallState:
    """Wszystko, co potok pamięta o jednej rozmowie."""

    call_id: Optional[int]
    source: Source = "call"
    chunks: dict[int, str] = field(default_factory=dict)  # seq -> tekst po wstępnym czyszczeniu
    dropped: list[str] = field(default_factory=list)
    revision: int = 0
    processed_seq: int = 0
    last: Optional[PipelineResult] = None
    last_output: Optional[CleanerOutput] = None
    data_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    run_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def max_seq(self) -> int:
        return max(self.chunks, default=0)

    def raw_text(self) -> str:
        return " ".join(self.chunks[s] for s in sorted(self.chunks) if self.chunks[s])
