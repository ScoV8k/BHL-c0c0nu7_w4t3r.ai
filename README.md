# Architektura systemu: lokalny AI do koordynacji zgłoszeń kryzysowych

Dec 6, 2026 · BHL 2026, zespół 4-osobowy

## Cel i założenia

System zamienia rozmowę na 112 w zgłoszenie z priorytetem i wskazuje, czy pomogą służby, wolontariusze, czy jedni i drudzy. Działa lokalnie, bez internetu.

Zasada naczelna: **AI proponuje, reguły rozstrzygają, człowiek zatwierdza.**

- Model nie ustala priorytetu. Robi to tabela reguł, którą biznes może edytować.
- Operator zmienia priorytet, kategorię i etykiety, a AI nie nadpisuje jego zmian.
- Wolontariusze to osobny kanał z osobnym numerem SMS. Nie tworzą zgłoszeń.
- Główny pomysł to luka w pomocy: gdy służby nie zdążą w oknie krytycznym, system wysyła wolontariusza na czas oczekiwania.

Zakres hackathonu to proof of concept: jedno miasto z OpenStreetMap, dane syntetyczne, SMS symulowane, czas dojazdu liczony symulacją. Wymagania zadania: lokalny model, tool calling, lokalne dane, agent ACP w JetBrains Air (`~/.jetbrains/acp.json`) i dokumentacja z nazwą zbioru danych. Praca kończy się w niedzielę 6.12 o 12:00, prezentacja musi być wysłana do 11:45. Whisper działa w trakcie rozmowy, ale do bazy zapisujemy całość już po rozmowie. Pierwsze przetwarzanie LLMem odpalamy dopiero po zebraniu całej transkrypcji rozmowy.

## Przegląd przepływu

*Architektura systemu · 4 wejścia, potok AI, agent, rdzeń, klienci*

Zgłoszenie płynie z góry na dół: Whisper zamienia rozmowę na tekst, LLM czyszczący robi streszczenie, basal-omni nadaje etykiety, a silnik reguł liczy priorytet, scenariusz i lukę w pomocy. Agent dostaje wynik, podpowiada operatorowi i wywołuje narzędzia, które zapisują wszystko przez API. Wolontariusze mają osobne wejście SMS i osobny zestaw narzędzi.

## Komponenty

Każdy komponent ma jednego właściciela, jasne wejście i wyjście. Kontrakty są w sekcji o kontraktach między modułami.

| Komponent | Zadanie | Typ | Właściciel |
|---|---|---|---|
| Whisper | transkrypcja nagrania fragmentami, na żywo | model mowy | Done |
| LLM czyszczący | streszczenie rozmowy i pola: adres, liczby osób | LLM lokalny | A |
| basal-omni | etykiety z prawdopodobieństwami według stałych osi | model decyzyjny | Done |
| Silnik reguł i scenariuszy | priorytet, scenariusz, luka w pomocy | kod | C |
| Agent dyspozytor | pętla narzędzi, podpowiedzi dla operatora | LLM + narzędzia | B |
| Zestaw wolontariuszy | rejestracja, quiz, profil, dopasowanie, cykl SMS | agent + kod | B |
| API i WebSocket | jedyna ścieżka zapisu, zdarzenia na żywo | kod | C |
| Baza SQLite i dziennik audytowy | stan systemu i historia zmian | dane | C |
| Dashboard (React) | lista, mapa, edycja pól, liczniki jednostek | interfejs | D |
| Symulator SMS | telefony wolontariuszy i obywateli | narzędzie demo | D |
| Dane syntetyczne i nagrania | flota, wolontariusze, trzy nagrania demo | dane | D |

## Etykiety i reguły

Model opisuje zdarzenie kilkoma osiami etykiet, a priorytet liczy tabela reguł w pliku YAML, który biznes może zmieniać bez dotykania kodu.

