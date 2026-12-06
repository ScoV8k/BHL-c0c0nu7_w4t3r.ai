# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## Klasyfikacja: basal-omni (System One)
- Model: `Remek/basal-omni-1.0-mini-MLX` (4B, Gemma 4, Apache-2.0, Hugging Face), serwer `basal-serve`
  (pip `basal-engine`, https://github.com/rkinas/basal). ~8.5 GB na Apple Silicon, mieści się w budżecie.
  Model nie generuje tekstu: dla każdego pytania zwraca rozkład prawdopodobieństwa po opcjach (skalibrowany).
- Etykiety (jedno zapytanie) wg dokumentu architektury: rodzaj_zdarzenia (choice), zagrozenie_zycia,
  czas_krytyczny, bezpieczne_dla_wolontariusza (noul), poszkodowani (choice: 0/1/2-5/6+), potrzebne_rece
  (choice: malo/duzo). Wcześniejsze etykiety ciężkość 1-10 i potrzebny specjalista usunięte (nie ma ich w regułach).
- Klient przez surowy httpx (prościej niż basal-sdk, jedna zależność).
- Fallback: LLM w Ollamie z wymuszonym schematem JSON, oznaczony `model: "ollama-fallback"`, `confidence: 0.5` (poniżej progu 0,6 -> "do sprawdzenia").
- Progi (np. do wolontariusza) liczy kod reguł na podstawie `confidence`, nie model.
- Alternatywa bez zmian w kodzie: `Remek/basal-omni-2.0-mini` (tylko tekst, wyższy wynik Werdykt).
- Test 2026-12-06 (M4, 32 GB, MLX): start serwera ~10 s, ~2.9 s na zgłoszenie (4 pytania w jednym zapytaniu).
  7 przykładowych zgłoszeń PL: zagrożenie/specjalista/ciężkość trafne (np. zatrzymanie oddechu 9.4, kot na drzewie 1.1).
  Opisy opcji injured_count doprecyzowane (np. "dużo rannych" -> 6+, zgłoszenie bez rannych -> 0).
  Uwaga: dla modelu z lokalnego folderu basal wyłącza automatyczne progi kalibracji (ostrzeżenie przy starcie);
  progi i tak liczy nasz kod reguł.
- Test 2026-12-06, osie z dokumentu: ~4 s na zgłoszenie (6 pytań). 9 zgłoszeń PL (3 sceny demo + pożar, wypadek,
  zaginięcie, przemoc, gaz, kot): rodzaj, zagrożenie, czas krytyczny i bezpieczeństwo trafne. Pytanie o bezpieczeństwo
  wprost wymienia ogień, przemoc, chemię, rozbite pojazdy i mówi, że pierwsza pomoc przy zasłabnięciu jest bezpieczna
  (inaczej "zasłabł na ulicy" dawało false 0.54, a to scena demo C). Fallback (Ollama, Qwen 9B) ~14 s.
- 2026-12-06: pytania i opisy opcji dla modelu po angielsku, klucze wartości po polsku (YAML reguł).
  `lang: "pl"` (język zgłoszenia): z `lang: "en"` wyniki dla polskich zgłoszeń były gorsze (kot na drzewie
  jako czas krytyczny 0.93). Z `"pl"` 11 polskich zgłoszeń trafnie, ~3 s każde.
  Fallback na Ollamę wyłączony: przy braku serwera classify() rzuca ValueError.

## LLM czyszczący (`ai/`, 2026-12-06)
- **Model:** `qwen3:4b` przez Ollamę, `think=False`, temperatura 0, seed 42, `keep_alive=2h`. Ten sam model ma obsłużyć agenta (inny prompt). Zmiana: zmienna `CLEANER_MODEL`.
- **Wymuszony JSON:** schemat `CleanerOutput` (pydantic) przekazywany jako `format`. Przy niepoprawnej odpowiedzi jedna ponowna próba, potem zostaje poprzedni stan (flaga `kept_previous_state`).
- **Przebieg na całej transkrypcji** przy każdym fragmencie (rozmowy 112 są krótkie, `num_ctx=4096`), z poprzednim wynikiem jako punktem wyjścia. Fragmenty, które przyjdą w trakcie obliczeń, są łączone: liczy się tylko najnowszy stan (`meta.skipped_seqs`).
- **Wstępne czyszczenie w kodzie, nie w LLM:** zamiana liczebników na cyfry (model 4B mylił „czterysta jeden” z 41; po zmianie trafność adresu wzrosła z 5/9 do 9/9), halucynacje Whispera na ciszy („Dziękuję za obejrzenie”, napisy Amara.org), pętle powtórzeń, znaczniki typu `[MUZYKA]`. Wycięte fragmenty są w `transcript.dropped`.
- **Ochrona przed zmyślaniem:** adres i liczba osób muszą mieć dosłowny cytat z transkrypcji (`quote`). Bez cytatu pole dostaje status `do_sprawdzenia`. Znane pole nie wraca do `null`, gdy nowy fragment o nim milczy. Poprawka adresu w trakcie rozmowy jest przyjmowana z flagą `address_conflict`. Poprawkę numeru („240 nie przepraszam 214”) wykrywa kod, bo kontrola cytatu jej nie łapie (oba numery padają): numer jest podmieniany na poprawiony, a adres dostaje status `do_sprawdzenia` i flagę `address_corrected`. Gdy zgłaszający poprawiał się przy adresie (znacznik „to znaczy”, „przepraszam”… do 6 słów od ulicy lub numeru), adres zostaje, ale dostaje `do_sprawdzenia` i flagę `address_uncertain` (oczekiwanie zespołu dla R5).
- **Liczba poszkodowanych:** wartości z backendu (schemat v3) i z PDF: `0 | 1 | 2-5 | 6+`, `null` = nie wiadomo.
- **Wejście z backendu:** rozmowa w całości z `repo.get_llm_input(incident_id)` (decyzja zespołu: transkrypcja po zakończeniu rozmowy), jeden przebieg LLM (`Pipeline.on_transcript`). Tryb na żywo (`on_chunk`) zostaje na wypadek transkrypcji w trakcie rozmowy. `ai/backend_io.evaluate_payload` buduje treść `POST /incidents/{id}/evaluate` (summary, fields, labels), ale na razie jej nie wysyła.
- **Basal-omni:** dostaje oczyszczony tekst (`BasalInput.text`), nie surową transkrypcję. Adapter `ai.basal.BasalOmni` woła `basal.classify.classify` i tłumaczy angielskie osie i wartości na nazwy z backendu (`LABEL_AXES`, `KINDS`; `potrzebne_rece`: `mało`/`dużo` jak w `seed.py`), bo backend odrzuca nieznane osie. `Label` ma też `probabilities` (pełny rozkład). Błąd basala: `labels = {}` i flaga `basal_error`. Liczba osób z cleanera i z basala może się różnić: flaga `victims_basal_mismatch`, wybór źródła należy do silnika reguł (do ustalenia). Pomiar na 18 rozmowach: cleaner + basal 5,6 s (mediana; basal 1,4 s); liczba osób różni się w 9/18, bo basal liczy tylko rannych, a cleaner także zagrożonych (szczegóły w `ai/README.md`).

- **Pomiar `qwen3:4b`** (M4 Pro, 24 GB) na `data/eval` (10 przypadków): cała rozmowa 9/10 adresów i 10/10 liczby osób (mediana 3,6 s), na żywo 10/10 i 10/10 (3,1 s); 3,2 GB w pamięci. Szczegóły i znany błąd w `ai/README.md`.
- **Test na rozmowach zespołu R1–R8** (`data/scripts/rozmowy_testowe.txt`, nieużywanych przy strojeniu): adres 7/8, liczba osób 5–6/8, mediana 4,8–5,5 s. Reguła promptu o poleceniach dyspozytora została odrzucona: nie usunęła ich ze streszczeń i psuła adres w R5.

### Zbiory danych
- `data/eval/*.json`: 10 syntetycznych transkrypcji napisanych przez zespół (3 sceny demo z dokumentu architektury + trudne przypadki: poprawka adresu, brak adresu, halucynacje Whispera, wiele osób). Adresy to prawdziwe ulice Warszawy, zdarzenia są fikcyjne.
