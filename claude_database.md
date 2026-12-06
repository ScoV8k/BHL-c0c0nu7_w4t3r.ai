# Baza danych (SQLite)

Źródło prawdy: [backend/schema.sql](backend/schema.sql). Plik bazy: `data/app.db` (w .gitignore).
Model jest przebudowany pod dokument "Architektura systemu: lokalny AI do koordynacji zgłoszeń kryzysowych"
(6 grudnia). Zapis tylko przez API (`backend/app`), agent nie dostaje surowego SQL.
Słownictwo wartości (statusy, rodzaje, stany) jest takie samo jak w dashboardzie
(`origin/front`: `dashboard/src/data/incidents.ts`), więc nie trzeba niczego mapować.

## Szybki start (każdy u siebie)

```bash
pip install -r requirements.txt
python backend/seed.py --reset              # schemat + dane testowe, domyślnie seed 42 (powtarzalne)
python -m pytest backend -q                 # testy (każdy ma własną bazę w katalogu tymczasowym)
uvicorn backend.app.main:app --reload       # API, dokumentacja interaktywna: /docs
```

Po każdej zmianie schematu: `python backend/seed.py --reset`. `CREATE TABLE IF NOT EXISTS` nie migruje,
więc `db.init()` odmawia pracy na bazie ze starą wersją (`PRAGMA user_version`) i podaje tę komendę.

## Model: 6 tabel z dokumentacji i skrzynka SMS

```
incidents ──< transcript_chunks         units (incident_id -> incidents)
    │
    └──< assignments >── volunteers     audit_log (kto, co, kiedy, dlaczego)
    sms (skrzynka symulatora: telefony obywateli i wolontariuszy)
```

**Zgłoszenie = jeden incydent** (jedna rozmowa 112 albo jeden SMS obywatela). Dokument nie ma osobnych tabel
`calls`, `reports`, `classifications`, `approvals`, `procedures`, więc je usunąłem. Scalanie zgłoszeń to pierwsza
rzecz z listy "co wyciąć, gdy zabraknie czasu", więc nie ma na nie miejsca w schemacie.

| Tabela | Rola | Najważniejsze kolumny |
|---|---|---|
| `incidents` | zgłoszenie | `status`, `source` (call/sms), `summary`, `address`, `lat/lon`, `victims`, **`fields`** (JSON), **`labels`** (JSON), **`evaluation`** (JSON), `suggestions` (JSON), `volunteers_needed`, `volunteers_paused`, `units_approved`, `cancel_reason`, **`version`**, `priority_rank` (kolumna generowana) |
| `transcript_chunks` | fragmenty Whispera | `incident_id`, `seq` (UNIQUE razem), `text` |
| `units` | jednostki służb | `callsign`, `type`, `status`, `lat/lon`, `free_at` (wolna_od), `incident_id` |
| `volunteers` | wolontariusze | `phone` (UNIQUE), `profile` (JSON), `labels` (JSON, umiejętności), `status`, `lat/lon`, `max_distance_km`, `trust_level`, `consent_at` |
| `assignments` | wolontariusz <-> zgłoszenie | `status` (8 stanów), `score`, `distance_km`, czasy: `proposed_at`, `notified_at`, `answered_at`, `started_at`, `finished_at` |
| `audit_log` | dziennik | `actor`, `action`, `args`, `result`, `reason` |
| `sms` | skrzynka symulatora (7. tabela) | `direction`, `channel` (wolontariusz/obywatel), `phone`, `body`, `volunteer_id`, `incident_id` |

Widok `unit_counts` (typ x status): liczniki jednostek liczy baza, nie model.

### Pola edytowalne: `incidents.fields`

Dokument: "każde edytowalne pole ma cztery części: wartość, źródło, czas, autora". To jedna kolumna JSON:

```json
{"priority": {"value": "P1", "source": "ai",       "at": "2026-12-06 09:12:03", "author": "ai"},
 "kind":     {"value": "medical", "source": "operator", "at": "...", "author": "operator:ala"},
 "scenario": {"value": 2, "source": "ai", "at": "...", "author": "ai"},
 "units_needed": {"value": 1, "source": "ai", "at": "...", "author": "ai"}}
```

Pola: `priority` (P1..P4), `kind` (event_type), `scenario` (1..4), `units_needed`. Zwykłe pola
(`address`, `lat`, `lon`, `short`, `victims`, `volunteers_needed`) są osobnymi kolumnami; ich zmiany śledzi `audit_log`.
`address` i `victims` zostają kolumnami, ale ich źródło trzyma `fields.address` / `fields.victims` (ten sam kształt
`{value, source, at, author}`). AI nadpisuje wartość tylko wtedy, gdy poprzednią wpisało AI; gdy ustawił ją operator
(albo źródło jest nieznane), AI dopisuje wyłącznie sugestię. Schemat bazy się nie zmienia.
`priority_rank` to generowana kolumna z `fields` (do sortowania i indeksu bez parsowania JSON).

