# Baza danych (SQLite)

Źródło prawdy: [backend/schema.sql](backend/schema.sql). Plik bazy: `data/app.db` (w .gitignore).
Zapis tylko przez API (`backend/app`), agent nie dostaje surowego SQL. Ten dokument opisuje model
i uzasadnia zmiany względem pierwszej wersji schematu.

## Model w skrócie

```
calls ──< transcript_chunks
  │
  └──< reports >── classifications (10 pytań basal-omni)
         │  (źródło: call | sms)
         ▼
      incidents ──< assignments >── volunteers ──< sms
         │   └──── units
         └──< approvals          audit_log, procedures (osobno)
```

Kluczowe rozróżnienie z dokumentacji: **zgłoszenie (report)** to jedno wejście od obywatela,
**incydent (incident)** to centralny rekord zdarzenia. Wiele zgłoszeń może wskazywać jeden incydent
(deduplikacja). Scalenie jest odwracalne: wystarczy ustawić `reports.incident_id = NULL`.

## Tabele

| Tabela | Rola | Najważniejsze kolumny |
|---|---|---|
| `calls` | rozmowa 112 | `caller_phone`, `audio_path`, `started_at/ended_at` |
| `transcript_chunks` | fragmenty Whispera | `call_id`, `seq` (UNIQUE razem), `text` |
| `reports` | zgłoszenie z rozmowy lub SMS | `source`, `raw_text`, `summary`, `address`, `lat/lon`, `geo_confidence`, `hazard`, `victims`, `incident_id`, `merge_confidence`, `merged_by` |
| `classifications` | odpowiedzi basal-omni | `q1..q10` (prawdopodobieństwa 0..1 i enumy), `missing_fields` (JSON -> sugerowane pytania) |
| `incidents` | rekord zdarzenia | `priority` 1-4, `priority_reason`, `handling_option` 1/2/3, `volunteers_needed`, `status`, `merged_into` |
| `units` | jednostki służb | `callsign`, `type`, `status`, `lat/lon`, `incident_id` |
| `volunteers` | wolontariusze | `phone` (UNIQUE), `profile`, `skills` (JSON), `lat/lon`, `available`, `consent`, `status` |
| `assignments` | wolontariusz <-> incydent | `state` (7 stanów), `wave`, `replaces_id`, `expires_at` |
| `sms` | symulator SMS | `direction`, `channel` (citizen/volunteer), `command`, `volunteer_id` |
| `approvals` | kolejka zgód człowieka | `action`, `payload`, `status`, `decided_by` |
| `procedures` | zatwierdzone instrukcje (RAG) | `hazard`, `audience`, `body`, `approved`, `source` |
| `audit_log` | dziennik wywołań narzędzi | `actor`, `tool`, `args`, `result`, `ok` |

Widoki (liczy baza, nie model): `unit_counts` (typ x status), `incident_assignment_counts`
(ile potwierdzonych, w trakcie, zakończonych, niepotwierdzonych, eskalacji na incydent).

## Słowniki

- **Priorytet:** 1 = zagrożenie życia teraz (opcja 1), 2 = życie/zdrowie w ciągu godzin (opcja 2),
  3 = mienie/warunki bytowe (opcja 3), 4 = prośba o informację (opcja 3).
- **Status incydentu:** `new`, `analysis`, `assigned`, `in_progress`, `done` (Nowe, W analizie,
  Przydzielone, W trakcie realizacji, Zakończone z dokumentacji).
- **Stan przydziału (7):** `sent` -TAK-> `confirmed` -JESTEM-> `in_progress` -KONIEC-> `done`;
  `unconfirmed` (NIE lub brak odpowiedzi w 10 min) -> `replaced`; `escalated` (POMOC).
- **Komendy SMS:** START, TAK, NIE, JESTEM, KONIEC, POMOC, STOP. Numer spoza `volunteers` nic nie zmienia.
- **hazard:** `water, fire_smoke, gas, electric, collapse, medical, supplies, property, info`.

## Co poprawiłem względem pierwszego schematu

1. **Dodany `reports`.** Stary schemat miał `incidents.call_id`, czyli incydent = jedna rozmowa. Dokumentacja
   wymaga deduplikacji (30 zgłoszeń -> kilka incydentów) i zgłoszeń z SMS, więc zgłoszenie i incydent
   muszą być osobnymi bytami. `merged_by` i `merge_confidence` obsługują "scala sam przy wysokiej pewności,
   człowiek przy niskiej" oraz cofanie scaleń.
2. **Dodany `classifications`.** 10 pytań z dokumentacji jako kolumny, nie JSON, bo reguły priorytetu
   (zwykły kod, działa też bez modelu) filtrują po nich w SQL. `missing_fields` zasila AI Operator Assistant;
   brak danych nigdy nie obniża priorytetu.
3. **`incidents`:** statusy z dokumentacji zamiast `pending_approval/dispatched/volunteer` (to nie były stany
   incydentu, tylko akcje). Zgoda człowieka jest teraz w `approvals`. Dodane `handling_option`,
   `priority_reason` (AI Act), `volunteers_needed`, `merged_into`, `updated_at/closed_at`.
4. **Dodany `assignments`.** Maszyna stanów wolontariusza (7 stanów, fale, timeout 10 min, zastępstwa)
   nie mieści się w `volunteers.available`. Jedna para (incydent, wolontariusz) = jeden wiersz.
