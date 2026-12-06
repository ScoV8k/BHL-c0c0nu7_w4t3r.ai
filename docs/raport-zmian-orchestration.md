# Raport zmian: orkiestracja (branch `orchestration`)

Baza: `main` (`410ce01`). Testy: 236 przechodzi (było 193, doszło 43 testy).
Zakres: findingi F1, F2, F3, F6, F7, F8. Poza zakresem: F4 i F5 (powód na dole).

## Co działa teraz (przed zmianą nic z tego nie działało)
Rozmowa lub SMS po przejściu przez potok AI kończy się gotowym wynikiem bez udziału agenta i bez liczenia po stronie klienta:

```
POST /incidents/{id}/evaluate  {summary, fields: {address}, labels}      <- bez "result"
   -> adres -> pozycja (geokoder)
   -> ETA służb i wolontariusza (symulacja)
   -> silnik reguł: priorytet, scenariusz, luka w pomocy
   -> scenariusze 1-3: SMS do wolontariuszy (chyba że operator wstrzymał)
   <- {rules, notified, version}
```

Sceny demo przechodzą end-to-end przez HTTP (testy w `test_orchestration.py`):

| Scena | Wynik |
|---|---|
| A. Sprzątanie po powodzi (Solec 18) | scenariusz 1, 1 wolontariusz dostaje SMS sam, `TAK` -> `KONIEC` zamyka zgłoszenie |
| B. Zasłabnięcie, wolne karetki (Długa 12) | P1, ETA służb < okno 10 min, luka ujemna, scenariusz 4, brak SMS-ów do wolontariuszy |
| C. To samo po "zwiększ obciążenie" | luka dodatnia (ETA > 25 min, okno 10 min), scenariusz 2, SMS do wolontariusza z `first_aid` (bez ostrzeżenia o wodzie) |

## Zmiany

### F1. Orkiestracja (`repo.py`, `main.py`)
- `repo.evaluate_with_rules`: zapisuje streszczenie, pola i etykiety, potem liczy reguły. Używa etykiet **zapisanych** w zgłoszeniu,
  więc kolejne fragmenty rozmowy dokładają osie (etykiety operatora mają pewność 1.0).
- `repo.run_rules`: liczy ETA, woła `rules.evaluate`, zapisuje wynik. Priorytet nie spada, pola operatora zostają (AI dopisuje sugestię).
- `POST /incidents/{id}/evaluate` bez `result`, ale z etykietami, idzie tą ścieżką. Z `result` działa jak dotąd (kompatybilność).
- Nowe: `POST /incidents/{id}/reevaluate` (po zmianie floty, adresu albo etykiety).
- `evaluation` w zgłoszeniu ma teraz też `eta` (jednostka, czas oczekiwania, wolontariusz), `units_by_type`, `review`, `points`.
  Operator widzi z tego np. "karetka KAR-2 za 28 min, okno 10 min".
- ETA służb: czas do zwolnienia jednostki (`free_at`; bez niego 30 min z `rules.yaml`) + odległość / prędkość z mnożnikami (zalane drogi).
  Typ jednostki wg rodzaju zdarzenia (`eta_symulacja` w `rules.yaml`). Jednostki niedostępne są pomijane.
- ETA wolontariusza liczy też tych, którzy już dostali to zadanie (`find_volunteers(eta_for=...)`). Bez tego ponowna ocena
  zmieniała scenariusz 2 na 4 po powiadomieniu wolontariusza.
- Silnik: nowe `service_unit_type`, `required_skills` (umiejętności niezależnie od scenariusza, potrzebne do ETA wolontariusza).

### F2. Geokodowanie (`geocode.py`, `config/geocode.yaml`)
- Słownik 15 adresów, 12 ulic i 3 miejsc, w tym wszystkie adresy z seedu i skryptu nagrań. Ignoruje wielkość liter, polskie znaki,
  "ul.", część po przecinku, sufiks `12a` i `114/116`. Kolejność: adres -> środek ulicy -> miejsce.
- Wywoływany po zapisie adresu (przez AI i przez operatora) i przy tworzeniu zgłoszenia. **Współrzędne są przybliżone** (dane demo).
- Pozycji ustawionej przez operatora nie nadpisuje. Nieznany adres = brak pozycji i wprost napisane w uzasadnieniu, bez błędu 422.

### F3. Automatyczne powiadamianie
- Po ocenie scenariuszy 1-3 `run_rules` woła `fill_incident` (idempotentnie: ponowna ocena nikogo nie powiadamia drugi raz).
  Wstrzymanie przez operatora i blokady bezpieczeństwa (prąd, gaz, niepewny adres, odcięci) działają jak wcześniej.

### F6. "Zwiększ obciążenie" (`POST /simulation/load`, tylko operator)
- `{action: increase|reset, type, busy_min}`. `increase` zajmuje wolne jednostki typu na zadany czas (status `wyslana`, bez zgłoszenia,
  z `free_at`). `reset` zwalnia wyłącznie takie sztucznie zajęte. Prawdziwe wysyłki są nietknięte. Wpis w audycie `set_load`.

