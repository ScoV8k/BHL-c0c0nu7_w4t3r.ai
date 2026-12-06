# ai/ - klasyfikacja zgłoszeń modelem basal-omni

Moduł `basal/classify.py` dostaje tekst zgłoszenia 112 (zwykle po polsku) i zwraca sześć etykiet
z pewnością i prawdopodobieństwami. To krok "basal-omni" z dokumentu architektury
(`ai/Architektura systemu ... .pdf`): po LLM-ie czyszczącym, przed silnikiem reguł.

Z potokiem (LLM czyszczący) łączy go adapter `ai.basal.BasalOmni`, który tłumaczy osie i wartości na nazwy z backendu (`rodzaj_zdarzenia`, `medyczne`…), zob. [ai/README.md](../ai/README.md#przekazanie-do-basal-omni-basalpy).

Moduł **tylko opisuje** zdarzenie. Priorytet, scenariusz, próg "do sprawdzenia" (pewność < 0,6)
i dobór wolontariuszy liczy silnik reguł (osoba C), nie ten moduł i nie model.

## Szybki start
```
# 1. serwer modelu (osobny terminal, zostaje otwarty; gotowy po ~10 s, linia "ready ... on port 8000")
HF_HUB_OFFLINE=1 ~/basal-env/bin/basal-serve --model ~/models/basal-omni-1.0-mini-MLX --mode mlx --port 8000

# 2. klasyfikacja (z katalogu projektu)
~/basal-env/bin/python -m basal.classify "Mężczyzna zasłabł na ulicy Długiej 12, nie reaguje."
```
Zatrzymanie serwera: `Ctrl+C` albo `pkill -f basal-serve`.

## Użycie z Pythona
```python
from basal.classify import classify

r = classify("Zalało mi piwnicę po ulewie, nikomu nic się nie stało.")
r["labels"]["event_type"]["value"]           # "aftermath_of_natural_disaster"
r["labels"]["life_danger"]["value"]          # False
r["labels"]["safe_for_volunteers"]["confidence"]  # 0.91
r["model"]                                   # "basal-omni"
```
Wymaga tylko `httpx` (jest w `requirements.txt`). Sam model działa w osobnym procesie (serwer HTTP),
więc kod projektu nie potrzebuje torch ani mlx.

## Etykiety
| Oś | Typ | Wartości |
|---|---|---|
| `event_type` | wybór | `medical`, `accident`, `fire`, `missing_person`, `aftermath_of_natural_disaster`, `daily_help`, `other` |
| `life_danger` | tak/nie | `true` / `false` |
| `critical_time` | tak/nie | `true` / `false` (pomoc musi być w ciągu minut) |
| `injured_people` | wybór | `"0"`, `"1"`, `"2-5"`, `"6+"` (stringi) |
| `safe_for_volunteers` | tak/nie | `true` / `false` (brak ognia, przemocy, chemii, rozbitych aut, ryzyka zawalenia) |
| `hands_demand` | wybór | `low` (1–2 osoby), `high` (np. poszukiwania, sprzątanie po powodzi) |

Osie odpowiadają tabeli z PDF (`rodzaj_zdarzenia`, `zagrozenie_zycia`, `czas_krytyczny`, `poszkodowani`,
`bezpieczne_dla_wolontariusza`, `potrzebne_rece`), ale klucze i wartości są po angielsku.
**YAML reguł z PDF używa nazw polskich** (`rodzaj_medyczne`, `poszkodowani_2_5`...), więc silnik reguł
musi używać nazw z tej tabeli albo je mapować.

## Format wyniku
```json
{
  "labels": {
    "event_type":  {"value": "medical", "confidence": 0.99,
                    "probabilities": {"medical": 0.99, "accident": 0.001, "...": 0.0}},
    "life_danger": {"value": true, "confidence": 0.99,
                    "probabilities": {"true": 0.99, "false": 0.01}},
    "...": {}
  },
  "model": "basal-omni"
}
```
- `value`: wybrana opcja; dla tak/nie `true`, gdy prawdopodobieństwo "tak" ≥ 0,5.
- `confidence`: prawdopodobieństwo wybranej opcji (skalibrowane przez basal). Poniżej 0,6 traktuj jako niepewne.
- `probabilities`: pełny rozkład, np. do pokazania na dashboardzie.
- To jest część `labels` kontraktu "Wynik potoku AI" z PDF. `incident_id`, `summary` i `fields`
  dokłada potok (LLM czyszczący).

## Błędy
Gdy serwer nie działa albo zwróci zły format, `classify()` rzuca `ValueError("basal-omni unavailable: ...")`.
Nie ma teraz zapasowego modelu: funkcja `_ollama` (LLM w Ollamie z wymuszonym JSON-em, `confidence` 0,5)
zostaje w pliku, ale nie jest wywoływana, a `OLLAMA_MODEL` jest pusty.

## Konfiguracja (zmienne środowiskowe)
| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `BASAL_URL` | `http://127.0.0.1:8000` | adres serwera basal |
| `CLASSIFY_TIMEOUT` | `30` | limit czasu zapytania (s) |

## Wydajność i jakość (M4, 32 GB, model `basal-omni-1.0-mini-MLX`)
- ~3 s na zgłoszenie (sześć pytań w jednym zapytaniu), pierwsze zapytanie po starcie ~5–7 s.
- 11 testowych zgłoszeń PL (trzy sceny demo z PDF, pożar, wypadek, zaginięcie, przemoc, gaz, kot, hałas)
  dostało trafne etykiety. Niepewne wyszły tylko przypadki naprawdę niejednoznaczne
  (np. "kobieta upadła, nie oddycha": medyczne czy wypadek).
- Pamięć modelu: ok. 8,5 GB (MLX, 8-bit).

## Zmiana pytań lub etykiet
Wszystko jest w słownikach `EVENT_TYPES`, `VICTIMS`, `HANDS` i `QUESTIONS` w `classify.py`.
- Pytania i opisy opcji są po angielsku, zgłoszenia po polsku. **`"lang": "pl"` w `_basal` musi zostać**:
  to język zgłoszenia. Z `"en"` wyniki dla polskich zgłoszeń były wyraźnie gorsze.
- Opis opcji wpływa na wynik tak samo jak pytanie. Przykład: bez zdania "first aid to someone who fainted
  is safe" model uznawał "zasłabł na ulicy" za niebezpieczne (a to scena demo C).
- Zmiana nazwy osi lub wartości zmienia kontrakt z silnikiem reguł i dashboardem: uzgodnij z osobą C i D.
- Po każdej zmianie puść kilka zgłoszeń testowych (np. trzy sceny demo) i porównaj z poprzednimi wynikami.

## Instalacja serwera (jednorazowo, macOS / Apple Silicon)
```
brew install uv aria2
uv venv --python 3.12 ~/basal-env
VIRTUAL_ENV=~/basal-env uv pip install "basal-engine[mlx]"
```
Model (8,6 GB). Zwykłe pobieranie z Hugging Face potrafi stać na wolnej sieci, więc wagi przez aria2 (16 połączeń):
```
D=~/models/basal-omni-1.0-mini-MLX; B=https://huggingface.co/Remek/basal-omni-1.0-mini-MLX/resolve/main
~/basal-env/bin/python -c "from huggingface_hub import snapshot_download as s; s('Remek/basal-omni-1.0-mini-MLX', local_dir='$D', ignore_patterns=['*.safetensors'])"
cd $D
aria2c -x16 -s16 -k10M -o model-00001-of-00002.safetensors $B/model-00001-of-00002.safetensors
aria2c -x16 -s16 -k10M -o model-00002-of-00002.safetensors $B/model-00002-of-00002.safetensors
shasum -a 256 -c SHA256SUMS
```
Każdy plik osobnym `aria2c`: oba w jednym wywołaniu mieszają zakresy i przerywają się.
Na CUDA zamiast MLX: `basal-serve --model Remek/basal-omni-1.0-mini --mode eager`.

## Typowe problemy
| Objaw | Przyczyna i rozwiązanie |
|---|---|
| `ValueError: basal-omni unavailable: ConnectError` | serwer nie działa: uruchom go (szybki start, krok 1) |
| `Address already in use` przy starcie serwera | serwer już działa na porcie 8000: `lsof -iTCP:8000` |
| `ModuleNotFoundError: httpx` | użyj `~/basal-env/bin/python` albo `pip install -r requirements.txt` |
| ostrzeżenie `CALIBRATION.mlx.json ... automatic thresholds disabled` | normalne przy modelu z lokalnego folderu; progi i tak liczy silnik reguł |
| `GET /` zwraca 404 | normalne; serwer odpowiada tylko na `POST /v1/systemone` |

Źródło modelu: [Remek/basal-omni-1.0-mini-MLX](https://huggingface.co/Remek/basal-omni-1.0-mini-MLX)
(Apache-2.0), silnik [rkinas/basal](https://github.com/rkinas/basal). Decyzje i wyniki testów: `docs/DECISIONS.md`.
