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

## Dashboard (rola D), 2026-12-06

### Dane
- Mapa Warszawy offline: OpenStreetMap (licencja ODbL) przez Protomaps Basemap, wycięty plik PMTiles
  `dashboard/public/map/warszawa.pmtiles` (bbox 20.85,52.09,21.28,52.37, zoom do 15).
- Zgłoszenia, jednostki i 12 wolontariuszy w dashboardzie: dane syntetyczne, napisane ręcznie.
- Rozmowy demo (sceny A i B/C) i rejestracja SMS: skrypty napisane ręcznie, symulują wynik Whispera,
  basal-omni i agenta (nie są prawdziwym wynikiem modeli).

### Założenia, których dokumentacja nie rozstrzyga (do potwierdzenia przez zespół)
- Aktywacja wolontariusza: profil „oczekuje” zmienia się na „aktywny” automatycznie po zgodzie
  i ukończonym quizie. Operator wolontariuszy tylko ogląda (profil zakłada i zmienia agent).
- Poziom zaufania: nowy wolontariusz z SMS-a ma zaufanie „niskie”; deklaracje z quizu
  (np. zawód) go nie podnoszą, bo nie da się ich sprawdzić. Wyższe zaufanie po wykonanych zadaniach.
- Rejon wolontariusza: wyciągany przez LLM z odpowiedzi otwartej (quiz nie ma pytania o rejon).
- Czas dojazdu w symulacji: wolna karetka 6 min, wszystkie zajęte 28 min (dokumentacja podaje wzór,
  w demo wystarczają dwie stałe). Na prezentacji mówimy, że to symulacja.
- Silnik reguł w `dashboard/src/sim/rules.ts` to zastępstwo modułu C na potrzeby demo dashboardu.
- Nazwy wartości w dashboardzie są takie jak w bazie (`backend/schema.sql`, `claude_database.md`):
  umiejętności `pierwsza_pomoc`, `sprzatanie`, `samochod`…; poszkodowani `0`/`1`/`2-5`/`6+`;
  status wolontariusza `oczekuje`/`aktywny`/`nieaktywny` (bez osobnego „szkicu”); zaufanie `trust_level` 1–3.
  Polskie napisy z ogonkami są tylko w interfejsie (mapy etykiet), nie w danych.
  Nazwy pól w TypeScript zostają w camelCase (np. `maxKm` ↔ `max_distance_km`) i będą mapowane przy podłączaniu API.
