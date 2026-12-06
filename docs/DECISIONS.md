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
  Po review-fixes dashboard używa angielskich kluczy etykiet, rodzajów i umiejętności jak `basal/classify.py`
  (`event_type`, `medical`, `first_aid`, `hands_demand: low/high`…); po polsku tylko napisy w interfejsie.

## Poprawki z przeglądu (branch review-fixes)
- Tożsamość żądania (PoC): nagłówki `X-Role` (operator|agent), `X-Token`, `X-Operator`; tokeny w env `BHL_OPERATOR_TOKEN`
  i `BHL_AGENT_TOKEN`. Bez ustawionych tokenów tryb deweloperski (jak dotąd). Z tokenami: zgoda człowieka i `source=operator`
  tylko od operatora, `actor`/`author`/`approved_by` ustala serwer. Tokeny są współdzielone, bez wygasania: wystarczy na demo.
- Odrzucone akcje (403/404/409/422) trafiają do `audit_log` z `reason="odrzucone"` i `result.error`.
- Baza: tryb WAL, `busy_timeout`, `BEGIN IMMEDIATE` przy zapisach na zgłoszeniu, `_bump` z warunkiem na wersję.
- Treść SMS zadania: `backend/config/sms_warnings.yaml` (ostrzeżenia wg rodzaju, nazwy rodzajów po polsku).
- Whisper (`whisper/transcribe_to_db.py`) pisze tylko przez `POST /ingest/transcript` (adres: `BHL_API`).
- Pętla wygaszania braku odpowiedzi w tle: `BHL_EXPIRE_LOOP` (domyślnie włączona; `0` wyłącza), `BHL_EXPIRE_INTERVAL` (domyślnie 30 s).
- `close_incident` zawsze wymaga zgody człowieka; wyjątek tylko `by_volunteer_sms=True` (KONIEC, scenariusze 1 i 3).
- `EXTRA_CANDIDATES = 0` zostaje (decyzja zespołu, commit 686a4b5).

## Nazewnictwo etykiet: angielski (review-fixes)
- Osie, rodzaje zdarzeń i umiejętności mają angielskie klucze, takie jak w `basal/classify.py`: `event_type`
  (`medical`, `accident`, `fire`, `missing_person`, `aftermath_of_natural_disaster`, `daily_help`, `other`), `life_danger`,
  `critical_time`, `injured_people` (`"0"`, `"1"`, `"2-5"`, `"6+"`), `safe_for_volunteers`, `hands_demand` (`low`, `high`).
  Tak/nie to `true`/`false`. Umiejętności: `first_aid`, `car`, `search`, `cleanup`, `care`, `carrying`, `transport`.
- Polski zostaje wyłącznie w danych: transkrypcje, streszczenia, adresy, treść SMS-ów, nazwy rodzajów w `kind_names`.
- Backend waliduje wartości etykiet (`repo.LABEL_VALUES`), a test `test_classifier_contract.py` porównuje słownictwo backendu
  ze słownikiem klasyfikatora, więc rozjazd nazw (znalezisko I1) kończy się czerwonym testem, nie cichym 422 na demo.
- Poza zakresem (nadal polskie identyfikatory): statusy zgłoszeń/przydziałów/jednostek (`nowe`, `zgoda`, `wolna`),
  typy jednostek (`karetka`, `straz`), komendy SMS (TAK/NIE/KONIEC), nazwy kolumn bazy i klucze YAML silnika reguł.

## Otwarte decyzje (do uzgodnienia z osobą B)
- R3: przy włączonych tokenach agent nigdy nie przeprowadzi zatwierdzonego `dispatch`/`close`, bo zgodę honoruje tylko token
  operatora. Opcje: (a) handler zgody ACP (`session/request_permission`) trzyma token operatora i wysyła akcję z nim,
  (b) osobny endpoint `/approvals` (operator zatwierdza, agent wykonuje). Nie wdrożone do czasu decyzji.
- Tokeny są współdzielone (jeden na rolę), bez wygasania. Wystarczy na demo w zamkniętej sieci.

## Etykiety i reguły (branch rules)
- Osie etykiet są w `backend/config/labels.yaml` (jedno źródło prawdy dla basal-omni, API i silnika). Dodane osie:
  kategoria_krytyczna, uwiezieni, zagrozenie_narasta, osoby_wrazliwe, zagrozenie_dodatkowe, utrudniony_dojazd,
  adres_niepewny, potrzebny_sprzet. Powód: scenariusze powodziowe (odcięci przez wodę, piwnica z prądem, niepewny adres).
