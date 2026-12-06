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
- **Basal-omni:** dostaje oczyszczony tekst (`BasalInput.text`), nie surową transkrypcję. Adapter `ai.basal.BasalOmni` woła `basal.classify.classify` i przekazuje angielskie osie i wartości bez zmian: backend (`labels.yaml`, `LABEL_AXES`, `KINDS`) używa tych samych nazw, a polskie odrzuca (422). `Label` ma też `probabilities` (pełny rozkład). Błąd basala: `labels = {}` i flaga `basal_error`. Liczba osób z cleanera i z basala może się różnić: flaga `victims_basal_mismatch`, wybór źródła należy do silnika reguł (do ustalenia). Pomiar na 18 rozmowach: cleaner + basal 5,6 s (mediana; basal 1,4 s); liczba osób różni się w 9/18, bo basal liczy tylko rannych, a cleaner także zagrożonych (szczegóły w `ai/README.md`).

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
- **Pomiar `qwen3:4b`** (M4 Pro, 24 GB) na `data/eval` (10 przypadków): cała rozmowa 9/10 adresów i 10/10 liczby osób (mediana 3,6 s), na żywo 10/10 i 10/10 (3,1 s); 3,2 GB w pamięci. Szczegóły i znany błąd w `ai/README.md`.
- **Test na rozmowach zespołu R1–R8** (`data/scripts/rozmowy_testowe.txt`, nieużywanych przy strojeniu): adres 7/8, liczba osób 5–6/8, mediana 4,8–5,5 s. Reguła promptu o poleceniach dyspozytora została odrzucona: nie usunęła ich ze streszczeń i psuła adres w R5.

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
- Symulator rozmowy w trybie bazy stoi w miejscu potoku AI: fragmenty → `/ingest/transcript`, streszczenie, adres i etykiety
  (skrypt sceny albo słowa kluczowe, plus `critical_condition` wyprowadzone z tekstu) → `/evaluate` bez `result`.
  Geokoder, ETA, reguły i powiadomienie wolontariuszy liczy backend. Po poprawce etykiety: PATCH + `/reevaluate`.
  „Zwiększ obciążenie” w trybie bazy: `/simulation/load` + `/reevaluate` otwartych zgłoszeń. Adresy scen i ulice z rozmowy
  ręcznej dopisane do `backend/config/geocode.yaml`.
- `uvicorn` potrzebuje biblioteki `websockets` (albo `uvicorn[standard]`), inaczej `/ws` zwraca 404.
- Zgłoszenie bez etykiet (potok AI go jeszcze nie ocenił) dashboard pokazuje jako „czeka na ocenę AI”, a nie jako P4 /
  scenariusz 4 z domyślnymi wartościami. Operator może ręcznie ustawić priorytet, rodzaj i scenariusz.
- Dodatkowe osie z `backend/config/labels.yaml` (trapped, extra_hazard, …) są w panelu tylko do odczytu, w zwijanej liście
  „Dodatkowe etykiety”. Alarmujące wartości widać od razu w jej nagłówku. Operator poprawia tylko 6 osi z Worda.
- Na prezentacji mówimy wprost: przyciski „Symuluj rozmowę” i „Nowa rozmowa” zastępują Whispera, basal-omni i silnik
  reguł (opis jest też w interfejsie). Docelowo zdarzenia pochodzą z potoku zespołu.
## Orkiestracja (branch orchestration)
- Backend sam liczy reguły, gdy dostaje etykiety bez `result` (`repo.evaluate_with_rules`). Jedno miejsce prawdy, klient niczego nie liczy.
- Geokoder offline na słowniku demo (`backend/config/geocode.yaml`, współrzędne PRZYBLIŻONE). Nieznany adres = brak pozycji, powiedziane wprost
  w uzasadnieniu. Pozycji ustawionej przez operatora geokoder nie rusza.
