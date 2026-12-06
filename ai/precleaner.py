"""Wstępne czyszczenie fragmentu w kodzie, bez LLM: halucynacje Whispera na ciszy,
pętle powtórzeń, białe znaki. Czyste funkcje, łatwe do testów."""
import re
from dataclasses import dataclass, field

# Frazy, które Whisper wstawia na ciszy lub szumie (napisy z YouTube w danych treningowych).
# Wycinana jest tylko sama fraza: w sklejonej rozmowie (get_llm_input) nie ma kropek między
# fragmentami, więc wycinanie „do końca zdania” kasowałoby prawdziwe zgłoszenie.
HALLUCINATIONS = [re.compile(p, re.IGNORECASE) for p in (
    r"dzięk\w* (?:bardzo )?za (?:obejrzenie|oglądanie|uwagę)[.!]?",
    r"napisy (?:stworzone|wykonane|przygotowane) przez(?: społeczność)?(?: amara\.org)?[.!]?",
    r"(?:społeczność )?amara\.org[.!]?",
    r"(?:za)?subskrybuj(?: (?:kanał|nas))?[.!]?",
    r"do zobaczenia w (?:następnym|kolejnym) (?:odcinku|filmie)[.!]?",
    r"zapraszam na (?:kolejny|następny) (?:odcinek|film)[.!]?",
    r"zostaw(?:cie)? łapkę(?: w górę)?[.!]?",
    r"\bwww\.\S+",
)]

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")
_REPEAT_WORD = re.compile(r"\b(\w+)(?:[\s,]+\1\b)+", re.IGNORECASE)
_REPEAT_BIGRAM = re.compile(r"\b(\w+\s+\w+)(?:[\s,]+\1\b)+", re.IGNORECASE)
_SPACES = re.compile(r"\s+")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


# ---- liczebniki słownie -> cyfry
# Model 4B myli się przy zamianie („czterysta jeden” -> 41), więc robi to kod.
# Rodzaje: H setki, T dziesiątki, N 10-19, U jedności. Liczebniki porządkowe („drugie piętro”) zostają.
_NUM_WORDS: dict[str, tuple[str, int]] = {}
for _kind, _words in (
    ("U", {"zero": 0, "jeden": 1, "jedna": 1, "jedno": 1, "dwa": 2, "dwie": 2, "dwóch": 2, "dwu": 2,
           "trzy": 3, "trzech": 3, "cztery": 4, "czterech": 4, "pięć": 5, "pięciu": 5, "sześć": 6, "sześciu": 6,
           "siedem": 7, "siedmiu": 7, "osiem": 8, "ośmiu": 8, "dziewięć": 9, "dziewięciu": 9}),
    ("N", {"dziesięć": 10, "dziesięciu": 10, "jedenaście": 11, "dwanaście": 12, "trzynaście": 13,
           "czternaście": 14, "piętnaście": 15, "szesnaście": 16, "siedemnaście": 17, "osiemnaście": 18,
           "dziewiętnaście": 19, "jedenastu": 11, "dwunastu": 12, "piętnastu": 15}),
    ("T", {"dwadzieścia": 20, "trzydzieści": 30, "czterdzieści": 40, "pięćdziesiąt": 50, "sześćdziesiąt": 60,
           "siedemdziesiąt": 70, "osiemdziesiąt": 80, "dziewięćdziesiąt": 90, "dwudziestu": 20, "trzydziestu": 30}),
    ("H", {"sto": 100, "dwieście": 200, "trzysta": 300, "czterysta": 400, "pięćset": 500, "sześćset": 600,
           "siedemset": 700, "osiemset": 800, "dziewięćset": 900}),
):
    for _w, _v in _words.items():
        _NUM_WORDS[_w] = (_kind, _v)
# Po czym może wystąpić dany rodzaj w jednej liczbie: „sto dwadzieścia trzy”, „czterysta jeden”, „pięćdziesiąt cztery”.
_NEXT = {"H": {"T", "N", "U"}, "T": {"U"}, "N": set(), "U": set()}
_NUM_ALT = "|".join(sorted(map(re.escape, _NUM_WORDS), key=len, reverse=True))
_NUM_RUN = re.compile(rf"(?<!\w)(?:{_NUM_ALT})(?:\s+(?:{_NUM_ALT}))*(?!\w)", re.IGNORECASE)


def _numbers_in_run(run: str) -> str:
    groups: list[list[tuple[str, int]]] = []
    for word in run.split():
        kind, val = _NUM_WORDS[word.lower()]
        if groups and kind in _NEXT[groups[-1][-1][0]]:
            groups[-1].append((kind, val))
        else:
            groups.append([(kind, val)])
    return " ".join(str(sum(v for _, v in g)) for g in groups)


def words_to_digits(text: str) -> str:
    """'długa dwanaście' -> 'długa 12', 'czterysta jeden' -> '401', 'dwie osoby' -> '2 osoby'."""
    return _NUM_RUN.sub(lambda m: _numbers_in_run(m.group(0)), text)


@dataclass
class Precleaned:
    text: str
    dropped: list[str] = field(default_factory=list)

    @property
    def meaningful(self) -> bool:
        return is_meaningful(self.text)


def is_meaningful(text: str) -> bool:
    """Co najmniej dwie litery: odrzuca '...', '[MUZYKA]' po czyszczeniu, same liczby."""
    return len(_LETTER.findall(text)) >= 2


def remove_hallucinations(text: str) -> tuple[str, list[str]]:
    """Wycina frazy-halucynacje i zwraca (tekst, wycięte frazy)."""
    dropped: list[str] = []
    for pat in HALLUCINATIONS:
        dropped += [m.group(0).strip() for m in pat.finditer(text)]
        text = pat.sub(" ", text)
    return text, dropped


def collapse_repeats(text: str) -> str:
    """'halo halo halo' -> 'halo', 'nie wiem nie wiem' -> 'nie wiem'."""
    prev = None
    while prev != text:
        prev = text
        text = _REPEAT_BIGRAM.sub(r"\1", text)
        text = _REPEAT_WORD.sub(r"\1", text)
    return text


def preclean(text: str) -> Precleaned:
    text = _SPACES.sub(" ", text or "").strip()
    # Znaczniki dźwięków w nawiasach, np. [MUZYKA], (szum).
    text = re.sub(r"[\[(][^\])]{0,30}[\])]", " ", text)
    text, dropped = remove_hallucinations(text)
    kept: list[str] = []
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip(" ,;:-")
        if not is_meaningful(sentence):
            continue
        # Pętla Whispera: to samo zdanie kilka razy z rzędu.
        if kept and sentence.lower() == kept[-1].lower():
            dropped.append(sentence)
            continue
        kept.append(sentence)
    cleaned = collapse_repeats(" ".join(kept))
    cleaned = words_to_digits(cleaned)
    cleaned = _SPACES.sub(" ", cleaned).strip()
    return Precleaned(text=cleaned, dropped=dropped)