| Oś etykiety | Wartości | Nadaje |
|---|---|---|
| rodzaj_zdarzenia | medyczne, wypadek, pożar, zaginięcie, skutki żywiołu, pomoc codzienna, inne | basal-omni (choice) |
| zagrożenie_życia | tak, nie | basal-omni (noul) |
| czas_krytyczny | tak, nie | basal-omni (noul) |
| poszkodowani | 0, 1, 2–5, 6 lub więcej | LLM czyszczący lub basal-omni |
| bezpieczne_dla_wolontariusza | tak, nie | basal-omni (noul) |
| potrzebne_ręce | mało, dużo | basal-omni (choice) |

Wymagane umiejętności wolontariusza nie pochodzą od modelu, tylko z tabeli rodzaj → umiejętności. Zasady działania:

- Etykiety są przeliczane przy każdym nowym fragmencie transkrypcji.
- Gdy pewność etykiety jest poniżej 0,6, pole dostaje znacznik „do sprawdzenia”, a priorytet liczy się zachowawczo (wyższy).
- Priorytet może rosnąć automatycznie, a spadać tylko decyzją operatora.

```yaml
punkty:
  zagrozenie_zycia: 5
  czas_krytyczny: 2
  poszkodowani_2_5: 1
  poszkodowani_6_plus: 2
  rodzaj_medyczne: 1
progi:          # minimalna liczba punktow
  P1: 6
  P2: 4
  P3: 2
  P4: 0
reguly_twarde:
  - jesli: {zagrozenie_zycia: tak}
    to: {priorytet_min: P1}
umiejetnosci_wg_rodzaju:
  medyczne: [pierwsza_pomoc]
  zaginiecie: [poszukiwania]
  skutki_zywiolu: [sprzatanie, noszenie]
  pomoc_codzienna: [opieka, transport]
```

Priorytety: P1 zagrożenie życia, P2 pilne, P3 normalne, P4 niskie.

## Scenariusze obsługi i luka w pomocy

System wybiera jeden z czterech scenariuszy, a wolontariusze wchodzą do gry w trzech z nich. Scenariusze z wolontariuszami uruchamiają się automatycznie, a operator może je w każdej chwili wstrzymać.

| Scenariusz | Kiedy się włącza | Wolontariusze | Zgoda |
|---|---|---|---|
| 1. Tylko wolontariusze | pomoc codzienna lub małe skutki żywiołu; zagrożenie_życia = nie; bezpieczne = tak | 1–2 | automatycznie |
| 2. Most do przyjazdu służb | wymaga służb; czas_krytyczny = tak; ETA służb dłuższa niż okno krytyczne; ETA wolontariusza krótsza niż ETA służb | 1–2 z wymaganą umiejętnością | automatycznie |
| 3. Wielu wolontariuszy | potrzebne_ręce = dużo; bezpieczne = tak (poszukiwania, skutki żywiołu) | 5–20 | automatycznie |
| 4. Tylko służby | wszystko pozostałe, w tym zdarzenia niebezpieczne dla wolontariusza | 0 | wysyłkę jednostek zatwierdza operator |

Scenariusz 2 jest sercem pomysłu. Dla zdarzeń, w których liczy się czas, system porównuje dwie liczby:

- **ETA służb** = czas do zwolnienia najbliższej jednostki (0, gdy jest wolna) + dojazd (odległość ÷ stała prędkość).
- **Okno krytyczne** = ile można czekać dla danej kategorii.
- **Luka w pomocy** = ETA służb − okno krytyczne. Gdy luka jest większa od zera i wolontariusz dotrze szybciej niż służby, włącza się scenariusz 2.

| Kategoria | Okno krytyczne (wartości robocze) |
|---|---|
| zatrzymanie krążenia | 5 min |
| zawał lub zasłabnięcie | 10 min |
| uraz bez krwotoku | 20 min |
| pozostałe | brak okna |

Okna i prędkości są w pliku konfiguracyjnym. Czas dojazdu w prototypie jest symulacją i tak trzeba to pokazać na prezentacji.

## Człowiek w pętli

Operator ma ostatnie słowo: może zmienić każde pole, które wypełniła AI, a system zapamiętuje, kto je ustawił.

