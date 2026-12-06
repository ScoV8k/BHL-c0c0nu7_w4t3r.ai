# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## LLM czyszczący (`ai/`, 2026-12-06)
- **Model:** `qwen3:4b` przez Ollamę, `think=False`, temperatura 0, seed 42, `keep_alive=2h`. Ten sam model ma obsłużyć agenta (inny prompt). Zmiana: zmienna `CLEANER_MODEL`.
- **Wymuszony JSON:** schemat `CleanerOutput` (pydantic) przekazywany jako `format`. Przy niepoprawnej odpowiedzi jedna ponowna próba, potem zostaje poprzedni stan (flaga `kept_previous_state`).
- **Przebieg na całej transkrypcji** przy każdym fragmencie (rozmowy 112 są krótkie, `num_ctx=4096`), z poprzednim wynikiem jako punktem wyjścia. Fragmenty, które przyjdą w trakcie obliczeń, są łączone: liczy się tylko najnowszy stan (`meta.skipped_seqs`).
- **Wstępne czyszczenie w kodzie, nie w LLM:** zamiana liczebników na cyfry (model 4B mylił „czterysta jeden” z 41; po zmianie trafność adresu wzrosła z 5/9 do 9/9), halucynacje Whispera na ciszy („Dziękuję za obejrzenie”, napisy Amara.org), pętle powtórzeń, znaczniki typu `[MUZYKA]`. Wycięte fragmenty są w `transcript.dropped`.
- **Ochrona przed zmyślaniem:** adres i liczba osób muszą mieć dosłowny cytat z transkrypcji (`quote`). Bez cytatu pole dostaje status `do_sprawdzenia`. Znane pole nie wraca do `null`, gdy nowy fragment o nim milczy. Poprawka adresu w trakcie rozmowy jest przyjmowana z flagą `address_conflict`.
- **Liczba poszkodowanych:** wartości z backendu (`0 | 1 | 2-4 | 5+ | unknown`), nie z PDF (`1 | 2–5 | 6+`). **Silnik reguł musi przepisać punkty `poszkodowani_2_5` i `poszkodowani_6_plus` na `2-4` i `5+`.**
- **Basal-omni:** dostaje `BasalInput` (oczyszczony tekst, streszczenie, pola adres i liczba osób), nie surową transkrypcję. Interfejs `Classifier.classify(BasalInput) -> {oś: Label}` w `ai/basal.py`; do czasu implementacji `NullClassifier`.
- **Na razie bez zapisu do backendu** (`/reports`). Wynik to `PipelineResult` w kształcie zbliżonym do kontraktu A → C z PDF.

- **Pomiar `qwen3:4b`** (M4 Pro, 24 GB): 9/9 adresów i 9/9 liczby osób na `data/eval`, mediana 3,4 s na przebieg, 3,2 GB w pamięci. Szczegóły w `ai/README.md`.

### Zbiory danych
- `data/eval/*.json`: 9 syntetycznych transkrypcji napisanych przez zespół (3 sceny demo z dokumentu architektury + trudne przypadki: poprawka adresu, brak adresu, halucynacje Whispera, wiele osób). Adresy to prawdziwe ulice Warszawy, zdarzenia są fikcyjne.
