# Potok AI: LLM czyszczący

Moduł zamienia surową transkrypcję rozmowy na 112 (albo SMS obywatela) w **oczyszczony opis, streszczenie i dwa pola: adres i liczbę poszkodowanych**. Wynik trafia do basal-omni, który dokłada etykiety z prawdopodobieństwami. Wejście czyta z backendu (`repo.get_llm_input`), a treść dla `POST /incidents/{id}/evaluate` buduje, ale na razie jej nie wysyła.

Miejsce w architekturze (dokument „Architektura systemu”, sekcja „Przegląd przepływu”):

```
Rozmowa 112 ─► Whisper ─► [ LLM czyszczący ] ─► basal-omni ─► silnik reguł ─► agent / dashboard
SMS obywatela ──────────►        (ten moduł)
```

Wymagania z dokumentu, które spełnia:

| Wymaganie | Gdzie |
|---|---|
| „streszczenie rozmowy i pola: adres, liczby osób” | `CleanerOutput.summary`, `address`, `victims` |
| Oś `injured_people` nadaje „LLM czyszczący lub basal-omni” | `fields.victims` |
| Etykiety „przeliczane przy każdym nowym fragmencie transkrypcji” | tryb na żywo: `Pipeline.on_chunk` uruchamia przebieg po każdym fragmencie |
| Rozmowa transkrybowana w całości po zakończeniu (decyzja zespołu, `claude_database.md`) | `Pipeline.on_transcript`, `backend_io.clean_incident` |
| Wejście z Whispera lub z SMS-a obywatela | `on_transcript`, `on_chunk`, `on_sms` |
| Kontrakt A → C: `summary`, `fields: {address, victims}`, `labels` | `backend_io.evaluate_payload` |
| LLM czyszczący i agent to ten sam model z innym promptem | `CLEANER_MODEL`, prompt w `prompts/cleaner_pl.md` |
| „ten sam LLM z wymuszonym JSON-em” | schemat `CleanerOutput` przekazywany Ollamie jako `format` |
| Długi `keep_alive`, żeby model nie był zwalniany w trakcie demo | `OLLAMA_KEEP_ALIVE=2h` |

## Szybki start

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
brew install ollama && ollama serve &        # albo: brew services start ollama
ollama pull qwen3:4b

.venv/bin/python -m ai.cli --text data/eval/b_zaslabniecie.json            # wynik po każdym fragmencie
.venv/bin/python -m ai.cli --text data/eval/b_zaslabniecie.json --final    # tylko wynik końcowy
.venv/bin/python -m ai.cli --sms "Zalało piwnicę, Wał Miedzeszyński 401, nikt nie jest ranny"
.venv/bin/python -m ai.cli --incident 14                                    # zgłoszenie z bazy (cała rozmowa)
.venv/bin/python -m ai.cli --incident 14 --api http://localhost:8000        # to samo przez API
.venv/bin/python -m ai.cli --audio data/audio/rozmowa.wav --window 8      # wymaga faster-whisper
.venv/bin/python -m ai.eval                                                # trafność i czasy, cała rozmowa naraz
.venv/bin/python -m ai.eval --mode live                                    # fragment po fragmencie
.venv/bin/python -m pytest ai/tests                                        # testy, bez Ollamy
```

`cli` i `eval` piszą wynik na stdout, a logi na stderr.

## Użycie w kodzie

Tryb backendu (domyślny): rozmowa jest transkrybowana w całości po zakończeniu (`whisper/transcribe_to_db.py`), więc LLM dostaje jeden tekst.

```python
from ai.backend_io import clean_incident, evaluate_payload
from ai.pipeline import Pipeline

pipe = Pipeline()                         # domyślnie Cleaner() z qwen3:4b i NullClassifier
res = clean_incident(14, pipe)            # repo.get_llm_input(14) -> jeden przebieg LLM
res = clean_incident(14, pipe, api_url="http://localhost:8000")   # to samo przez GET /incidents/14/llm_input

res.summary                               # "Mężczyzna leży nieprzytomny na klatce przy ul. Długiej 12…"
res.fields.address.value                  # "Długa 12"
res.basal_input                           # to dostaje basal-omni
evaluate_payload(res)                     # {"summary", "fields": {"address", "victims"}, "labels"} dla POST /incidents/14/evaluate