- ETA to symulacja: czas do zwolnienia jednostki (`free_at`, a bez niego `domyslna_zajetosc_min`) + odległość / stała prędkość.
- Liczba wolontariuszy w scenariuszach 1 i 2 to [1, 2] z dokumentacji: 1, a przy 2-5 poszkodowanych 2 (6+: max). Wcześniej silnik zawsze brał 2.
- "Zwiększ obciążenie": `POST /simulation/load` zajmuje wolne jednostki typu na zadany czas; `reset` zwalnia tylko takie sztucznie zajęte.
- Nie wdrożone: F4 (agent ACP na `origin/main-agent`, potok AI na `origin/feature/llm-cleaner`: oba oparte na starym `main`, wymagają osobnego
  przeglądu i merge'a) oraz F5 (dashboard podpięty do API: osoba D).

- **Pozycja z geokodera znika przy nowym nieznanym adresie** (O1): lepszy brak ETA z jasnym uzasadnieniem niż ETA do starego adresu. Pozycji operatora nie ruszamy.
- **Kolejka jednostek** (O2): jednostka zajęta w symulacji obciążenia może zostać przypisana (operator zatwierdza); ETA liczy wtedy czas do jej zwolnienia.
- **Interpolacja numerów domów** (O3): liniowo między dwoma znanymi numerami ulicy, oznaczona jako przybliżona (O4).

### Zbiory danych
- `data/eval/*.json`: 10 syntetycznych transkrypcji napisanych przez zespół (3 sceny demo z dokumentu architektury + trudne przypadki: poprawka adresu, brak adresu, halucynacje Whispera, wiele osób). Adresy to prawdziwe ulice Warszawy, zdarzenia są fikcyjne.

- **Potok AI zapisuje wynik i działa w tle** (K1): `ai/worker.py` odpytuje backend (polling co 3 s, prosto i bez zmian w backendzie) zamiast webhooka. Jedna ścieżka zapisu: wynik idzie przez `POST /incidents/{id}/evaluate` z tokenem agenta. Powód pollingu: nie dotykamy backendu ani Whispera, a opóźnienie 3-6 s jest pomijalne wobec czasu LLM.

## Rozmowa nagrywana na żywo podczas pokazu (2026-12-06)
- Dashboard nagrywa mikrofon w przeglądarce (Web Audio), tnie mowę na fragmenty przy pauzach (0,7 s ciszy, max 10 s)
  i wysyła je jako PCM 16 kHz mono int16 do `whisper/live_server.py` (port 8001, proxy Vite `/whisper`).
  Bez webm i ffmpeg: surowe próbki trafiają prosto do faster-whisper.
- Serwer Whispera nie pisze do bazy sam: tekst idzie do `POST /ingest/transcript` (jedna ścieżka zapisu).
  Pierwszy fragment zakłada zgłoszenie, cisza i halucynacje (`ai/precleaner.py`) niczego nie tworzą.
- Etykiety i streszczenie liczy `ai.worker` (Ollama + basal-omni) w pauzach rozmowy, reguły i powiadomienia backend.
  Dashboard pokazuje zgłoszenie jako „czeka na ocenę AI”, dopóki worker go nie oceni.
- Tekst wpisany ręcznie i „Symuluj rozmowę” zostają jako zapas, gdy nie ma mikrofonu albo modeli.
- Uruchomienie na pokaz: `python start_demo.py --reset` (backend :8000, Whisper :8001, basal-serve :8002, worker,
  dashboard :5173; Ctrl+C zatrzymuje wszystko). Basal na 8002, bo basal-serve i backend domyślnie chcą 8000; worker
  dostaje `BASAL_URL`. Skrypt wypisuje stan każdej części z przyczyną błędu. Mikrofon działa tylko pod `localhost`.

## Demo workflow z dashboardu (branch feature/demo-workflow)
- **„Nowe zgłoszenie” = nagranie przez cały workflow w backendzie**: `POST /simulation/call` losuje plik z `data/audio`, Whisper
  (faster-whisper, `BHL_WHISPER_MODEL`, domyślnie small, CPU int8) oddaje segmenty na bieżąco jako fragmenty rozmowy, potem potok AI
  i `evaluate_with_rules` (geokoder, ETA, reguły, wolontariusze). Zadanie w wątku w tle, stan w `GET /simulation/jobs/{id}`.
- **Najpierw modele, bez cichego zastępstwa.** Przed startem backend sprawdza w Ollamie (`/api/tags`), czy jest `CLEANER_MODEL`
  (`ai/health.py`). Brak serwera albo modelu = HTTP 503 z komunikatem („Uruchom: ollama pull …”), Whisper nawet nie rusza.
  Gdy model zniknie w trakcie, zgłoszenie zostaje „czeka na ocenę AI”, a zadanie kończy się błędem z tym samym komunikatem.
- **Etykiety**: basal-omni, gdy ustawiony `BASAL_URL` (domyślny port basala 8000 koliduje z API). Bez basala ten sam LLM
  z wymuszonym JSON-em (`ai.basal.OllamaLabels` → `basal.classify._ollama`), jak przewiduje CLAUDE.md; pewność 0.5, więc reguły liczą
  zachowawczo, a operator widzi „do sprawdzenia”. Aktor zapisu mówi, skąd ocena: `ai:basal`, `ai:llm`, `keywords`; panel pokazuje to
  w nagłówkach (żaden skrypt ani heurystyka nie jest podpisana jako basal-omni).
- **Rozmowa wpisywana ręcznie** też idzie przez modele: dashboard zapisuje tylko fragmenty, a „Zakończ rozmowę” woła
  `POST /incidents/{id}/analyze` (wcześniej etykiety liczyła przeglądarka ze słów kluczowych). Sceny skryptowe A/B/C zostają jako
  jawna symulacja (aktor `symulator`, w panelu „skrypt demo, nie model”).
- **Plan B tylko jawnie**: `BHL_SIM_AI=fallback` → przy braku modelu `ai/fallback.py` (słowa kluczowe), aktor `keywords`, wszystkie
  pewności < 0.6. `BHL_SIM_AI=worker` → tylko Whisper, ocenę robi `ai.worker` (nie łączyć z trybem domyślnym).
- **Nagrania demo**: `data/scripts/make_demo_audio.py` czyta linie D:/Z: z `rozmowy_testowe.txt` systemowym TTS (Windows: Paulina,
  macOS: `say -v Zosia`). Prawdziwe nagrania zespołu o tych samych nazwach mają pierwszeństwo.
- **Rozmowa z wolontariuszem** (`POST /simulation/volunteer`): quiz to skrypt jednej z 4 gotowych person (backend nie prowadzi quizu SMS),
  pozycja = środek dzielnicy z odpowiedzi otwartej. Zadanie dostaje tylko wtedy, gdy przechodzi normalny filtr `repo.find_volunteers`
  (zasięg, umiejętności, wolny); inaczej kończy na rejestracji i mówi dlaczego. START, TAK i KONIEC idą przez prawdziwe `repo.handle_sms`.
- Wolontariusze z seeda mają gotowy profil z quizu (odpowiedzi, rejon, ograniczenia).
- `requirements.txt`: `uvicorn[standard]` (bez biblioteki websocket `/ws` zwraca 404). `vite.config.ts`: `BHL_API_URL` zmienia adres backendu.

## Agent w przebiegu zgłoszenia (2026-12-06)
- **Narzędzia agenta wołają API backendu** (`agent/api.py`, `BHL_API`, domyślnie `http://127.0.0.1:8000`, nagłówki `X-Role: agent`
  i `X-Token` z `BHL_AGENT_TOKEN`). Mocki usunięte; nazwy, argumenty i schematy narzędzi bez zmian. Zapis tylko przez wąskie endpointy
  (jedna ścieżka zapisu z dashboardem), błędy API wracają do modelu jako treść (np. „422 scenariusz nie przewiduje wolontariuszy”,
  409 przy nieaktualnej wersji z `current_version`). Liczniki jednostek z `GET /resources` (widok w bazie).
- **Odprawa po ocenie** (`backend/app/agent_hook.py`): po `evaluate_with_rules` (wywołanym w symulacji albo przez `POST /evaluate` z etykietami
  z workera, nie od operatora) agent dostaje `new_incident_event` i w wątku w tle sam wybiera narzędzia (limit 6 kroków). Dziennik:
  `agent_briefing_start`, `agent_tool` przy każdym wywołaniu, `agent_briefing` z odpowiedzią albo błędem. Panel zgłoszenia pokazuje
  „Odprawa agenta” i propozycje groźnych akcji.
- **Groźne akcje w odprawie zawsze odrzucone** (`deny_all`): agent może zaproponować wysłanie jednostek albo zamknięcie, ale decyduje
  operator przyciskiem w dashboardzie. Zgoda w Air (ACP `session/request_permission`) to osobny kanał.
- **Modele sprawdzane przed startem**: oprócz `CLEANER_MODEL` także `AGENT_MODEL` (domyślnie `Qwen-9B-uncensored:latest`, inny niż
  `qwen3:4b`). Brak = 503 z komunikatem „ollama pull … (albo ustaw AGENT_MODEL)”. `BHL_AGENT=0` wyłącza odprawy (testy backendu).
- **`start_demo.py`**: backend dostaje `BHL_SIM_AI=worker` (nagranie z dashboardu tylko transkrybuje, ocenia `ai.worker`, bez podwójnej
  oceny) i `BHL_API`. Worker bez basala działa z `--llm-labels` (etykiety z LLM, „do sprawdzenia”); bez etykiet nie ma reguł ani odprawy.
- **Ograniczenie**: w trybie z tokenami rola `agent` nie może podać `approved_by` (zgodnie z zasadą „zgoda człowieka”), więc
  `dispatch_units` / `close_incident` agenta przejdą przez API dopiero, gdy zgodę przekaże operator (token operatora) — do zrobienia przy ACP.
