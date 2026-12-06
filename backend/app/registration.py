"""Rejestracja wolontariusza przez SMS (Word: START -> zgoda -> quiz z pytaniami zamkniętymi -> jedno pytanie otwarte).

Profil z odpowiedzi zamkniętych wynika z REGUŁ (bez modelu). Z odpowiedzi otwartej bierzemy dzielnicę (słownik, pozycja
przybliżona: środek dzielnicy) i zapisujemy całą treść w uwagach; dokładniejszą analizę może zrobić LLM agenta.
Czyste funkcje: stan to numer kroku w profile.reg_step (0 = zgoda, 1..N = pytania, N+1 = pytanie otwarte).
Te same pytania ma tryb demo dashboardu (dashboard/src/sms/quiz.ts).
"""
import re
import unicodedata

CONSENT = ("Dzień dobry, tu system wolontariuszy. Czy zgadzasz się na kontakt SMS i zapis danych do koordynacji pomocy? "
           "Odpisz TAK lub NIE.")
CONSENT_NO = "Rozumiemy, nie zapisujemy Twoich danych. Gdybyś zmienił zdanie, napisz START."

# (treść, wiele liter?, {litera: zmiana profilu}); zmiana: skills (umiejętności), profile (pola JSON), max_distance_km
QUESTIONS = [
    ("1/6 Pierwsza pomoc: A) kurs z certyfikatem w ostatnich 2 latach, B) starszy kurs, C) brak", False,
     {"A": {"skills": ["first_aid"]}, "B": {"skills": ["first_aid"]}, "C": {}}),
    ("2/6 Masz samochód i prawo jazdy? A) tak, B) nie", False,
     {"A": {"skills": ["car"]}, "B": {}}),
    ("3/6 Kiedy możesz pomagać? A) w dzień, B) wieczorem, C) w weekendy, D) o każdej porze", False,
     {"A": {"profile": {"dostepnosc": "w dzień"}}, "B": {"profile": {"dostepnosc": "wieczorem"}},
      "C": {"profile": {"dostepnosc": "w weekendy"}}, "D": {"profile": {"dostepnosc": "o każdej porze"}}}),
    ("4/6 Jak daleko możesz dojechać? A) 1 km, B) 3 km, C) 10 km", False,
     {"A": {"max_distance_km": 1}, "B": {"max_distance_km": 3}, "C": {"max_distance_km": 10}}),
    ("5/6 Czym możesz się zająć? Można kilka liter. A) sprzątanie i noszenie, B) opieka, C) poszukiwania, D) transport", True,
     {"A": {"skills": ["cleanup", "carrying"]}, "B": {"skills": ["care"]}, "C": {"skills": ["search"]},
      "D": {"skills": ["transport"]}}),
    ("6/6 Masz ograniczenia zdrowotne? A) nie, B) nie mogę dźwigać, C) inne", False,
     {"A": {"profile": {"ograniczenia": "brak"}}, "B": {"profile": {"ograniczenia": "nie może dźwigać"}},
      "C": {"profile": {"ograniczenia": "inne (do wyjaśnienia)"}}}),
]
OPEN_QUESTION = "Ostatnie pytanie: napisz krótko, co umiesz i w jakiej dzielnicy mieszkasz."
OPEN_RETRY = "Nie rozpoznaliśmy dzielnicy. Napisz, w jakiej dzielnicy Warszawy mieszkasz (np. Mokotów, Praga-Południe)."
DONE = ("Dziękujemy, profil zapisany. Napiszemy, gdy ktoś w pobliżu będzie potrzebował pomocy. "
        "Komendy: TAK, NIE, KONIEC, PROBLEM, STOP.")
OPEN_STEP = len(QUESTIONS) + 1

# Dzielnice Warszawy: wzorzec (bez polskich znaków), nazwa, środek dzielnicy (pozycja przybliżona)
DISTRICTS = [
    (r"bielan", "Bielany", 52.2836, 20.9603), (r"mokotow", "Mokotów", 52.1934, 21.0337),
    (r"\bwol[iaey]\b", "Wola", 52.2363, 20.9667), (r"ursynow", "Ursynów", 52.1494, 21.0453),
    (r"pra(g[aeiy]|dze).*poludn|grochow|saska", "Praga-Południe", 52.2392, 21.0828), (r"pra(g[aeiy]|dze)", "Praga-Północ", 52.2575, 21.0331),
    (r"zoliborz", "Żoliborz", 52.2683, 20.9840), (r"srodmie", "Śródmieście", 52.2297, 21.0122),
    (r"targow", "Targówek", 52.2899, 21.0496), (r"bemow", "Bemowo", 52.2541, 20.9124),
    (r"ocho(t|ci)", "Ochota", 52.2121, 20.9724), (r"wloch", "Włochy", 52.1946, 20.9300),
    (r"wilanow", "Wilanów", 52.1650, 21.0905), (r"wawer|wawrz", "Wawer", 52.1965, 21.1771),
    (r"bialol[ae]k|bialolec", "Białołęka", 52.3187, 20.9706), (r"ursus", "Ursus", 52.1953, 20.8838),
    (r"rembert", "Rembertów", 52.2603, 21.1452), (r"wesol", "Wesoła", 52.2462, 21.2278),
]


def _norm(text):
    t = (text or "").lower().replace("ł", "l")
    return "".join(ch for ch in unicodedata.normalize("NFKD", t) if not unicodedata.combining(ch))


def find_district(text):
    t = _norm(text)
    for pattern, name, lat, lon in DISTRICTS:
        if re.search(pattern, t):
            return {"name": name, "lat": lat, "lon": lon}
    return None


def question(step):
    """Treść pytania dla kroku 1..N albo pytanie otwarte."""
    return QUESTIONS[step - 1][0] if 1 <= step <= len(QUESTIONS) else OPEN_QUESTION


def parse_letters(step, text):
    """Litery odpowiedzi na pytanie `step` ("a", "B D", "a,c") albo None, gdy odpowiedź nie pasuje."""
    _, multi, options = QUESTIONS[step - 1]
    letters = re.findall(r"\b([A-Za-z])\b", text or "")
    letters = list(dict.fromkeys(x.upper() for x in letters))
    if not letters or any(x not in options for x in letters) or (not multi and len(letters) > 1):
        return None
    return letters


def apply_answer(step, letters):
    """-> zmiana profilu: {"skills": [...], "profile": {...}, "max_distance_km": n} (tylko obecne klucze)."""
    out = {"skills": [], "profile": {}}
    for x in letters:
        change = QUESTIONS[step - 1][2][x]
        out["skills"] += change.get("skills", [])
        out["profile"].update(change.get("profile", {}))
        if "max_distance_km" in change:
            out["max_distance_km"] = change["max_distance_km"]
    return out