pipe.on_transcript(14, "halo sąsiad leży długa dwanaście", source="call")   # bez bazy, gotowy tekst
pipe.on_sms("+48500100200", "Zalało piwnicę, Wał Miedzeszyński 401")      # SMS, jeden przebieg
```

Tryb na żywo (gdyby Whisper oddawał fragmenty w trakcie rozmowy):

```python
res = pipe.on_chunk(incident_id=14, seq=1, text="halo halo sąsiad leży na klatce")
res = pipe.on_chunk(incident_id=14, seq=2, text="długa dwanaście drugie piętro")
pipe.result(14)                           # ostatni wynik
pipe.end_call(14)                         # zwalnia stan, zwraca ostatni wynik
```

`incident_id` i `seq` to te same numery, które backend zapisuje w `transcript_chunks` (`POST /ingest/transcript`).

## Połączenie z backendem (`backend_io.py`)

| Funkcja | Co robi |
|---|---|
| `load_llm_input(incident_id, api_url=None)` | `{"incident_id", "source", "transcript", "chunks"}`: bez `api_url` przez `repo.get_llm_input` (bezpośrednio z SQLite, jak `transcribe_to_db.py`), z `api_url` przez `GET /incidents/{id}/llm_input` |
| `clean_incident(incident_id, pipeline=None, api_url=None)` | pobiera rozmowę i robi `pipeline.on_transcript(...)`; `seq` = liczba fragmentów w bazie |
| `evaluate_payload(result)` | buduje `{"summary", "fields": {"address", "victims"}, "labels"}`, czyli część potoku AI w `POST /incidents/{id}/evaluate`. **Niczego nie wysyła.** `result` (priorytet, scenariusz, luka) dokłada silnik reguł. |

Test `test_backend_io.py` sprawdza na prawdziwej bazie testowej, że `repo.evaluate_incident(**evaluate_payload(...))` przechodzi walidację backendu. Backend sam pilnuje dwóch rzeczy: adres z LLM trafia do zgłoszenia tylko wtedy, gdy kolumna jest pusta (inny zostaje sugestią w `suggestions`), a `victims` musi być jedną z wartości `0 | 1 | 2-5 | 6+` albo `null`.

## Jak przebiega jeden fragment

```
on_transcript(incident_id, tekst) / on_chunk(incident_id, seq, tekst)
 │
 ├─ 1. precleaner.preclean(text)                         (kod, bez LLM)
 │     ├ wycina halucynacje Whispera: od frazy do końca zdania → transcript.dropped
 │     ├ usuwa znaczniki [MUZYKA], (szum)
 │     ├ usuwa to samo zdanie powtórzone z rzędu
 │     ├ łączy powtórzenia słów i par słów („halo halo halo” → „halo”)
 │     ├ zamienia liczebniki na cyfry („czterysta jeden” → „401”, „dwie osoby” → „2 osoby”)
 │     └ fragment bez treści (mniej niż 2 litery) → bez LLM, wynik z flagą empty_chunk
 │
 ├─ 2. CallState: fragment trafia do chunks[seq]; transkrypcja = fragmenty w kolejności seq
 │
 ├─ 3. Cleaner.run(cała transkrypcja, poprzedni wynik po scaleniu, źródło)
 │     ├ Ollama /api/chat, format = schemat JSON CleanerOutput, think=False,
 │     │  temperature 0, seed 42, num_ctx 4096, num_predict 768, keep_alive 2h
 │     ├ niepoprawny JSON → jeszcze jedna próba z prośbą o poprawny JSON (flaga llm_retry)
 │     ├ druga porażka → flaga llm_invalid_json; brak Ollamy → llm_unavailable
 │     └ porządkowanie: puste napisy i słowa typu "unknown" → null, „adres” dłuższy niż 6 słów → detail,
 │       value=null ⇒ kind="brak",
 │       streszczenie przycięte do 240 znaków, najwyżej 3 braki w missing
 │
 ├─ 4. state.merge_fields(poprzednie pola, nowa odpowiedź, transkrypcja, seq)
 │     reguły w sekcji „Scalanie pól”
 │
 ├─ 5. BasalInput → classifier.classify(...) → labels
 │     wyjątek z klasyfikatora nie zatrzymuje potoku (flaga basal_error, labels = {})
 │
 └─ 6. PipelineResult (revision + 1), zapamiętany jako st.last