- Każde edytowalne pole zgłoszenia (priorytet, kategoria, etykiety, liczba jednostek, scenariusz) ma cztery części: wartość, źródło (AI lub operator), czas i autora.
- AI nie nadpisuje pola ze źródłem operator. Może tylko dodać notatkę z sugestią.
- Priorytet może rosnąć automatycznie przy nowych fragmentach rozmowy, a spada tylko z ręki operatora.
- Operator widzi uzasadnienie: które etykiety i reguły działały oraz liczby luki w pomocy (np. „karetka za 28 min, okno 10 min”).
- Każda zmiana i każde wywołanie narzędzia trafia do dziennika audytowego: kto, co, kiedy, dlaczego.

| Akcja | Kto decyduje |
|---|---|
| Wysłanie i edycja jednostek służb, zamknięcie zgłoszenia służb | operator zatwierdza |
| Scenariusze 1–3 z wolontariuszami | automatycznie, operator może wstrzymać |
| Zamknięcie zadania wyłącznie z wolontariuszami | wolontariusz, SMS „KONIEC” |
| Zmiana priorytetu, kategorii, etykiet | operator, w każdej chwili |
| Anulowanie zgłoszenia | operator lub agent z zapisanym powodem, bez usuwania z bazy |

## Wolontariusze

Wolontariusz zgłasza się SMS-em na osobny numer, odpowiada na krótki quiz i trafia do bazy z etykietami, które pasują do etykiet zdarzeń.

- **Rejestracja:** SMS „START”. Agent zakłada szkic profilu i prosi o zgodę na kontakt i dane.
- **Quiz:** 5–6 pytań zamkniętych (A/B/C/D) i 1–2 otwarte. Z zamkniętych etykiety wynikają regułami, z otwartych LLM wyciąga dodatkowe uwagi.
- **Profil:** umiejętności (pierwsza pomoc, samochód, poszukiwania, sprzątanie, opieka), dostępność, rejon, maksymalna odległość, ograniczenia, poziom zaufania.
- **Aktywacja:** profil ma status „oczekuje”, później „aktywny”. Kwalifikacji nie da się zweryfikować SMS-em, więc system zapisuje poziom zaufania.

Dobór wolontariuszy idzie w dwóch krokach, bez udziału modelu:

1. Filtr twardy w bazie: aktywny, dostępny, w zasięgu, ma wymagane umiejętności, nie ma innego zadania.
2. Ranking punktowy: bliskość, zgodność umiejętności, poziom zaufania. LLM może co najwyżej dopisać uzasadnienie.

Powiadamiamy o jedną lub dwie osoby więcej, niż potrzeba. Po obsadzeniu zadania reszta dostaje SMS o anulowaniu.

| SMS od wolontariusza | Znaczenie | Efekt |
|---|---|---|
| TAK | zgoda na zadanie | status ZGODA, dane zadania w odpowiedzi |
| NIE | odmowa | kolejny kandydat |
| KONIEC | zadanie wykonane | zadanie zamknięte, a przy zgłoszeniu tylko dla wolontariuszy zamknięte zgłoszenie |
| PROBLEM | sytuacja gorsza niż opisana | zgłoszenie wraca do kolejki operatora |
| STOP | rezygnacja z kontaktu | profil nieaktywny |

Brak odpowiedzi przez 3 minuty oznacza przejście do kolejnego kandydata. Stany zadania wolontariusza: PROPONOWANY, POWIADOMIONY, ZGODA, ODMOWA lub BRAK ODPOWIEDZI, W TOKU, ZAKOŃCZONY lub PRZERWANY.

## Narzędzia agenta

Agent ma dwa zestawy narzędzi wybierane według źródła zdarzenia, więc wolontariusz nigdy nie widzi narzędzi dyspozytorskich. Każde narzędzie jest wąskie i waliduje wejście, a agent nie ma dostępu do surowego SQL.