- Reguły biznesowe (punkty, progi, reguły twarde, blokady wolontariuszy, okna krytyczne, prędkości, jednostki)
  są w `backend/config/rules.yaml`. Silnik: `backend/app/rules.py`, zwykły kod, błędna konfiguracja wywala się przy starcie.
- Okno krytyczne dla `utoniecie` (5 min) to nasza propozycja, do akceptacji zespołu.
- Wartość `potrzebne_rece`: "mało" / "dużo" (z polskimi znakami, jak w dokumentacji i seedzie).
- Przegląd reguł na nagraniach R1-R8: usunięto `gorsza` z `kategoria_krytyczna` (niepewna kategoria wymuszała P1),
  `uwiezieni=tak` blokuje wolontariuszy, +1 pkt za `skutki_zywiolu`, dziecko odcięte przez narastające zagrożenie = P1,
  6+ poszkodowanych w żywiole = straż (nie 2 karetki), brak jednostki domyślnej dla P4.
- Otwarte: `zagrozenie_dodatkowe=prad` blokuje wolontariuszy (R2 wychodzi jako tylko służby). Skrypt nagrań numeruje "opcje"
  inaczej niż dokumentacja (tam 1 = tylko służby, w dokumentacji 1 = tylko wolontariusze) - ujednolicić.

- Nazewnictwo (rules): osie, wartości, rodzaje i umiejętności po angielsku, jak w `basal/classify.py`; tak/nie to `true`/`false`.
  Nowe osie: `critical_condition` (`none`, `cardiac_arrest`, `heart_attack_or_collapse`, `injury_without_bleeding`, `drowning`),
  `trapped`, `escalating`, `vulnerable_people` (`none`, `child`, `senior`, `disability_or_illness`), `extra_hazard`
  (`none`, `electricity`, `gas`, `chemicals`, `structural`), `access_blocked`, `address_uncertain`, `equipment_needed`
  (`none`, `pump`, `boat`, `car`, `stretcher`). Klucze strukturalne YAML silnika (`punkty`, `progi`, `jesli`...) zostały po polsku.

## Dashboard ↔ backend (2026-12-06)
- Dashboard czyta bazę przez API (proxy Vite `/api` → `localhost:8000`, backend nie ma CORS) i odświeża stan po każdym
  zdarzeniu z `/ws` (nowy wpis audytu). Gdy API nie odpowiada: tryb „Demo” (dane przykładowe w przeglądarce), znacznik
  w nagłówku, ponowna próba co 5 s.
- Zapis tylko przez API: PATCH pól i etykiet z wersją (409 = komunikat), cancel, close i dispatch z `approved_by=operator`,
  pause, notify, `/sms/inbound`. Audyt zapisuje backend.
- Symulator rozmowy w trybie bazy stoi w miejscu potoku AI: fragmenty → `/ingest/transcript`, etykiety (skrypt sceny albo
  słowa kluczowe) i wynik zastępczego silnika reguł (`dashboard/src/sim/rules.ts`) → `/evaluate`, adres → PATCH `lat/lon`.
  Po poprawce etykiety przez operatora dashboard też wysyła wynik reguł, bo backend sam reguł nie przelicza.
  Do zastąpienia przez prawdziwy potok (Whisper, LLM, basal-omni, `backend/app/rules.py`).
- `uvicorn` potrzebuje biblioteki `websockets` (albo `uvicorn[standard]`), inaczej `/ws` zwraca 404.
- Zgłoszenie bez etykiet (potok AI go jeszcze nie ocenił) dashboard pokazuje jako „czeka na ocenę AI”, a nie jako P4 /
  scenariusz 4 z domyślnymi wartościami. Operator może ręcznie ustawić priorytet, rodzaj i scenariusz.
- Dodatkowe osie z `backend/config/labels.yaml` (trapped, extra_hazard, …) są w panelu tylko do odczytu, w zwijanej liście
  „Dodatkowe etykiety”. Alarmujące wartości widać od razu w jej nagłówku. Operator poprawia tylko 6 osi z Worda.
- Na prezentacji mówimy wprost: przyciski „Symuluj rozmowę” i „Nowa rozmowa” zastępują Whispera, basal-omni i silnik
  reguł (opis jest też w interfejsie). Docelowo zdarzenia pochodzą z potoku zespołu.