```

Gdy LLM zawiedzie (punkt 3), potok zwraca poprzedni wynik z nowym `seq` i flagą `kept_previous_state`, a `revision` się nie zmienia.

### Dlaczego cała transkrypcja, a nie sam nowy fragment

Rozmowy na 112 trwają 1–3 minuty, czyli poniżej 1500 tokenów, więc mieszczą się w `num_ctx=4096`. Model widzi wtedy kontekst: adres z fragmentu 2 i „nie, czternaście” z fragmentu 5. Dostaje też poprzedni wynik jako punkt wyjścia (zasada 8 w prompcie), co uspokaja wyniki między przebiegami.

### Fragmenty przychodzące w trakcie obliczeń

Każda rozmowa ma dwie blokady: `data_lock` chroni dane, a `run_lock` pilnuje, żeby naraz liczył się tylko jeden przebieg. Jeśli fragment przyjdzie, gdy przebieg trwa, `on_chunk` od razu zwraca `None`. Wątek, który liczy, po skończeniu bierze **najnowszy** stan. Fragmenty pośrednie nie są liczone osobno i trafiają do `meta.skipped_seqs`. Dzięki temu opóźnienie nie rośnie, gdy Whisper oddaje fragmenty szybciej, niż model je przetwarza.

## Kontrakty (`schemas.py`)

### Odpowiedź modelu: `CleanerOutput`

Ten schemat (`CleanerOutput.model_json_schema()`) jest przekazywany Ollamie jako `format`, więc model nie może zwrócić innej struktury.

```json
{
  "clean_text": "Sąsiad leży na klatce schodowej i nie odpowiada. Oddycha chrapliwie. Miejsce: ul. Długa 12, 2. piętro.",
  "summary": "Mężczyzna leży nieprzytomny na klatce schodowej przy ul. Długiej 12, oddycha chrapliwie.",
  "address": {"value": "Długa 12", "kind": "adres", "detail": "2. piętro, klatka schodowa", "quote": "długa dwanaście drugie piętro"},
  "victims": {"value": "1", "quote": "sąsiad leży na klatce nie odpowiada"},
  "missing": ["wiek i choroby poszkodowanego"]
}
```

| Pole | Typ | Znaczenie |
|---|---|---|
| `clean_text` | str | Opis zdarzenia w pełnych zdaniach: bez pytań dyspozytora i wypełniaczy, liczby cyframi, **bez nowych faktów**. Wejście dla basala. |
| `summary` | str | 1–2 zdania, do 200 znaków (kod przycina od 240), trzecia osoba: co, gdzie, stan osób |
| `address.value` | str \| null | Ulica z numerem bez „ul.” (`"Długa 12"`) albo nazwa miejsca (`"Park Skaryszewski"`) |
| `address.kind` | `adres` \| `miejsce` \| `brak` | `adres`: ulica z numerem. `miejsce`: obiekt, skrzyżowanie, ulica bez numeru. `brak`: miejsce nie padło. Przyda się przy geokodowaniu. |
| `address.detail` | str \| null | Piętro, mieszkanie, klatka, punkt orientacyjny |
| `address.quote`, `victims.quote` | str \| null | Dosłowny fragment transkrypcji, z którego wynika wartość. Służy do kontroli zmyśleń. |
| `victims.value` | `0` \| `1` \| `2-5` \| `6+` \| `null` | Liczba osób rannych, chorych lub w bezpośrednim zagrożeniu; `null` = nie wiadomo. Wartości jak w `backend/schema.sql` (schemat v3) i w PDF. |
| `missing` | list[str] | Do 3 braków ważnych dla dyspozytora. Przyda się narzędziu agenta `suggest_followup_questions`. |

### Wynik potoku: `PipelineResult`

```json
{
  "incident_id": 7, "seq": 3, "source": "call", "revision": 3, "created_at": "2026-12-06T10:49:12",
  "transcript": {
    "raw": "halo sąsiad leży na klatce nie odpowiada gdzie pani jest długa dwanaście drugie piętro ...",
    "clean_text": "Sąsiad leży na klatce schodowej i nie odpowiada. ...",
    "dropped": ["Dziękuję za obejrzenie."]
  },
  "summary": "Mężczyzna leży nieprzytomny na klatce schodowej przy ul. Długiej 12, oddycha chrapliwie.",
  "fields": {
    "address": {"value": "Długa 12", "kind": "adres", "detail": "2. piętro", "quote": "długa dwanaście drugie piętro",
                "status": "ok", "since_seq": 2},
    "victims": {"value": "1", "quote": "sąsiad leży", "status": "ok", "since_seq": 1}
  },
  "missing": ["wiek i choroby poszkodowanego"],
  "flags": [],
  "basal_input": {"incident_id": 7, "seq": 3, "source": "call", "text": "Sąsiad leży ...", "summary": "Mężczyzna ...",
                  "fields": {"address": "Długa 12", "victims": "1"}},
  "labels": {},
  "meta": {"model": "qwen3:4b", "latency_ms": 1840, "attempts": 1, "skipped_seqs": []}
}
```

| Pole | Znaczenie |
|---|---|
| `incident_id` | Numer zgłoszenia w backendzie; `null`, gdy tekst nie pochodzi z bazy |
| `seq` | Ostatni fragment uwzględniony w wyniku |
| `revision` | Licznik udanych przebiegów LLM w tej rozmowie. Pozwala odrzucić spóźniony wynik (mniejszy `revision`). |
| `transcript.raw` | Cała transkrypcja po wstępnym czyszczeniu, do audytu |
| `transcript.dropped` | Co wstępne czyszczenie wycięło, żeby dało się to sprawdzić |
| `fields.*.status` | `ok`: potwierdzone cytatem. `do_sprawdzenia`: brak cytatu albo zmiana w trakcie rozmowy. `brak`: nie padło. |
| `fields.*.since_seq` | Od którego fragmentu pole ma obecną wartość |
| `basal_input` | Wejście basala; `null`, gdy LLM jeszcze nic nie zwrócił |
| `labels` | Etykiety od basala, nazwy osi i wartości jak w backendzie: `{"event_type": {"value": "medical", "confidence": 0.91, "probabilities": {"medical": 0.91, …}}}`. Puste, gdy basal nie jest podłączony albo zawiódł (`basal_error`) |
| `meta.latency_ms` | Czas przebiegu LLM (z ponowną próbą) |
| `meta.attempts` | 1 albo 2 |

### Flagi

| Flaga | Kiedy | Co robić |
|---|---|---|
| `empty_chunk` | Fragment bez treści po wstępnym czyszczeniu (LLM nie był uruchamiany) | nic |
| `llm_retry` | Pierwsza odpowiedź nie pasowała do schematu, druga już tak | obserwować w eval |
| `llm_invalid_json` | Obie odpowiedzi złe | zostaje poprzedni stan |
| `llm_unavailable` | Ollama nie działa albo brak modelu | `ollama serve`, `ollama pull qwen3:4b` |
| `kept_previous_state` | Wynik to poprzedni stan, bo LLM zawiódł | |
| `address_quote_not_found` | Model podał adres, którego nie ma w transkrypcji | pole `do_sprawdzenia` albo zostaje poprzedni adres |
| `victims_quote_not_found` | To samo dla liczby osób | pole `do_sprawdzenia` |
| `address_conflict` | Adres zmienił się w trakcie rozmowy | operator powinien potwierdzić |
| `address_corrected` | Zgłaszający poprawił numer („240, nie, przepraszam, 214”), a model wziął stary; kod podmienił numer na poprawiony | operator powinien potwierdzić (status `do_sprawdzenia`) |
| `address_uncertain` | Zgłaszający poprawiał się przy adresie („na grochowskiej, to znaczy na puławskiej, nie, na grochowskiej 114”): znacznik poprawki w odległości do 6 słów od nazwy ulicy lub numeru z adresu. Adres zostaje, jaki podał model | operator powinien potwierdzić (status `do_sprawdzenia`) |
| `basal_error` | Klasyfikator rzucił wyjątek (np. `basal-serve` nie działa) | `labels = {}`, potok działa dalej |
| `victims_basal_mismatch` | Liczba osób z cleanera (`fields.victims`) różni się od etykiety basala `injured_people` | silnik reguł wybiera źródło; warto pokazać operatorowi |

## Scalanie pól (`state.merge_fields`)

Cel: wynik ma być stabilny między fragmentami, a model nie może po cichu zmyślić ani zgubić adresu.

**Kontrola cytatu** (`quote_found`): cytat i transkrypcja są sprowadzane do małych liter bez interpunkcji. Cytat jest prawdziwy, jeśli występuje w transkrypcji w całości albo jeśli co najmniej 75% jego słów jest w transkrypcji (`QUOTE_MIN_COVERAGE`).

Adres:

| Poprzednio | Teraz model mówi | Wynik |
|---|---|---|
| dowolnie | `null` | bez zmian (znane pole nie znika) |
| brak | adres z cytatem | nowy adres, `ok`, `since_seq = seq` |
| brak | adres bez cytatu | nowy adres, `do_sprawdzenia`, flaga `address_quote_not_found` |
| ten sam adres | ten sam adres | bez zmian, ewentualnie uzupełniony `detail` |
| adres `ok` | inny adres bez cytatu | **zostaje poprzedni**, flaga `address_quote_not_found` |
| adres | inny adres z cytatem | nowy adres, `do_sprawdzenia`, flaga `address_conflict` |

Liczba osób:

| Poprzednio | Teraz model mówi | Wynik |
|---|---|---|
| dowolnie | `null` (nie wiadomo) | bez zmian |
| ta sama wartość | ta sama wartość | bez zmian |
| inna wartość | wartość z cytatem | nowa wartość, `ok`, `since_seq = seq` (liczba osób może rosnąć w trakcie rozmowy) |
| inna wartość | wartość bez cytatu | nowa wartość, `do_sprawdzenia`, flaga `victims_quote_not_found` |

**Poprawka numeru** (`number_corrections`, `correct_address`). Kontrola cytatu nie wystarczy, gdy zgłaszający się poprawia: stary numer też pada w rozmowie, więc cytat „grochowska 240” jest prawdziwy, choć adres jest zły. Kod szuka więc par numerów wokół znacznika poprawki:

| Wzorzec w transkrypcji | Poprawka |
|---|---|
| `240 nie przepraszam 214`, `5, pomyliłem się, 7a`, `12 to znaczy 14` | 240 → 214, 5 → 7a, 12 → 14 |
| `nie 10 tylko 14`, `nie 10, a 14` | 10 → 14 |
| `240 przepraszam 214 nie 214 tylko 241` (łańcuch) | 240 → 241 |

Jeśli numer w adresie od modelu jest na liście poprawionych, kod podmienia go na ostateczny, ustawia status `do_sprawdzenia`, cytat poprawki i flagi `address_corrected`, `address_conflict`. Jeśli model sam wziął dobry numer, numer zostaje, ale adres i tak dostaje status `do_sprawdzenia` (patrz niżej). Działa to, bo liczebniki są już cyframi (krok wstępnego czyszczenia).

**Wahanie przy adresie** (`state.address_hesitation`). Kontrola cytatu potwierdza, że słowa padły, a nie że zgłaszający był ich pewien. Gdy w odległości do 6 słów od nazwy ulicy (porównanie po 5 pierwszych literach, więc „grochowska” pasuje do „grochowskiej”) albo numeru z adresu stoi znacznik poprawki (`to znaczy`, `znaczy się`, `przepraszam`, `pomyliłem`, `poprawiam`, `nie tylko`), adres dostaje status `do_sprawdzenia` i flagę `address_uncertain`. Wartość się nie zmienia. Sam „nie” nie jest znacznikiem, bo pada w prawie każdej rozmowie („nie oddycha”). „Przepraszam, że przeszkadzam” daleko od adresu nie oznacza adresu.

W kolejnym przebiegu model dostaje jako „POPRZEDNI WYNIK” stan **po scaleniu**, a nie swoją surową odpowiedź.

## Przekazanie do basal-omni (`basal.py`)

```python
class BasalInput(BaseModel):
    incident_id: int | None    # None, gdy tekst nie pochodzi z bazy
    seq: int
    source: Literal["call", "sms"]
    text: str                  # clean_text
    summary: str
    fields: dict[str, str | None]   # {"address": "Długa 12", "victims": "1"}