| Narzędzie | Zadanie | Zgoda |
|---|---|---|
| `list_incidents`, `get_incident` | odczyt zgłoszeń z filtrem po priorytecie i statusie | nie |
| `queue_summary` | trzy zdania: co jest teraz najpilniejsze | nie |
| `explain_priority` | które etykiety i reguły dały dany priorytet | nie |
| `get_resource_status` | liczniki jednostek: wolne, w drodze, na miejscu | nie |
| `compute_gap` | ETA służb, okno krytyczne i luka w pomocy | nie |
| `suggest_units` | proponowana liczba i typ jednostek | nie |
| `suggest_followup_questions` | pytania, które operator może jeszcze zadać | nie |
| `update_incident_field` | zmiana pola ze źródłem AI, nie nadpisuje pól operatora | nie |
| `cancel_incident` | anulowanie z zapisanym powodem, bez usuwania | nie |
| `find_volunteers` | filtr twardy i ranking z punktami | nie |
| `notify_volunteers` | SMS do kandydatów w scenariuszach 1–3 | automatycznie |
| `dispatch_units`, `edit_dispatch` | wysłanie lub zmiana jednostek służb | tak |
| `close_incident` | zamknięcie zgłoszenia obsługiwanego przez służby | tak |

Zestaw wolontariuszy (tylko kanał wolontariuszy): `register_volunteer`, `update_volunteer_profile`, `record_consent`, `handle_sms_reply`, `report_problem`.

## Model danych

Baza SQLite ma sześć tabel. Reguły i okna krytyczne leżą w pliku YAML, nie w bazie.

| Tabela | Najważniejsze kolumny |
|---|---|
| `incidents` | id, status, streszczenie, pola edytowalne jako {wartość, źródło, czas, autor}, wersja |
| `transcript_chunks` | incident_id, kolejność, tekst, czas |
| `units` | id, typ, status, pozycja, wolna_od |
| `volunteers` | id, telefon, profil, etykiety, status, pozycja, poziom_zaufania |
| `assignments` | id, incident_id, volunteer_id, status, czasy kolejnych stanów |
| `audit_log` | czas, aktor, narzędzie lub akcja, argumenty, wynik, powód |

- Kolumna `wersja` w `incidents` służy do blokady optymistycznej: edycja z nieaktualną wersją jest odrzucana, więc dwóch operatorów nie nadpisze sobie zmian.
- Stany zgłoszenia: NOWE, OCENIONE, PRZYDZIELONE, W TOKU, ZAKOŃCZONE lub ANULOWANE.
- Stany jednostki: WOLNA, WYSŁANA, NA MIEJSCU, POWRÓT, a potem znów WOLNA (lub NIEDOSTĘPNA).
- Liczniki jednostek to zapytania do tabeli `units` po statusach, bez udziału modelu.

## Kontrakty między modułami

Te formaty i adresy trzeba uzgodnić przed pisaniem kodu, bo na nich opiera się niezależna praca czterech osób.

| Endpoint | Kto wywołuje | Zadanie |
|---|---|---|
| `POST /ingest/transcript` | potok AI (A) | nowy fragment transkrypcji |
| `POST /incidents/{id}/evaluate` | potok AI (A) | zapis etykiet, wynik reguł (priorytet, scenariusz, luka) |
| `GET /incidents`, `GET /incidents/{id}` | dashboard (D), agent (B) | odczyt zgłoszeń |
| `PATCH /incidents/{id}` | dashboard (D), agent (B) | zmiana pola: {pole, wartość, źródło, wersja} |
| `GET /resources`, `PATCH /units/{id}` | dashboard (D), agent (B) | flota i liczniki |
| `POST /incidents/{id}/volunteers/notify` | agent (B) | SMS do wskazanych wolontariuszy |
| `POST /sms/inbound` | symulator (D) | SMS: {od, tekst, kanał: wolontariusz lub obywatel} |
| WebSocket `/ws` | dashboard (D) | zdarzenia na żywo |

Wynik potoku AI (A → C):

```json
{
  "incident_id": 14,
  "summary": "Mężczyzna ok. 60 lat zasłabł na ul. Długiej 12, nie reaguje.",
  "fields": {"address": "Długa 12", "victims": "1"},
  "labels": {
    "rodzaj_zdarzenia": {"value": "medyczne", "confidence": 0.91},
    "zagrozenie_zycia": {"value": true, "confidence": 0.87},
    "czas_krytyczny": {"value": true, "confidence": 0.80},
    "bezpieczne_dla_wolontariusza": {"value": true, "confidence": 0.93}
  }
}
```

Wynik silnika reguł (C → agent i dashboard):

