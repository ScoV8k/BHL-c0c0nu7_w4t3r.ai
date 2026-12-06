# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## LLM czyszczący (`ai/`, 2026-12-06)
- **Model:** `qwen3:4b` przez Ollamę, `think=False`, temperatura 0, seed 42, `keep_alive=2h`. Ten sam model ma obsłużyć agenta (inny prompt). Zmiana: zmienna `CLEANER_MODEL`.
- **Wymuszony JSON:** schemat `CleanerOutput` (pydantic) przekazywany jako `format`. Przy niepoprawnej odpowiedzi jedna ponowna próba, potem zostaje poprzedni stan (flaga `kept_previous_state`).
- **Przebieg na całej transkrypcji** przy każdym fragmencie (rozmowy 112 są krótkie, `num_ctx=4096`), z poprzednim wynikiem jako punktem wyjścia. Fragmenty, które przyjdą w trakcie obliczeń, są łączone: liczy się tylko najnowszy stan (`meta.skipped_seqs`).
- **Wstępne czyszczenie w kodzie, nie w LLM:** zamiana liczebników na cyfry (model 4B mylił „czterysta jeden” z 41; po zmianie trafność adresu wzrosła z 5/9 do 9/9), halucynacje Whispera na ciszy („Dziękuję za obejrzenie”, napisy Amara.org), pętle powtórzeń, znaczniki typu `[MUZYKA]`. Wycięte fragmenty są w `transcript.dropped`.
- **Ochrona przed zmyślaniem:** adres i liczba osób muszą mieć dosłowny cytat z transkrypcji (`quote`). Bez cytatu pole dostaje status `do_sprawdzenia`. Znane pole nie wraca do `null`, gdy nowy fragment o nim milczy. Poprawka adresu w trakcie rozmowy jest przyjmowana z flagą `address_conflict`. Poprawkę numeru („240 nie przepraszam 214”) wykrywa kod, bo kontrola cytatu jej nie łapie (oba numery padają): numer jest podmieniany na poprawiony, a adres dostaje status `do_sprawdzenia` i flagę `address_corrected`. Gdy zgłaszający poprawiał się przy adresie (znacznik „to znaczy”, „przepraszam”… do 6 słów od ulicy lub numeru), adres zostaje, ale dostaje `do_sprawdzenia` i flagę `address_uncertain` (oczekiwanie zespołu dla R5).
- **Liczba poszkodowanych:** wartości z backendu (schemat v3) i z PDF: `0 | 1 | 2-5 | 6+`, `null` = nie wiadomo.
- **Wejście z backendu:** rozmowa w całości z `repo.get_llm_input(incident_id)` (decyzja zespołu: transkrypcja po zakończeniu rozmowy), jeden przebieg LLM (`Pipeline.on_transcript`). Tryb na żywo (`on_chunk`) zostaje na wypadek transkrypcji w trakcie rozmowy. `ai/backend_io.evaluate_payload` buduje treść `POST /incidents/{id}/evaluate` (summary, fields, labels), ale na razie jej nie wysyła.
- **Basal-omni:** dostaje `BasalInput` (oczyszczony tekst, streszczenie, pola adres i liczba osób), nie surową transkrypcję. Interfejs `Classifier.classify(BasalInput) -> {oś: Label}` w `ai/basal.py`; do czasu implementacji `NullClassifier`.

- **Pomiar `qwen3:4b`** (M4 Pro, 24 GB) na `data/eval` (10 przypadków): cała rozmowa 9/10 adresów i 10/10 liczby osób (mediana 3,6 s), na żywo 10/10 i 10/10 (3,1 s); 3,2 GB w pamięci. Szczegóły i znany błąd w `ai/README.md`.
- **Test na rozmowach zespołu R1–R8** (`data/scripts/rozmowy_testowe.txt`, nieużywanych przy strojeniu): adres 7/8, liczba osób 5–6/8, mediana 4,8–5,5 s. Reguła promptu o poleceniach dyspozytora została odrzucona: nie usunęła ich ze streszczeń i psuła adres w R5.

### Zbiory danych
- `data/eval/*.json`: 10 syntetycznych transkrypcji napisanych przez zespół (3 sceny demo z dokumentu architektury + trudne przypadki: poprawka adresu, brak adresu, halucynacje Whispera, wiele osób). Adresy to prawdziwe ulice Warszawy, zdarzenia są fikcyjne.