class Classifier(Protocol):
    def classify(self, inp: BasalInput) -> dict[str, Label]: ...   # Label(value, confidence 0..1, probabilities)
```

Klasyfikator to `basal/classify.py` (osobny moduł, serwer `basal-serve`, zob. [basal/README.md](../basal/README.md)). Podłącza go adapter `BasalOmni`:

```python
from ai.basal import BasalOmni
pipe = Pipeline(classifier=BasalOmni())        # domyślnie Pipeline() działa bez basala (NullClassifier)
```
albo z CLI: `python -m ai.cli --incident 7 --basal`.

- **Wejście:** basal dostaje `basal_input.text` (oczyszczony tekst), a nie surową transkrypcję. W surowej są pytania dyspozytora („czy ktoś jest ranny?”), które mylą pytania tak/nie. Pusty tekst nie idzie do basala.
- **Nazwy bez tłumaczenia.** Basal zwraca angielskie osie i wartości (`event_type: medical`, `life_danger`, `critical_time`, `injured_people`, `safe_for_volunteers`, `hands_demand: low/high`), czyli dokładnie słownik backendu (`backend/config/labels.yaml`, `LABEL_AXES`, `KINDS`). Adapter przekazuje je bez zmian, razem z `probabilities`. Nieznana oś jest pomijana z ostrzeżeniem w logu. Polskie nazwy (`rodzaj_zdarzenia`, `medyczne`…) backend odrzuca (422).

- **Błąd basala** (serwer nie działa, zły format) nie zatrzymuje potoku: `labels = {}`, flaga `basal_error`, adres i liczba osób z cleanera idą dalej.
- **Dwa źródła liczby osób:** `fields.victims` (cleaner, z cytatem) i etykieta `injured_people` (basal, z pewnością). Potok niczego nie wybiera, tylko przy różnicy dodaje flagę `victims_basal_mismatch`. Którą wartość brać, rozstrzyga silnik reguł (decyzja zespołu).
- **Dwa źródła liczby osób:** `fields.victims` (cleaner, z cytatem) i etykieta `injured_people` (basal, z pewnością). Potok niczego nie wybiera, tylko przy różnicy dodaje flagę `victims_basal_mismatch`. Którą wartość brać, rozstrzyga silnik reguł (decyzja zespołu).

**Pomiar cleaner + basal** (6.12.2026, M4 Pro 24 GB, `qwen3:4b` + `basal-omni-1.0-mini-MLX` jednocześnie w pamięci, 18 rozmów: 10 z `data/eval` i R1–R8 zespołu, tryb całej rozmowy):

| Krok | Mediana | Max |
|---|---|---|
| Cleaner | 4,1 s | 5,9 s |
| Basal | 1,4 s | 3,1 s (pierwsze zapytanie po starcie) |
| Razem | 5,6 s | 7,3 s |

- Rodzaj zdarzenia trafny w 16/18. Rozmowa R6 (zatrzymanie krążenia po wyciągnięciu z wody) dostała `inne` z pewnością 0,59, czyli pójdzie do sprawdzenia. Wyciek gazu to `inne`, bo w `KINDS` nie ma osobnej kategorii.
- **Liczba osób: cleaner i basal różnią się w 9/18 rozmów.** Basal odpowiada na pytanie o *rannych*, więc osoby zagrożone, ale nieranne, liczy jako `0`, i to z pewnością 0,99: 6 osób odciętych przez pożar, matka z synem odcięci przez wodę, zaginiony senior, mężczyzna w zalanym aucie. Cleaner liczy osoby ranne, chore *lub w zagrożeniu*. W R4 i R7 (nikt nie jest zagrożony) rację ma basal. To dwie różne miary; zespół musi ustalić, której potrzebują reguły.

## Prompt (`prompts/cleaner_pl.md`)

Prompt systemowy jest po polsku i ma 8 zasad oraz jeden przykład. Najważniejsze zasady:
1. Nie dodawaj faktów, a czego nie powiedziano, to `null`.
2. W `clean_text` pomiń pytania dyspozytora i wypełniacze. Liczby przychodzą już jako cyfry i trzeba je przepisać dokładnie.
3. `quote` ma być **dosłownym** fragmentem transkrypcji.
4. Adres to miejsce, do którego trzeba wysłać pomoc (przy zaginięciu: gdzie ostatnio widziano osobę). Gdy zgłaszający poprawia adres, weź ostatnią wersję. Opis bez nazwy („jakieś bloki”) idzie do `detail`.
5. Zgłaszający liczy się jako poszkodowany tylko wtedy, gdy sam potrzebuje pomocy.

Wiadomość użytkownika ma postać:
```
ŹRÓDŁO: rozmowa telefoniczna 112 (automatyczna transkrypcja, bez podziału na rozmówców)
POPRZEDNI WYNIK: {...} albo "brak"
TRANSKRYPCJA:
<<<
...
>>>
```

Po każdej zmianie promptu uruchom `python -m ai.eval` i porównaj wynik z tabelą niżej.

## Konfiguracja (`config.py`, zmienne środowiskowe)

| Zmienna | Domyślnie | Opis |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | adres Ollamy |
| `CLEANER_MODEL` | `qwen3:4b` | model (wspólny z agentem) |
| `OLLAMA_KEEP_ALIVE` | `2h` | jak długo model zostaje w pamięci |
| `CLEANER_NUM_CTX` | `4096` | okno kontekstu |
| `CLEANER_NUM_PREDICT` | `768` | limit tokenów odpowiedzi |
| `CLEANER_TEMPERATURE` | `0` | powtarzalne wyniki |
| `CLEANER_SEED` | `42` | |
| `CLEANER_MAX_ATTEMPTS` | `2` | próby przy niepoprawnym JSON-ie |

`think=False` jest ustawione w kodzie: `qwen3` domyślnie „myśli” przed odpowiedzią, co kilkakrotnie wydłuża przebieg.

## Pliki

| Plik | Co robi |
|---|---|
| `schemas.py` | `CleanerOutput`, `PipelineResult`, `BasalInput`, `Label`, `empty_fields()` |
| `precleaner.py` | `preclean()`, `words_to_digits()`, `collapse_repeats()`, `is_meaningful()`, lista `HALLUCINATIONS` |
| `prompts/cleaner_pl.md` | prompt systemowy |
| `cleaner.py` | `Cleaner.run()`: wywołanie modelu, walidacja, ponowna próba, porządkowanie |
| `state.py` | `CallState`, `merge_fields()`, `quote_found()`, `number_corrections()`, `correct_address()`, `normalize()` |
| `basal.py` | `Classifier` (Protocol), `NullClassifier` |
| `pipeline.py` | `Pipeline.on_transcript()`, `on_sms()`, `on_chunk()`, `result()`, `end_call()` |
| `backend_io.py` | `load_llm_input()`, `clean_incident()`, `evaluate_payload()` |
| `cli.py` | uruchomienie z pliku, nagrania albo SMS-a |
| `eval.py` | ocena na `data/eval` ([opis zbioru](../data/eval/README.md)) |
| `config.py` | ustawienia |
| `tests/` | 37 testów pytest z atrapą `ollama.Client` (`FakeClient` w `conftest.py`) |

Poza modułem: `whisper/transcribe.py` ma funkcję `transcribe_segments(path)`, która zwraca segmenty z czasami. `cli --audio` grupuje je w okna (`--window`, domyślnie 8 s), żeby udawać transkrypcję na żywo.

## Testy

`.venv/bin/python -m pytest ai/tests` działa bez Ollamy i trwa poniżej sekundy. Sprawdza:
- wstępne czyszczenie: halucynacje, także doklejone do prawdziwej wypowiedzi, powtórzenia, liczebniki, znaczniki, puste fragmenty;
- scalanie: kontrolę cytatów, zachowanie znanych pól, poprawkę adresu, wykrywanie poprawki numeru („240 nie przepraszam 214”, łańcuch poprawek), niepotwierdzoną zmianę, liczbę osób;
- cleaner: kształt zapytania (`think=False`, `format`, temperatura), ponowną próbę, rezygnację, brak Ollamy, blok `<think>`, przycinanie, zdanie zamiast adresu;
- backend: odczyt `get_llm_input` z bazy testowej, `evaluate_payload` przyjęte przez `repo.evaluate_incident`, `victims = null`;
- potok: pełny przebieg, `on_transcript`, `basal_input`, podłączenie klasyfikatora i jego błąd, utrzymanie stanu przy awarii LLM, SMS, łączenie fragmentów przychodzących w trakcie obliczeń (test wielowątkowy).

## Wyniki na modelu

Pomiar z 6.12.2026: `qwen3:4b` (Q4_K_M, 2,5 GB na dysku, **3,2 GB w pamięci**, 100% GPU), Apple M4 Pro, 24 GB RAM, Ollama 0.40.21, `python -m ai.eval` na 9, a od ostatniego wiersza 10 przypadkach z [data/eval](../data/eval/README.md).

| Wersja | Tryb | Adres | Liczba osób | Czas (mediana / p95) |
|---|---|---|---|---|
| Pierwsza: liczby słownie zamieniał model | na żywo | 5/9 | 8/9 | 3,35 s / 5,2 s |
| Liczby zamienia kod, poprawki promptu | na żywo | 9/9 | 9/9 | 3,40 s / 4,1 s |
| `victims` 0/1/2-5/6+/null, wycinanie samych fraz-halucynacji, zasada „dokąd wysłać pomoc” | cała rozmowa | 8/9 | 9/9 | 3,68 s / 4,8 s |
| jw. | na żywo | 9/9 | 9/9 | 3,05 s / 4,2 s |
| **Obecna:** + wykrywanie poprawki numeru, nowy przypadek `gaz_poprawka_numeru` | **cała rozmowa** (domyślny) | **9/10** | **10/10** | 3,58 s / 4,0 s |
| **Obecna** | na żywo | **10/10** | **10/10** | 3,13 s / 4,4 s |

Co poprawiło wynik:
1. **Zamiana liczebników na cyfry w kodzie** (`precleaner.words_to_digits`). Model 4B mylił się przy liczbach słownie: „czterysta jeden” → 41, „sto dwadzieścia” → 20, „czternaście” → 13. Teraz dostaje już `401`, `120` i `14`, a prompt każe przepisywać cyfry bez zmian.
2. **Słowa zamiast `null`.** Model wpisywał `"unknown"` w `address.value`. Kod zamienia takie słowa (`unknown`, `brak`, `nieznany`…) na `null`, a prompt tego zabrania.
3. **Liczby przybliżone** („chyba z 6 osób”): zasada 6 z przykładem. Przykłady w prompcie celowo różnią się od przypadków w `data/eval`, żeby nie zawyżać wyniku.
4. **Wycinanie samych fraz-halucynacji.** W sklejonej rozmowie nie ma kropek między fragmentami, a stara wersja wycinała „od halucynacji do końca zdania” i skasowała całe zgłoszenie (przypadek `halucynacje.json`). Teraz wycinana jest tylko fraza dopasowana wzorcem.
5. **Zdanie zamiast adresu.** Model raz wpisał w adres całe zdanie („nie wiem gdzie jestem jakieś bloki…”). Kod przenosi „adres” dłuższy niż 6 słów do `detail`, a prompt mówi, że opis bez nazwy ulicy to nie adres.
6. **Poprawka numeru w kodzie.** Na nowej rozmowie („grochowska 240 nie przepraszam 214”) model wziął 240, a kontrola cytatu dała `ok`, bo 240 naprawdę pada w rozmowie. Teraz kod podmienia numer na 214 i oznacza adres `do_sprawdzenia` (flaga `address_corrected`). Przypadek trafił do `data/eval` jako `gaz_poprawka_numeru.json`.

**Znany błąd w trybie całej rozmowy:** `zaginiecie.json`. Model konsekwentnie (różne ziarna) nie uznaje miejsca, gdzie ostatnio widziano osobę („ostatnio widziany w parku skaryszewskim”), za adres i zwraca `null`. W trybie na żywo, gdzie ten fragment przychodzi osobno, odpowiada dobrze. Nie dopisywałem kolejnych zasad pod jeden przypadek, żeby nie dopasowywać promptu do testu. Operator zobaczy wtedy brak adresu w zgłoszeniu.

**Czas.** Prawie cały przebieg to generowanie odpowiedzi: ok. 280 tokenów przy 72 tok/s, a wczytanie promptu (1300 tokenów) to 0,16 s. Mediana 3–3,7 s jest trochę powyżej celu 3 s. Opcje, jeśli to za wolno: krótszy `clean_text` (np. same fakty w punktach), rezygnacja z `missing` albo `detail`. Każda z nich zmienia kontrakt z basalem, więc wymaga decyzji.

**Jakość streszczeń** jest poprawna, ale model 4B czasem pisze niezgrabnie albo przekręca szczegóły. Przykład: w SMS-ie o zalanej piwnicy streszczenie mówi, że starsza pani „mieszka w piwnicy”. Pola, które liczy silnik reguł (adres, liczba osób), są chronione kontrolą cytatów, a streszczenie nie jest. Operator powinien je traktować jako podpowiedź.

**Zbiór jest mały** (10 przypadków), więc wynik pokazuje tylko, że znane trudności są obsłużone, a nie że model się nie myli. Kolejne przypadki warto dopisywać z prawdziwych nagrań (`data/scripts/rozmowy_testowe.txt`).

### Test na rozmowach zespołu (nieużywanych przy strojeniu)

8 rozmów R1–R8 z `data/scripts/rozmowy_testowe.txt` (1–2 minuty każda), tryb całej rozmowy, oczekiwania z adnotacji zespołu. Wariant „bez interpunkcji” to tekst małymi literami bez kropek, czyli trudniejszy niż zwykle daje Whisper.

| Wariant | Adres | Liczba osób | Czas (mediana / max) |
|---|---|---|---|
| Z interpunkcją | 7/8 | 6/8 | 4,8 s / 5,9 s |
| Bez interpunkcji | 7/8 | 5/8 | 5,5 s / 7,3 s |

- **R3:** „Miedzeszyńska 47” zamiast „Wał Miedzeszyński 47”, ze statusem `ok`. Przekręconej nazwy ulicy nie wykryje kontrola cytatu. Potrzebne porównanie z listą ulic z OSM (razem z geokodowaniem).
- **R5** (adres sam sobie przeczy): adres dobry i, po dodaniu `address_uncertain`, oznaczony `do_sprawdzenia`, tak jak oczekuje zespół.
- **R4, R7:** model liczy osoby potrzebujące pomocy (niemowlę bez wody, osoba z kłopotem z chodzeniem), choć „nic nam nie grozi”. To kwestia definicji poszkodowanego, do ustalenia w zespole.
- **Streszczenia** mieszają polecenia dyspozytora z faktami („prosi o wyłączenie bezpiecznika”, „zaczynamy resuscytację”). Próbowałem dwóch reguł w prompcie („polecenia w trybie rozkazującym to słowa dyspozytora”). Żadna tego nie usunęła, a obie zepsuły adres w R5 bez interpunkcji (model zwracał „Kordeckiego róg”, raz ze statusem `ok`). Prompt został bez zmian. Pewne rozwiązanie wymaga rozróżnienia rozmówców (diaryzacji) przed LLM.

## Ograniczenia i dalsze kroki

- **Brak zapisu do backendu.** `evaluate_payload` jest gotowe; następny krok to wysłanie go razem z wynikiem silnika reguł (`POST /incidents/{id}/evaluate`).
- **Stan rozmów jest w pamięci procesu.** Restart gubi trwające rozmowy, ale transkrypcja zostaje w bazie (`transcript_chunks`), więc można ją odtworzyć.
- **Brak rozróżnienia rozmówców.** Whisper go nie daje. Prompt każe traktować pytania jako dyspozytora, a odpowiedzi jako zgłaszającego. Polecenia dyspozytora i tak trafiają do streszczeń; reguła w prompcie nie pomogła (patrz test na rozmowach zespołu).
- **Lista halucynacji Whispera jest ręczna.** Nowe frazy dopisz do `HALLUCINATIONS` w `precleaner.py`.

## Zapis do backendu i uruchamianie w tle (K1)
- `ai.backend_io.send_evaluation()` wysyła wynik na `POST /incidents/{id}/evaluate` (bez `result`: priorytet, ETA i scenariusz liczy backend). `process_incident()` = pobranie rozmowy + potok + zapis.
- Token: nagłówki `X-Role: agent` i `X-Token` z `BHL_AGENT_TOKEN` (te same zmienne co backend). Bez tokenu w env działa tryb deweloperski backendu. Błąd HTTP (401, 422) podnosi wyjątek, nie jest połykany.
- `python -m ai.cli --incident 14 --api http://localhost:8000 --send` zapisuje wynik jednego zgłoszenia.
- `python -m ai.worker --api http://localhost:8000 [--basal]` działa w tle: co 3 s sprawdza zgłoszenia i przetwarza te z nową treścią, gdy przez cykl nic nie dochodziło (rozmowa ucichła albo przyszedł SMS). Zamknięte pomija, błąd jednego zgłoszenia nie zatrzymuje pozostałych (ponowi w następnym cyklu), zgłoszeń z istniejącym streszczeniem nie liczy od nowa po restarcie.