### Etykiety, wynik silnika, notatki

- `labels`: wyjście basal-omni `{oś: {value, confidence, review}}`. `review = true`, gdy pewność < 0,6
  (znacznik "do sprawdzenia"). Etykieta poprawiona przez operatora ma `source: "operator"`.
- `evaluation`: wynik silnika reguł `{reasons: [], gap: {unit, eta_min, window_min} | null, skills_required: []}`.
- `suggestions`: gdy AI chce zmienić pole operatora albo obniżyć priorytet, nie zmienia go,
  tylko dopisuje notatkę `{field, value, note, at}`. W ten sposób trafiają tu też alarmy PROBLEM od wolontariusza.

## Słowniki

| Co | Wartości |
|---|---|
| Status zgłoszenia | `nowe`, `ocenione`, `przydzielone`, `w_toku`, `zakonczone`, `anulowane` |
| Priorytet | `P1` zagrożenie życia, `P2` pilne, `P3` normalne, `P4` niskie |
| Rodzaj (`kind`) | `medical`, `accident`, `fire`, `missing_person`, `aftermath_of_natural_disaster`, `daily_help`, `other` |
| Scenariusz | `1` tylko wolontariusze, `2` most do przyjazdu służb, `3` wielu wolontariuszy, `4` tylko służby |
| Osie etykiet | z klasyfikatora: `event_type`, `life_danger`, `critical_time`, `injured_people`, `safe_for_volunteers`, `hands_demand`; dodatkowe: `critical_condition`, `trapped`, `escalating`, `vulnerable_people`, `extra_hazard`, `access_blocked`, `address_uncertain`, `equipment_needed` (źródło: `backend/config/labels.yaml`) |
| Jednostka | typ: `karetka`, `straz`, `policja`; status: `wolna`, `wyslana`, `na_miejscu`, `powrot`, `niedostepna` |
| Wolontariusz | `oczekuje` -> `aktywny` (po zgodzie i pozycji) lub `nieaktywny` (STOP) |
| Przydział (8) | `proponowany`, `powiadomiony`, `zgoda`, `odmowa`, `brak_odpowiedzi`, `w_toku`, `zakonczony`, `przerwany` |
| Umiejętności | `first_aid`, `car`, `search`, `cleanup`, `care`, `carrying`, `transport` |

SMS od wolontariusza: `START` (profil `oczekuje`), `TAK`, `NIE`, `KONIEC`, `PROBLEM`, `STOP`. Numer spoza bazy
nic nie zmienia (poza `START`), a kanał wolontariuszy nigdy nie tworzy zgłoszeń. Brak odpowiedzi w 3 minuty
(`ANSWER_TTL_MIN`) przechodzi do kolejnego kandydata (`POST /assignments/expire` wołane cyklicznie).

## Reguły wymuszane w `repo.py`

Zasada: model proponuje, kod pilnuje. Testy każdej z nich są w `backend/tests/test_repo.py`.

- AI nie nadpisuje pola z `source = operator` (zostaje notatka). Priorytet z AI tylko rośnie, spadać może z ręki operatora.
- Edycja z nieaktualną `wersja` jest odrzucana (API: 409).
- Wysłanie jednostek (`dispatch_units`, `edit_dispatch`) i zamknięcie zgłoszenia obsługiwanego przez służby
  (jednostki, scenariusz 2 lub 4) wymagają `approved_by`: zgoda człowieka z dashboardu albo z ACP
  (`session/request_permission`). Bez niej API zwraca 403. Tabeli zgód nie ma, zgoda jest w `audit_log` (`approved_by`).
- Wolontariusze tylko w scenariuszach 1-3, nie gdy operator wstrzymał (`volunteers_paused`), tylko aktywni i ze zgodą.
- KONIEC zamyka zgłoszenie tylko w scenariuszu 1 lub 3, gdy wszystkie przydziały są domknięte. W scenariuszu 2 zostaje
  notatka dla operatora.
- Dobór wolontariuszy bez modelu: filtr twardy w bazie (aktywny, dostępny, zgoda, w zasięgu `max_distance_km`, ma
  wymagane umiejętności, nie ma innego zadania), potem ranking `0,5 bliskość + 0,3 umiejętności + 0,2 zaufanie`.
