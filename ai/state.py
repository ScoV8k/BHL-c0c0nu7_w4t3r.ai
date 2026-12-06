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


# ---- poprawki numeru w trakcie rozmowy („grochowska 240 nie przepraszam 214”)
# Kontrola cytatu tego nie łapie: stary numer też pada w rozmowie, więc model może wziąć zły.
# Liczebniki są już cyframi (precleaner), więc wystarczy szukać par numerów wokół znacznika poprawki.
_NUM = r"(\d+[a-z]?)\b"
_MARK = r"(?:nie\s*,?\s*)?(?:przepraszam|pomyliłe[mś](?:\s+się)?|poprawiam|to\s+znaczy|znaczy\s+się)\s*,?\s*(?:nie\s*,?\s*)?"
_CORRECTIONS = (
    re.compile(_NUM + r"\s*,?\s*" + _MARK + r"(?:[^\W\d]+\s+){0,2}?" + _NUM, re.IGNORECASE),  # 240 nie przepraszam 214
    re.compile(r"\bnie\s+" + _NUM + r"\s*,?\s+(?:tylko|a|ale)\s+" + _NUM, re.IGNORECASE),     # nie 10 tylko 14
)


def number_corrections(transcript: str) -> tuple[dict[str, str], Optional[str]]:
    """Zwraca ({stary numer: ostatecznie poprawiony}, cytat ostatniej poprawki)."""
    found = []
    for pat in _CORRECTIONS:
        for m in pat.finditer(transcript):
            old, new = m.group(1).lower(), m.group(2).lower()
            if old != new:
                found.append((m.start(), old, new, m.group(0)))
    found.sort()
    fixes: dict[str, str] = {}
    for _, old, new, _ in found:
        fixes[old] = new
    for old in fixes:  # łańcuch poprawek: 240 -> 214 -> 241
        seen = {old}
        while fixes[old] in fixes and fixes[old] not in seen:
            seen.add(fixes[old])
            fixes[old] = fixes[fixes[old]]
    return fixes, (found[-1][3] if found else None)


def correct_address(value: Optional[str], transcript: str) -> tuple[Optional[str], Optional[str]]:
    """Podmienia w adresie numer, który zgłaszający potem poprawił. Zwraca (adres, cytat poprawki)
    albo (adres bez zmian, None)."""
    if not value:
        return value, None
    fixes, quote = number_corrections(transcript)
    if not fixes:
        return value, None
    out = re.sub(r"\b\d+[a-zA-Z]?\b", lambda m: fixes.get(m.group(0).lower(), m.group(0)), value)
    return (out, quote) if out != value else (value, None)


# ---- wahanie przy adresie („na grochowskiej, to znaczy na puławskiej, nie, na grochowskiej 114”)
# Adres może wyjść dobrze, ale gdy zgłaszający sam się poprawiał, operator musi go potwierdzić.
# Szukamy znacznika poprawki w pobliżu słów adresu (nazwa ulicy w dowolnym przypadku albo numer).
_HESITATION = re.compile(r"\b(?:to znaczy|znaczy się|przepraszam|pomyliłe[mś]|pomyliłam|poprawiam|nie tylko)\b")
_HESITATION_WINDOW = 6  # słów przed i po znaczniku


def _address_stems(value: str) -> list[str]:
    stems = []
    for tok in normalize(value).split():
        if tok.isdigit() or re.fullmatch(r"\d+[a-z]", tok):
            stems.append(tok)
        elif len(tok) >= 4:
            stems.append(tok[:5])  # „grochowska” i „grochowskiej” mają wspólny początek
    return stems


def address_hesitation(value: Optional[str], transcript: str) -> Optional[str]:
    """Zwraca fragment transkrypcji, w którym zgłaszający poprawia się przy adresie, albo None."""
    if not value:
        return None
    stems = _address_stems(value)
    if not stems:
        return None
    text = normalize(transcript)
    words = text.split()
    for m in _HESITATION.finditer(text):
        i = len(text[: m.start()].split())  # indeks pierwszego słowa znacznika
        lo, hi = max(0, i - _HESITATION_WINDOW), i + len(m.group(0).split()) + _HESITATION_WINDOW
        near = words[lo:hi]
        if any(w == s or (not s.isdigit() and w.startswith(s)) for w in near for s in stems):
            return " ".join(near)
    return None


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

    # Model wziął numer sprzed poprawki: bierzemy numer po poprawce, ale to wymaga potwierdzenia operatora.
    fixed, fix_quote = correct_address(address.value, transcript)
    if fix_quote:
        since = pa.since_seq if _same_address(pa.value, fixed) else seq
        address = address.model_copy(update={"value": fixed, "quote": fix_quote, "status": "do_sprawdzenia", "since_seq": since})
        flags += [f for f in ("address_corrected", "address_conflict") if f not in flags]

    # Zgłaszający wahał się przy adresie: wartość zostaje, ale wymaga potwierdzenia.
    if address.value and address_hesitation(address.value, transcript):
        address = address.model_copy(update={"status": "do_sprawdzenia"})
        flags.append("address_uncertain")

    # ---- poszkodowani
    pv, nv = prev.victims, new.victims
    if nv.value is None:
        victims = pv  # „nie wiadomo” nie kasuje znanej liczby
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

    incident_id: Optional[int]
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