### F7. Częściowa obsada (`handle_sms`, `fill_incident`)
- Pierwsze `TAK` ustawia zgłoszenie jako `przydzielone` (wcześniej zostawało `ocenione` do pełnej obsady).
- `KONIEC` zamyka scenariusz 1 i 3 dopiero, gdy zakończyło tylu wolontariuszy, ilu trzeba. Gdy brakuje: system szuka kolejnych,
  a gdy ich nie ma, zostawia sugestię dla operatora ("Zakończyło 1 z 2 wolontariuszy...").
- `fill_incident` liczy zakończonych do obsady, więc nie dobiera nadmiarowych kandydatów.
- **Skutek uboczny naprawiony po drodze:** silnik zawsze brał 2 wolontariuszy dla scenariuszy 1 i 2, a dokumentacja mówi 1-2.
  Teraz `rules.yaml` ma `[1, 2]`: 1, przy 2-5 poszkodowanych 2, przy 6+ maksimum. Bez tego scena A nie zamykałaby się jednym `KONIEC`.

### F8. Token WebSocketu w logach
- `/ws` nie przyjmuje już `?token=` w adresie. Z tokenami: pierwsza wiadomość `{"role", "token", "operator"}` (limit 5 s,
  zamknięcie kodem 4401 przy błędzie). W trybie deweloperskim bez zmian. **Zmiana łamiąca** dla klientów używających adresu.

## Testy (`test_orchestration.py`, `test_rules.py`, `test_auth.py`)
43 nowe: geokoder, sceny A/B/C end-to-end, idempotencja, stałość scenariusza 2, priorytet nie spada i pola operatora, akumulacja etykiet,
blokady, nieznany adres, obciążenie (walidacja, tylko operator, audyt), częściowa obsada, WebSocket.
Sprawdzenie mutacyjne: wyłączenie auto-powiadomień, `eta_for`, geokodowania i warunku obsady wywala testy (6, 1, 10 i 2 testy).

## Czego NIE zrobiłem i dlaczego
- **F4 (agent ACP, potok AI):** `origin/main-agent` i `origin/feature/llm-cleaner` są oparte na starym `main` i usuwają ok. 2000 linii
  z obecnego (diff względem `main`), więc to nie jest zwykły merge. Wymaga osobnego przeglądu i decyzji osób B i A.
- **F5 (dashboard):** osoba D. Backend ma teraz wszystko, czego dashboard potrzebuje (`/evaluate` z wynikiem, `/simulation/load`, `/reevaluate`).
  Dashboard ma własne polskie nazwy etykiet i kopię reguł w TS do usunięcia.
- **Ponowna ocena po ręcznej zmianie etykiety** przez operatora: działa przez `POST /reevaluate`, ale nie ma automatycznego wywołania.
- **Gdy scenariusz zmieni się na 4** po powiadomieniu wolontariuszy, system ich nie wycofuje (decyzja dla operatora).
- **Otwarta decyzja R3** (zgoda ACP przy tokenach) bez zmian.

## Poprawki O1–O5 (po przeglądzie orchestration)

| # | Zmiana | Gdzie |
|---|---|---|
| O1 | Nowy adres nieznany geokoderowi kasuje starą pozycję z geokodera (lat/lon = null, audyt `geocode_incident`). Pozycja operatora zostaje. Uzasadnienie mówi "brak pozycji". | `repo._geocode_incident` |
| O2 | `dispatch` przyjmuje jednostkę zajętą tylko w symulacji obciążenia (`wyslana`, `incident_id` NULL) jako kolejkę. Jednostka naprawdę przypisana do innego zgłoszenia nadal daje 422. Zgoda człowieka nadal wymagana (403 bez niej). | `repo.dispatch_units` |
| O3 | Słownik: adresy z `data/eval` (Wał Miedzeszyński 401, Puławska 300, Grochowska 214 i 120, Jerozolimskie 54, Marszałkowska 14), sekcja `ranges` (interpolacja numeru między znanymi punktami ulicy, precyzja `interpolated`), prefiks "Aleje". | `geocode.py`, `geocode.yaml` |
| O4 | Precyzja pozycji w `fields.position_precision` i `eta.position_precision`. Dla `street`, `interpolated`, `place` uzasadnienie dodaje "pozycja przybliżona: ETA orientacyjne". | `repo.run_rules` |
| O5 | Gdy jest luka w pomocy, a scenariusz 2 nie wchodzi, uzasadnienie podaje powód: brak wolnego wolontariusza albo wolontariusz wolniejszy od służb. | `rules.evaluate` |

Współrzędne nowych adresów są przybliżone (dane demo). **Do uzgodnienia w zespole:** osoby A i C muszą użyć w scenach tych samych adresów ze słownika (np. "Długa 12"), inaczej ETA wyjdzie z środka ulicy. Testy: 257 zielonych (21 nowych w `test_orchestration.py`), mutacje (wyłączenie kolejki, czyszczenia pozycji, powodu O5) są wykrywane.