- Po obsadzeniu zadania reszta powiadomionych dostaje SMS o anulowaniu (`przerwany`).
- Anulowanie wymaga powodu i niczego nie usuwa. Zgłoszenia ani transkrypcji nie da się skasować przez API.

## Dane dla LLM czyszczącego

Rozmowa jest transkrybowana w całości po zakończeniu (decyzja zespołu), więc LLM dostaje jeden tekst, nie strumień.
Wejście daje `repo.get_llm_input(incident_id)` albo `GET /incidents/{id}/llm_input`:

```json
{"incident_id": 14, "source": "call", "chunks": 6,
 "transcript": "Dzień dobry, mam zalaną piwnicę. Wał Miedzeszyński czterdzieści pięć. Mieszkam sam, mam siedemdziesiąt dwa lata."}
```

- `transcript` to fragmenty Whispera posklejane po `seq` spacją, bez żadnej obróbki (adresy i liczby słownie, tak jak
  mówione). Oczyszczanie z szumu i skracanie to zadanie LLM-a; w bazie zostaje tekst surowy, żeby audyt miał oryginał.
- Rozmowa 2-minutowa to ok. 250-300 słów, czyli ok. 600-900 tokenów. Mieści się w kontekście każdego modelu, więc nie
  trzeba jej dzielić. W prompcie wystarczy `transcript` oraz `source` (SMS bywa krótki i bez dialogu).

Oczekiwane wyjście LLM-a (wymuszony JSON, to samo co w kontrakcie A -> C):

```json
{"summary": "Mężczyzna ok. 70 lat sam w domu, zalana piwnica z piecem i skrzynką prądu.",
 "fields": {"address": "Wał Miedzeszyński 45", "victims": "1"}}
```

- `summary`: 1-3 zdania, jedno pole tekstowe w `incidents.summary`.
- `fields.address`: tekst z cyframi, nie słownie ("czterdzieści pięć" -> "45"). `fields.victims`: `"0"` (brak poszkodowanych),
  `"1"`, `"2-5"`, `"6+"` albo `null`, gdy nie wiadomo (brak danych nigdy nie obniża priorytetu).
- LLM nie ustala priorytetu ani scenariusza. Robi to silnik reguł.

Dalej potok zapisuje wszystko jednym wywołaniem `POST /incidents/{id}/evaluate`:
`summary` i `fields` (LLM czyszczący), `labels` (basal-omni, dostaje `summary` i `fields`, nie surowy tekst),
`result` (silnik reguł). Adres z LLM-a trafia do kolumny tylko wtedy, gdy jest pusta; inny niż w zgłoszeniu
zostaje notatką w `suggestions`.

## Kontrakty API (zgodne z dokumentacją)

| Endpoint | Kto | Co |
|---|---|---|
| `POST /ingest/transcript` | potok AI | nowy fragment (`{text, incident_id?, seq?, source, reporter_phone?, audio_path?}`); bez `incident_id` zakłada zgłoszenie |
| `GET /incidents/{id}/llm_input` | potok AI | wejście LLM czyszczącego |
| `POST /incidents/{id}/evaluate` | potok AI | `{summary, fields, labels, result?}`. Bez `result` backend sam liczy ETA i reguły i (scenariusze 1-3) powiadamia wolontariuszy; odpowiedź ma wtedy `rules` i `notified` |
| `POST /incidents/{id}/reevaluate` | agent, dashboard | przelicza reguły na zapisanych etykietach (po zmianie floty, adresu lub etykiety) |
| `POST /simulation/load` | dashboard (operator) | `{action: increase\|reset, type, busy_min}`: przycisk "zwiększ obciążenie" (scena C) |
| `GET /incidents`, `GET /incidents/{id}` | dashboard, agent | odczyt (pola JSON już rozpakowane) |
| `PATCH /incidents/{id}` | dashboard, agent | `{pole, wartosc, zrodlo, wersja, author}`; pole: edytowalne, zwykłe albo `labels.<oś>` |
| `POST /incidents/{id}/cancel`, `/close`, `/dispatch` | operator, agent | anulowanie z powodem; zamknięcie i wysyłka ze zgodą (`approved_by`) |
| `POST /incidents/{id}/volunteers/notify`, `/volunteers/pause` | agent, operator | SMS do wskazanych albo dobranych; wstrzymanie |
| `GET /resources`, `PATCH /units/{id}` | dashboard, agent | flota i liczniki; edycja jednostki |
| `GET /volunteers`, `/volunteers/find`, `PATCH /volunteers/{id}`, `/consent`, `/activate` | agent | zestaw wolontariuszy |
| `POST /sms/inbound` | symulator | `{od, tekst, kanal: wolontariusz\|obywatel}`; `GET /sms` skrzynka |
| `POST /assignments/expire`, `/assignments/{id}/start` | cron, symulacja | timeout 3 min; `zgoda` -> `w_toku` |
| `GET /audit`, `POST /audit` | dashboard, agent | dziennik; agent dopisuje wywołania narzędzi tylko do odczytu |
| `WebSocket /ws` | dashboard | zdarzenia na żywo = nowe wpisy `audit_log`. Z tokenami: pierwsza wiadomość `{role, token, operator}` (nie w adresie) |

