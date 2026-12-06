"""Plan B potoku AI: streszczenie, adres i etykiety ze słów kluczowych, gdy LLM (Ollama) albo basal-omni nie działa.

Ten sam pomysł co dashboard/src/sim/keyword-labels.ts, ale po stronie backendu, żeby demo „Nowe zgłoszenie”
przeszło cały workflow (ingest -> ocena -> reguły -> wolontariusze) także na laptopie bez modeli.
Włączany tylko jawnie (BHL_SIM_AI=fallback). Zapis z aktorem "keywords", żeby audyt i panel nie udawały modelu.
Pewność etykiet zawsze < 0.6 (0.55 przy trafieniu, 0.3 bez): reguły liczą zachowawczo, operator widzi „do sprawdzenia”.
Wynik ma ten sam kształt co ai.backend_io.evaluate_payload: {summary, fields, labels}.
"""
import re
import unicodedata
from typing import Optional


def norm(s: str) -> str:
    s = s.lower().replace("ł", "l")
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")


KINDS = [
    ("fire", r"pali sie|pozar|dym|ogien|plomien|wybuch"),
    ("accident", r"wypadek|zderz|potracil|potracon|kolizj|dachowal"),
    ("medical", r"zaslab|nieprzytom|nie oddycha|oddech|serc|zawal|udar|krwaw|krwotok|upadl|bol w klatce|cukrzy|drgawk|nie reaguje"),
    ("missing_person", r"zagin|nie wrocil|zgubil"),
    ("aftermath_of_natural_disaster", r"zalal|zalan|zalewa|wlewa|wylal|w wodzie|powodz|woda (w|wchodzi|rosnie|przybywa|dojdzie)|drzewo|wichur|burz|worki z piaskiem|wal "),
    ("daily_help", r"zakupy|leki|samotn|dostarcz|nie ma kto|opiek|ewakuac|pytam|informacj"),
]
LIFE = r"nie oddycha|nieprzytom|nie reaguje|zawal|krwotok|reanim|topi|uwiezion|nie mozemy wyjsc|pali sie w mieszkaniu"
URGENT = r"szybko|natychmiast|pilne|blagam|nie oddycha|nie reaguje|nieprzytom|zawal|krwotok|udar|przybywa"
UNSAFE = r"pali sie|pozar|gaz|prad|iskrz|agresyw|bron|noz|bije|topi|na jezdni"
MANY_HANDS = r"wielu ludzi|duzo rak|kilku osob|kilka osob do|cale osiedle|cala ulica|poszukiwan|przeszukac|worki z piaskiem"
VICTIMS_6 = r"wielu rannych|kilkanascie|autobus|duzo osob"
VICTIMS_0 = r"nikomu nic|nikt nie ucierpial|nikt nie jest ranny|bez rannych|nikt nie jest w niebezpieczenstwie"
VICTIMS_2 = r"z synem|z corka|z dzieckiem|z mezem|z zona|dwie osoby|dwoje|troje|dwoch|trzech|kilka osob|niemowle"
TRAPPED = r"nie mozemy wyjsc|nie moge wyjsc|odcie|uwiezion|zablokowan|zamkniete"
ESCALATING = r"przybywa|rosnie|coraz wiecej|podnosi sie|rozprzestrzenia"
CHILD = r"dzieck|syn|corka|niemowl|lat\b.*\b(osiem|dziesiec|piec)"
SENIOR = r"senior|starsz|emeryt|siedemdziesiat|osiemdziesiat|72 lata|lat 7|lat 8"
ILLNESS = r"choroba serca|chory|chora|niepelnospraw|wozek|kule"
ELECTRICITY = r"prad|iskrz|bezpiecznik|licznik"
GAS = r"\bgaz"

NUM_WORDS = {
    "jeden": 1, "dwa": 2, "trzy": 3, "cztery": 4, "piec": 5, "szesc": 6, "siedem": 7, "osiem": 8, "dziewiec": 9,
    "dziesiec": 10, "jedenascie": 11, "dwanascie": 12, "trzynascie": 13, "czternascie": 14, "pietnascie": 15,
    "szesnascie": 16, "siedemnascie": 17, "osiemnascie": 18, "dziewietnascie": 19, "dwadziescia": 20,
    "trzydziesci": 30, "czterdziesci": 40, "piecdziesiat": 50, "szescdziesiat": 60, "siedemdziesiat": 70,
    "osiemdziesiat": 80, "dziewiecdziesiat": 90, "sto": 100, "dwiescie": 200, "trzysta": 300, "czterysta": 400,
}


def _hits(pattern: str, t: str) -> int:
    """Liczba trafień; każdy wzorzec od początku słowa („dym” nie trafia w „twardym”)."""
    return len(re.findall(rf"\b(?:{pattern})", t))


def _has(pattern: str, t: str) -> bool:
    return _hits(pattern, t) > 0


# „gazu nie czuję”, „nie ma dymu”: zaprzeczone zagrożenie nie może blokować wolontariuszy
_NEGATED = re.compile(r"\b(gazu|dymu|ognia|pradu)\s+nie\s+(czuj|widz|ma)\w*|\bnie\s+(czuj|widz|ma)\w*\s+(gazu|dymu|ognia)")


HIT, MISS = 0.55, 0.3      # zawsze poniżej progu 0.6: to nie model, każda etykieta jest "do sprawdzenia"


def _label(value, hit: bool, low: float = MISS) -> dict:
    return {"value": value, "confidence": HIT if hit else MISS}


