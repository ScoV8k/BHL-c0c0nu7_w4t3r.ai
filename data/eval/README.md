# Zbiór ewaluacyjny LLM czyszczącego

Syntetyczne transkrypcje (10 przypadków) rozmów na 112 i SMS-ów obywateli ze znaną poprawną odpowiedzią. Służą do mierzenia, jak dobrze LLM czyszczący ([ai/](../../ai/README.md)) wyciąga **adres** i **liczbę poszkodowanych** oraz ile trwa jeden przebieg.

- **Pochodzenie:** napisane ręcznie przez zespół (BHL 2026). Adresy to prawdziwe ulice Warszawy, a zdarzenia, osoby i numery telefonów są fikcyjne. Brak danych osobowych.
- **Styl:** taki, jaki daje Whisper `small` na polskim nagraniu telefonicznym: małe litery, mało interpunkcji, liczby słownie, powtórzenia („halo halo”), pytania dyspozytora wymieszane z odpowiedziami, czasem halucynacja na ciszy („Dziękuję za obejrzenie.”).
- **Licencja:** własne dane projektu, do swobodnego użytku w repozytorium.

## Format pliku

Jeden plik `.json` to jedna rozmowa albo jeden SMS:

```json
{
  "name": "Scena B/C: zasłabnięcie",
  "source": "call",
  "chunks": [
    "halo halo sąsiad leży na klatce nie odpowiada",
    "gdzie pani jest długa dwanaście drugie piętro"
  ],
  "expected": { "address": "Długa 12", "victims": "1" }
}
```

| Pole | Opis |
|---|---|
| `name` | Nazwa przypadku w raporcie |
| `source` | `call` albo `sms`. Domyślnie (`--mode full`) fragmenty są sklejane spacją i idą raz przez `Pipeline.on_transcript`, tak jak tekst z `repo.get_llm_input`. W `--mode live` rozmowy idą fragment po fragmencie przez `Pipeline.on_chunk`; SMS zawsze idzie jednym przebiegiem. |
| `chunks` | Kolejne fragmenty transkrypcji (jeden fragment to ok. 5–10 s rozmowy) |
| `expected.address` | Oczekiwany adres albo `null`, gdy w rozmowie go nie ma. Porównanie bez wielkości liter i interpunkcji: wynik musi **zawierać** ten napis (`"Jerozolimskie 54"` pasuje do `"Aleje Jerozolimskie 54"`). |
| `expected.victims` | Oczekiwana liczba osób: `"0"`, `"1"`, `"2-5"`, `"6+"` albo `null` (nie wiadomo), jak w `backend/schema.sql` (schemat v3) |

## Przypadki

| Plik | Co sprawdza | Adres | Osoby |
|---|---|---|---|
| `a_powodz_sms.json` | Scena A z dokumentu architektury, wariant SMS: tekst częściowo bez polskich znaków („zalalo”, „piwnice”) | Wał Miedzeszyński 401 | 0 |
| `a_powodz_rozmowa.json` | Scena A, rozmowa: „nie nie nikt” oznacza 0 osób, a nie `null` | Wał Miedzeszyński 401 | 0 |
| `b_zaslabniecie.json` | Scena B i C: adres podany słownie, halucynacja Whispera doklejona do ostatniego zdania | Długa 12 | 1 |
| `kolizja.json` | Nazwa wieloczłonowa („aleje jerozolimskie”), liczba osób z opisu („dwie osoby krwawią, a kierowca…”) | Jerozolimskie 54 | 2-5 |
| `zaginiecie.json` | Miejsce zamiast adresu (`kind = "miejsce"`), wiek nie może trafić do pola osób | Park Skaryszewski | 1 |
| `pozar_wiele_osob.json` | Duża liczba („chyba z sześć osób”) mapowana na przedział | Grochowska 120 | 6+ |
| `poprawka_adresu.json` | Zgłaszający poprawia numer: wynik musi mieć ostatnią wersję i flagę `address_conflict` | Marszałkowska 14 | 1 |
| `brak_adresu.json` | Brak adresu („jakieś bloki, obok jest żabka”): model nie może go zmyślić | `null` | 1 |
| `gaz_poprawka_numeru.json` | Poprawka numeru w jednym fragmencie („240 nie przepraszam 214”): oba numery padają, więc kontrola cytatu nie wystarczy. Pierwotnie przypadek z prezentacji, na którym model się pomylił; teraz test regresyjny. | Grochowska 214 | 1 |
| `halucynacje.json` | Pierwszy fragment to sama halucynacja (musi trafić do `transcript.dropped`), znacznik `[MUZYKA]` | Puławska 300 | 0 |

## Uruchomienie

```bash
ollama serve &                                   # jeśli Ollama nie działa jako usługa
.venv/bin/python -m ai.eval                      # cała rozmowa naraz, model z CLEANER_MODEL (domyślnie qwen3:4b)
.venv/bin/python -m ai.eval --mode live          # fragment po fragmencie
.venv/bin/python -m ai.eval --model gemma3:4b    # porównanie z innym modelem
.venv/bin/python -m ai.cli --text data/eval/kolizja.json   # pełny wynik po każdym fragmencie
```

Raport pokazuje dla każdego przypadku adres, liczbę osób, flagi i streszczenie, a na końcu trafność obu pól oraz czas przebiegu (mediana, p95, max). Wyniki ostatniego pomiaru są w [ai/README.md](../../ai/README.md#wyniki-na-modelu).

## Dodawanie przypadku

1. Skopiuj najbliższy plik i zmień `name`, `chunks` i `expected`.
2. Pisz jak Whisper, nie jak człowiek: bez wielkich liter i kropek, liczby słownie.
3. Jeden plik sprawdza jedną trudność. Wpisz ją do tabeli wyżej.
4. Uruchom `python -m ai.eval` i sprawdź, czy nowy przypadek nie psuje pozostałych.