```json
{
  "priority": "P1",
  "scenario": "most_do_sluzb",
  "gap_minutes": 18,
  "skills_required": ["pierwsza_pomoc"],
  "reasons": ["zagrozenie_zycia", "czas_krytyczny", "ETA sluzb 28 min > okno 10 min"]
}
```

## Modele i pamięć

Wszystkie modele muszą być załadowane naraz, a ich pamięć powinna zajmować około 60% RAM (lub VRAM), bo reszta idzie na system, bazę, kontekst i zapas. Liczby poniżej to szacunki, trzeba je zmierzyć na laptopie demo (`ollama ps`).

| Rola | Profil 16 GB | Profil 32 GB |
|---|---|---|
| Whisper | small, int8: ok. 1,5 GB | medium, int8: ok. 4 GB |
| LLM czyszczący i agent (jeden model) | 4B, Q4: ok. 3 GB | 8B, Q4: ok. 6–7 GB |
| basal-omni | omni-4b, Q4: ok. 3–4 GB | omni-12b, Q4–Q5: ok. 8–10 GB |
| Razem na modele | ok. 8–9 GB | ok. 18–21 GB |

- LLM czyszczący i agent to ten sam model z innymi promptami. To oszczędza 4–7 GB.
- basal-omni-ultra (31B) w Q4 potrzebuje ok. 20 GB według zewnętrznego kalkulatora, więc zostaje na wariant z serwerem.
- Pierwszy test na starcie: czas odpowiedzi i zużycie pamięci zestawu, ocena wyboru narzędzi przez agenta, Whisper na polskim nagraniu telefonicznym.
- Jeśli basal-omni zawiedzie, ten sam LLM z wymuszonym JSON-em zastępuje klasyfikator.
- W Ollamie ustaw długi `keep_alive` i `OLLAMA_MAX_LOADED_MODELS` na 3, żeby modele nie były zwalniane w trakcie demo.

Sources: Basal Omni 1.0 Ultra, llmrun, omni-12b, Ollama, omni-4b Q6_K, Ollama. Fragmenty stron z wyszukiwarki, strony nie były otwierane w całości.

## Podział pracy i plan na 11 godzin

Podział jest propozycją, a zespół może się zamienić rolami. Każda osoba pracuje na kontraktach z poprzedniej sekcji, więc nie czeka na pozostałe.

| Osoba | Zakres | Gotowe, gdy |
|---|---|---|
| A: potok AI | Whisper, LLM czyszczący, basal-omni, osie etykiet, zestaw ok. 30 zgłoszeń testowych, etykiety z quizu wolontariusza | nagranie daje JSON z etykietami w kilka sekund |
| B: agent i wolontariusze | pętla agenta, narzędzia, zgody, ACP w Air, zestaw wolontariuszy, dobór i cykl SMS | agent w Air odpowiada na polecenia i wysyła SMS do wolontariuszy |
| C: rdzeń | baza, API i WebSocket, silnik reguł i scenariuszy, ETA i luka, dziennik audytowy, blokada wersji | rozmowa daje priorytet i scenariusz w bazie |
| D: interfejs i demo | dashboard (lista, mapa, edycja pól, liczniki), symulator SMS, dane syntetyczne, nagrania, prezentacja | pełny przebieg demo bez wejścia w kod |

Kolejność prac:

1. Do 01:30: zamrożenie kontraktów i osi etykiet, repozytorium ze szkieletem, test pamięci i szybkości modeli.
2. Do 04:00: każdy moduł działa na mockach: A na nagraniu, B na trzech narzędziach, C na bazie i regułach, D na liście zgłoszeń.
3. Do 05:30: integracja jednego przebiegu od nagrania do priorytetu na dashboardzie.
4. Do 08:30: wolontariusze (rejestracja, dobór, SMS), luka w pomocy, przycisk zwiększenia obciążenia, ACP w Air.
5. Do 10:00: trzy sceny demo przechodzą bez błędów, dokumentacja zbioru danych i README.
6. Do 11:15: próby demo, poprawki, repozytorium dopięte.
7. 11:15–11:45: prezentacja gotowa i wysłana.

Zaplanujcie 2–3 godziny snu na zmianę między punktami 2 i 4.