def _number_after(t: str, pos: int) -> Optional[int]:
    """Numer domu tuż po nazwie ulicy: cyfry („18”) albo słownie („czterdziesci piec”)."""
    rest = t[pos:pos + 60]
    m = re.match(r"\w*[\s,]+(?:nr\.?\s*)?(\d+)", rest)
    if m:
        return int(m.group(1))
    words = re.findall(r"[a-z]+", rest)[1:5]        # pierwsze słowo to końcówka nazwy ulicy
    total, used = 0, False
    for w in words:
        if w in NUM_WORDS:
            total += NUM_WORDS[w]
            used = True
        elif used:
            break
    return total if used else None


def find_address(text: str, streets: list[str]) -> Optional[str]:
    """Ulica ze słownika geokodera + numer z transkrypcji. Odmiana: dopasowanie po rdzeniu nazwy."""
    t = norm(text)
    for street in sorted(streets, key=len, reverse=True):       # „wal miedzeszynski” przed „wal”
        stem = " ".join(w[:max(4, len(w) - 3)] for w in street.split())
        m = re.search(re.escape(stem), t)
        if not m:
            continue
        num = _number_after(t, m.end())
        if num is None and len(stem) < 6:                       # „dlug” bez numeru to raczej „długo” niż ulica Długa
            continue
        name = _display_name(text, t, m.start(), street)
        return f"{name} {num}" if num else name
    return None


def _display_name(text: str, t: str, start: int, street: str) -> str:
    """Nazwa z polskimi znakami z transkrypcji, gdy padła w mianowniku („Wał Miedzeszyński”); inaczej klucz geokodera.
    norm() nie zmienia długości tekstu w NFC, więc pozycje w `t` i `text` się pokrywają."""
    if len(t) == len(text):
        words = text[start:].split()[:len(street.split())]
        cand = " ".join(re.sub(r"\W+$", "", w) for w in words)
        if norm(cand) == street:
            return " ".join(w[:1].upper() + w[1:] for w in cand.split())
    return street.title()


def caller_sentences(transcript: str) -> list[str]:
    """Zdania bez formułek i pytań dyspozytora. Transkrypcja nie rozróżnia rozmówców, więc to tylko przybliżenie,
    ale wystarcza, żeby „czy czuje pan gaz?” nie zrobiło z zalanej piwnicy wycieku gazu."""
    sentences = re.split(r"(?<=[.!?])\s+", transcript.strip())
    return [s for s in sentences if s and not s.endswith("?")
            and not re.search(r"112|^proszę|^halo|słucham|rozumiem|wysyłam|wyślemy|dziękuję", s, re.I)]


def short_title(transcript: str) -> str:
    """Pierwsze treściwe zdanie zgłaszającego, bez powitania, przeprosin i kropki na końcu (trafia też do SMS-a)."""
    greeting = r"^(dzień dobry|dobry wieczór|halo|proszę pani|proszę pana|bardzo przepraszam|przepraszam)[,!.\s]*"
    cands = [re.sub(greeting, "", s, flags=re.I).strip() for s in caller_sentences(transcript)]
    cands = [s for s in cands if len(s.split()) >= 4 and not re.match(r"(że|ze) ", s, re.I)]
    s = (cands[0] if cands else transcript.strip()).rstrip(".!")
    s = s[:1].upper() + s[1:]
    return s if len(s) <= 48 else s[:46].rstrip() + "…"


def evaluate(transcript: str, streets: list[str]) -> dict:
    """{summary, fields:{address, victims}, labels, short} z samego tekstu rozmowy."""
    caller = caller_sentences(transcript)
    t = _NEGATED.sub(" ", norm(" ".join(caller) or transcript))
    score = {k: _hits(p, t) for k, p in KINDS}
    kind = max(score, key=score.get) if max(score.values()) else None      # remis: kolejność w KINDS
    life = _has(LIFE, t)
    urgent = _has(URGENT, t) or life
    victims = "6+" if _has(VICTIMS_6, t) else "2-5" if _has(VICTIMS_2, t) else "0" if _has(VICTIMS_0, t) else "1"
    unsafe = _has(UNSAFE, t)
    many = _has(MANY_HANDS, t) or kind == "missing_person"
    vulnerable = "child" if _has(CHILD, t) else "senior" if _has(SENIOR, t) else \
        "disability_or_illness" if _has(ILLNESS, t) else "none"
    hazard = "gas" if _has(GAS, t) else "electricity" if _has(ELECTRICITY, t) else "none"
    if not urgent:
        cond = "none"
    elif _has(r"nie oddycha|zatrzyman|reanim", t):
        cond = "cardiac_arrest"
    elif _has(r"topi|tonie", t):
        cond = "drowning"
    elif kind == "medical":
        cond = "heart_attack_or_collapse"
    else:
        cond = "none"
    labels = {
        "event_type": _label(kind or "other", kind is not None, 0.4),
        "life_danger": _label(life, life, 0.8),
        "critical_time": _label(urgent, urgent, 0.75),
        "injured_people": _label(victims, victims != "1", 0.7),
        "safe_for_volunteers": _label(not unsafe and not life, unsafe, 0.75),
        "hands_demand": _label("high" if many else "low", many, 0.7),
        "critical_condition": _label(cond, cond != "none", 0.7),
        "trapped": _label(_has(TRAPPED, t), _has(TRAPPED, t), 0.75),
        "escalating": _label(_has(ESCALATING, t), _has(ESCALATING, t), 0.75),
        "vulnerable_people": _label(vulnerable, vulnerable != "none", 0.7),
        "extra_hazard": _label(hazard, hazard != "none", 0.7),
    }
    summary = " ".join(caller[:3])
    summary = summary if len(summary) <= 240 else summary[:239].rstrip() + "…"
    return {
        "summary": summary or None,
        "short": short_title(transcript),
        "fields": {"address": find_address(transcript, streets), "victims": victims},
        "labels": labels,
    }