5. **`volunteers`:** `profile` (tekst z ankiety do profilowania przez agenta), `skills` jako JSON,
   `consent` (RODO), `status` (obsługa START/STOP).
6. **`sms`:** `channel` rozdziela obywateli od wolontariuszy (kanał wolontariuszy nigdy nie tworzy zgłoszeń),
   `command`, powiązanie z `assignments`.
7. **`units`:** `callsign`, CHECK na typ i status; incydent przypisany bezpośrednio, licznik z widoku.
8. **Dodane `approvals` i `procedures`** (zgody człowieka z `session/request_permission`; zatwierdzone
   procedury do instrukcji SMS i RAG). `audit_log` dostał `ok` i wymagane `actor`/`tool`.
9. Klucze obce włączone (`PRAGMA foreign_keys`), CHECK-i na enumach, `UNIQUE(call_id, seq)`, indeksy.

## Rozbieżności w dokumentacji (do decyzji zespołu)

- **Nadprzydział:** workflow mówi "losowo X*4 i wybranie najlepszych X", reguły mówią "X x 1,5 falami".
  Schemat wspiera falę (`wave`) i `expires_at`, więc oba warianty zadziałają. Proponuję x1,5 (prostsze).
- **Wysłanie wolontariuszy:** tabela "kto decyduje" nie wymaga człowieka, ale scenariusz MVP ma
  "zatwierdzenie przez koordynatora -> SMS", a CLAUDE.md wymaga zgody przy akcjach groźnych. Przyjąłem zgodę
  (`approvals.action = 'send_volunteers'`); dla P3/P4 z wysoką pewnością można ją pomijać regułą w kodzie.
- **Zamknięcie incydentu:** wolontariusz zamyka tylko sprawy opcji 3; reguła do wymuszenia w API
  (opcja 1 i 2 -> tylko człowiek), nie w schemacie.
- **Wykrywanie niespójności** (czerwone w dokumentacji): `geo_confidence` i sprzeczne adresy w jednym
  incydencie wystarczą do prostego wykrywania bez dodatkowych tabel.

## Szybki start (każdy u siebie)

`data/app.db` nie jest w gitie, więc każdy generuje własną bazę jedną komendą z głównego katalogu repo:

```bash
pip install -r requirements.txt
python backend/seed.py --reset
```

Gotowe: `data/app.db` ma schemat i dane testowe (Warszawa, powódź). Domyślny `--seed 42` daje u wszystkich
te same dane, więc wyniki testów da się porównywać. Samą pustą bazę utworzysz przez `python backend/app/db.py`.

## Dane testowe

```bash
python backend/seed.py --reset          # czyści data/app.db i wypełnia
python backend/seed.py --reset --seed 7 # inny losowy zestaw (domyślnie 42, powtarzalny)
```

Generuje scenariusz powodzi: 14 jednostek, 12 wolontariuszy (aktywni, ze zgodą, różne umiejętności),
8 incydentów, ok. 28 zgłoszeń (duplikaty w promieniu ok. 300 m, co czwarte ze sprzeczną lokalizacją),
`classifications`, przydziały w różnych stanach, jedna zgoda `pending` i jedna procedura.
Centrum miasta to stała `CENTER` w [backend/seed.py](backend/seed.py) (Warszawa; zmień, jeśli zmienicie miasto z OSM).

Szybkie sprawdzenie:

```bash
sqlite3 data/app.db "SELECT * FROM unit_counts;"
sqlite3 data/app.db "SELECT id,priority,handling_option,status,title FROM incidents ORDER BY priority;"
```

Do większych testów: zwiększ pętle w `seed.py`, albo wygeneruj zgłoszenia modelem (prompt: "napisz 30
krótkich zgłoszeń na 112 o powodzi, część duplikatów, część ze sprzecznym adresem") i wrzuć je przez API
`POST /calls/{id}/chunks` jak prawdziwą transkrypcję. Do testów deduplikacji i priorytetu wystarczy seed.
Uwaga: dane są syntetyczne, numery `+48500...` to fikcyjne numery testowe.

## Warstwa zapytań i testy

- [backend/app/repo.py](backend/app/repo.py): wąskie funkcje odczytu i zapisu (zgłoszenia, incydenty, jednostki,
  wolontariusze, przydziały, SMS, zgody, audyt). Reguły z CLAUDE.md są w kodzie: podniesienie priorytetu od razu,
  obniżenie, wysyłka jednostek/wolontariuszy, wybór opcji i zamknięcie ze służbami tylko przez `approvals`
  (`decide_approval` woła człowiek). Każdy zapis trafia do `audit_log`.
- [backend/app/main.py](backend/app/main.py): endpointy HTTP nad `repo.py`. Dokumentacja interaktywna: `/docs`.
  Start: `uvicorn backend.app.main:app --reload`.
- Testy: `python -m pytest backend -q`. Każdy test dostaje własną bazę w katalogu tymczasowym (nie rusza `data/app.db`).
  `test_schema_and_seed.py` pilnuje kontraktu schematu i seeda, `test_repo.py` zapytań i reguł, `test_api.py` przebiegu przez HTTP.
  Zmieniasz schemat lub funkcję: odpal testy, a czerwony test pokaże, co się rozjechało.
- Nowa funkcja: dodaj ją do `repo.py` (z `audit(...)` przy zapisie), endpoint do `main.py`, test do `test_repo.py`.