Jeśli czas ucieknie, wycina się w tej kolejności: quiz z pytaniami otwartymi, scalanie zgłoszeń, ranking punktowy zastępuje prosty filtr po odległości.

## Scenariusze demo

Trzy sceny pokazują, że ten sam mechanizm daje różne wyniki zależnie od obciążenia floty.

| Scena | Co pokazujemy | Oczekiwany wynik |
|---|---|---|
| A. Sprzątanie po powodzi | rozmowa lub SMS o zalanej piwnicy, brak zagrożenia życia | scenariusz 1, SMS do wolontariuszy, zamknięcie SMS-em KONIEC, operator nie traci czasu |
| B. Zasłabnięcie, wolne karetki | rozmowa o osobie, która nie reaguje | P1, ETA służb mniejsza niż okno, scenariusz 4, operator wysyła karetkę |
| C. To samo po zwiększeniu obciążenia | przycisk „zwiększ obciążenie” zajmuje karetki, ta sama rozmowa | luka większa od zera, scenariusz 2, wolontariusz z pierwszą pomocą jedzie na czas oczekiwania |

W każdej scenie pokazujemy dodatkowo dwie rzeczy: zmiana priorytetu (AI jej nie nadpisuje) i polecenia agenta w Air: `queue_summary` oraz `explain_priority`.

## Ryzyka i decyzje otwarte

| Ryzyko | Jak ograniczamy |
|---|---|
| Agent 4–8B myli narzędzia | mało narzędzi na raz, ścisłe schematy argumentów, limit kroków, test na zestawie scenariuszy |
| basal-omni nie działa lokalnie lub jest słaby | ten sam LLM z wymuszonym JSON-em, test go/no-go na starcie |
| Whisper słabo radzi sobie z polskim telefonicznym dźwiękiem | większy model, krótsze fragmenty, nagrania demo w dobrej jakości |
| Wolontariusz jedzie do zdarzenia z zagrożeniem | filtr twardy po bezpieczeństwie i umiejętnościach, biała lista kategorii, możliwość wstrzymania przez operatora |
| Czas dojazdu jest symulacją | zaznaczone wprost na prezentacji, w produkcji dane z GPS jednostek |
| Dwa operatory edytują to samo zgłoszenie | kolumna wersji i odrzucanie nieaktualnych zmian |

Decyzje do podjęcia w pierwszej godzinie:

- [ ] Czy omni-4b wystarcza do etykiet, czy bierzemy omni-12b (zależnie od pamięci laptopa demo).
- [ ] Czy agent i LLM czyszczący to na pewno ten sam model.
- [ ] Ostateczna lista rodzajów zdarzeń i wartości okien krytycznych.
- [ ] Nazwy osób przy rolach A–D.
- [ ] Nazwa zbioru danych do dokumentacji (wymóg zadania).

## Uruchomienie

### 1. Pobranie kodu

```bash
git checkout main && git pull
```

### 2. Przygotowanie (raz)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt websockets
cd dashboard && npm install && cd ..
ollama pull qwen3:4b
```

- `websockets` trzeba dopisać ręcznie, bo nie ma go w `requirements.txt`. Bez niego dashboard nie dostaje odświeżeń na żywo.
- Ollama musi być uruchomiona (aplikacja albo `ollama serve`).
- Basal: jeśli ktoś z Was już go uruchamiał, jest gotowy w `~/basal-env` i `~/models/basal-omni-1.0-mini-MLX`. Jeśli nie, instrukcja jest w `basal/README.md`.
- Model Whispera (small) pobiera się sam przy pierwszym uruchomieniu, więc za pierwszym razem trzeba mieć internet.

### 3. Uruchomienie na pokaz

```bash
source .venv/bin/activate
python start_demo.py --reset
```

Komenda uruchamia backend, Whispera, basala, workera AI i dashboard, sprawdza Ollamę i otwiera http://localhost:5173. Na końcu wypisuje tabelkę ze statusem każdej usługi. Jeśli przy którejś jest „NIE WSTAŁ”, obok jest ścieżka do jej logu. Ctrl+C zatrzymuje wszystko.