Błędy: 404 brak obiektu, 422 złamana reguła, 403 brak zgody człowieka, 409 nieaktualna wersja.

## Dane testowe

`python backend/seed.py --reset` tworzy (Warszawa, powódź): 14 jednostek (5 karetek, 5 straży, 4 policji, jedna
karetka niedostępna), 12 aktywnych wolontariuszy ze zgodą i 12 zgłoszeń: zestaw z nagrań testowych
([data/scripts/rozmowy_testowe.txt](data/scripts/rozmowy_testowe.txt)), trzy sceny demo (sprzątanie, zasłabnięcie przy
wolnych karetkach, zasłabnięcie z luką w pomocy), jedno anulowane (duplikat), jedno `nowe` bez oceny, przydziały
w różnych stanach, wysłana karetka. Dane powstają przez te same funkcje `repo` co API, więc spełniają wszystkie reguły.
Centrum miasta to stała `CENTER` w [backend/seed.py](backend/seed.py).

Transkrypcja nagrania do bazy: `python whisper/transcribe_to_db.py "data/audio/<plik>.m4a"` tworzy zgłoszenie `nowe`
z fragmentami. Dalej LLM czyszczący czyta `get_llm_input`.

## Testy

`python -m pytest backend -q`: `test_schema_and_seed.py` pilnuje kontraktu schematu i seeda, `test_repo.py` zapytań
i reguł (pola ze źródłem, wersja, zgody, scenariusze, cykl SMS, dobór), `test_api.py` kontraktów HTTP i WebSocket.
Nowa funkcja: dodaj ją do `repo.py` (z `audit(...)` przy zapisie), endpoint do `main.py`, test do `test_repo.py`.

## Odstępstwa i decyzje do potwierdzenia

1. **Siódma tabela `sms`.** Dokument mówi o sześciu, ale symulator SMS musi gdzieś pokazać telefony obywateli
   i wolontariuszy. Alternatywa: czytać to z `audit_log`. Jedna tabela mniej, ale gorzej się filtruje.
2. **`scenario` jako liczba 1-4** (tak jak w dashboardzie), a przykład kontraktu w dokumentacji ma
   `"most_do_sluzb"`. Do ujednolicenia z C, bo silnik reguł zwróci jedno z dwóch.
3. **Etykiety "przeliczane przy każdym fragmencie"** (dokument) kontra decyzja "decyzje dopiero po całej rozmowie".
   Schemat obsługuje oba warianty, a `evaluate` można wołać wielokrotnie.
4. **`EXTRA_CANDIDATES = 0`.** Dokument: powiadomić o 1-2 osoby więcej, niż trzeba; wstrzymane Twoim commitem
   `686a4b5` (overbooking). Jedna stała w `repo.py`.
5. **Zgoda człowieka bez tabeli `approvals`.** `approved_by` podaje warstwa wywołująca (dashboard albo ACP po
   `session/request_permission`); baza tylko zapisuje to w `audit_log`. Nie zabezpiecza to przed agentem, który
   wymyśli `approved_by`, więc wymuszenie musi być w warstwie ACP (B).
6. **`W TOKU` nie ma komendy SMS** w dokumencie. Przejście `zgoda` -> `w_toku` robi `POST /assignments/{id}/start`
   (symulacja albo operator); KONIEC działa też bez tego kroku. Komendy `JESTEM` i `POMOC` z pierwszej dokumentacji
   zostały zastąpione przez `PROBLEM`.
7. **Reguły YAML, okna krytyczne i ETA** nie są w bazie (`backend/config/rules.yaml`). Liczy je `backend/app/rules.py`, a `repo.run_rules` podaje mu etykiety i ETA z tabeli `units`/`volunteers`. ETA to symulacja.
8. **Poszkodowani:** kolumna `victims` ma wartości `0`, `1`, `2-5`, `6+` (ASCII; `0` = brak poszkodowanych, `NULL` = nie wiadomo), a etykieta `injured_people` ma te same wartości (ASCII, jak w klasyfikatorze).
