# Potok AI: LLM czyszczący

Moduł zamienia surową transkrypcję rozmowy na 112 (albo SMS obywatela) w **oczyszczony opis, streszczenie i dwa pola: adres i liczbę poszkodowanych**. Wynik trafia do basal-omni, który dokłada etykiety z prawdopodobieństwami. Na razie potok niczego nie zapisuje do backendu.

Miejsce w architekturze (dokument „Architektura systemu”, sekcja „Przegląd przepływu”):

```
Rozmowa 112 ─► Whisper ─► [ LLM czyszczący ] ─► basal-omni ─► silnik reguł ─► agent / dashboard
SMS obywatela ──────────►        (ten moduł)
```

Wymagania z dokumentu, które spełnia:

| Wymaganie | Gdzie |
|---|---|
| „streszczenie rozmowy i pola: adres, liczby osób” | `CleanerOutput.summary`, `address`, `victims` |
| Oś `poszkodowani` nadaje „LLM czyszczący lub basal-omni” | `fields.victims` |
| Etykiety „przeliczane przy każdym nowym fragmencie transkrypcji” | `Pipeline.on_chunk` uruchamia przebieg po każdym fragmencie |
| Wejście z Whispera lub z SMS-a obywatela | `on_chunk` i `on_sms` |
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
.venv/bin/python -m ai.cli --audio data/audio/rozmowa.wav --window 8      # wymaga faster-whisper
.venv/bin/python -m ai.eval                                                # trafność i czasy
.venv/bin/python -m pytest ai/tests                                        # testy, bez Ollamy
```

`cli` i `eval` piszą wynik na stdout, a logi na stderr.

## Użycie w kodzie

```python
from ai.pipeline import Pipeline

pipe = Pipeline()                                  # domyślnie Cleaner() z qwen3:4b i NullClassifier
res = pipe.on_chunk(call_id=7, seq=1, text="halo halo sąsiad leży na klatce")
res = pipe.on_chunk(call_id=7, seq=2, text="długa dwanaście drugie piętro")

res.summary                      # "Mężczyzna leży nieprzytomny na klatce przy ul. Długiej 12…"
res.fields.address.value         # "Długa 12"
res.basal_input                  # to dostaje basal-omni
pipe.result(7)                   # ostatni wynik rozmowy
pipe.end_call(7)                 # zwalnia stan rozmowy, zwraca ostatni wynik

pipe.on_sms("+48500100200", "Zalało piwnicę, Wał Miedzeszyński 401")   # jeden przebieg, bez stanu
```

`call_id` i `seq` to te same numery, które backend zapisuje w `transcript_chunks` (`POST /calls/{call_id}/chunks?seq=N`).

## Jak przebiega jeden fragment

```
on_chunk(call_id, seq, text)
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
 │     └ porządkowanie: puste napisy i słowa typu "unknown" → null, value=null ⇒ kind="brak",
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
| `victims.value` | `0` \| `1` \| `2-4` \| `5+` \| `unknown` | Liczba osób rannych, chorych lub w bezpośrednim zagrożeniu. Wartości jak w `backend/schema.sql`. |
| `missing` | list[str] | Do 3 braków ważnych dla dyspozytora. Przyda się narzędziu agenta `suggest_followup_questions`. |

### Wynik potoku: `PipelineResult`

```json
{
  "call_id": 7, "seq": 3, "source": "call", "revision": 3, "created_at": "2026-12-06T10:49:12",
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
  "basal_input": {"call_id": 7, "seq": 3, "source": "call", "text": "Sąsiad leży ...", "summary": "Mężczyzna ...",
                  "fields": {"address": "Długa 12", "victims": "1"}},
  "labels": {},
  "meta": {"model": "qwen3:4b", "latency_ms": 1840, "attempts": 1, "skipped_seqs": []}
}
```

| Pole | Znaczenie |
|---|---|
| `call_id` | Numer rozmowy z backendu; `null` dla SMS |
| `seq` | Ostatni fragment uwzględniony w wyniku |
| `revision` | Licznik udanych przebiegów LLM w tej rozmowie. Pozwala odrzucić spóźniony wynik (mniejszy `revision`). |
| `transcript.raw` | Cała transkrypcja po wstępnym czyszczeniu, do audytu |
| `transcript.dropped` | Co wstępne czyszczenie wycięło, żeby dało się to sprawdzić |
| `fields.*.status` | `ok`: potwierdzone cytatem. `do_sprawdzenia`: brak cytatu albo zmiana w trakcie rozmowy. `brak`: nie padło. |
| `fields.*.since_seq` | Od którego fragmentu pole ma obecną wartość |
| `basal_input` | Wejście basala; `null`, gdy LLM jeszcze nic nie zwrócił |
| `labels` | Etykiety od basala w formacie z PDF: `{"rodzaj_zdarzenia": {"value": "medyczne", "confidence": 0.91}}` |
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
| `basal_error` | Klasyfikator rzucił wyjątek | `labels = {}`, potok działa dalej |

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
| dowolnie | `unknown` | bez zmian |
| ta sama wartość | ta sama wartość | bez zmian |
| inna wartość | wartość z cytatem | nowa wartość, `ok`, `since_seq = seq` (liczba osób może rosnąć w trakcie rozmowy) |
| inna wartość | wartość bez cytatu | nowa wartość, `do_sprawdzenia`, flaga `victims_quote_not_found` |

W kolejnym przebiegu model dostaje jako „POPRZEDNI WYNIK” stan **po scaleniu**, a nie swoją surową odpowiedź.

## Przekazanie do basal-omni (`basal.py`)

```python
class BasalInput(BaseModel):
    call_id: int | None        # None dla SMS
    seq: int
    source: Literal["call", "sms"]
    text: str                  # clean_text
    summary: str
    fields: dict[str, str | None]   # {"address": "Długa 12", "victims": "1"}

class Classifier(Protocol):
    def classify(self, inp: BasalInput) -> dict[str, Label]: ...   # Label(value=..., confidence=0..1)
```

Podłączenie basala to jedna linia: `Pipeline(classifier=TwojBasal())`. Klasyfikator dostaje oczyszczony tekst zamiast surowej transkrypcji, bo w surowej są pytania dyspozytora („czy ktoś jest ranny?”), które mylą pytania tak/nie, a liczby zapisane słownie są trudniejsze. Osie etykiet są opisane w dokumencie architektury (`rodzaj_zdarzenia`, `zagrozenie_zycia`, `czas_krytyczny`, `bezpieczne_dla_wolontariusza`, `potrzebne_rece`). Oś `poszkodowani` jest już w `fields.victims`.

## Prompt (`prompts/cleaner_pl.md`)

Prompt systemowy jest po polsku i ma 8 zasad oraz jeden przykład. Najważniejsze zasady:
1. Nie dodawaj faktów, a czego nie powiedziano, to `null` albo `unknown`.
2. W `clean_text` pomiń pytania dyspozytora i wypełniacze. Liczby przychodzą już jako cyfry i trzeba je przepisać dokładnie.
3. `quote` ma być **dosłownym** fragmentem transkrypcji.
4. Gdy zgłaszający poprawia adres, weź ostatnią wersję.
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
| `state.py` | `CallState`, `merge_fields()`, `quote_found()`, `normalize()` |
| `basal.py` | `Classifier` (Protocol), `NullClassifier` |
| `pipeline.py` | `Pipeline.on_chunk()`, `on_sms()`, `result()`, `end_call()` |
| `cli.py` | uruchomienie z pliku, nagrania albo SMS-a |
| `eval.py` | ocena na `data/eval` ([opis zbioru](../data/eval/README.md)) |
| `config.py` | ustawienia |
| `tests/` | 28 testów pytest z atrapą `ollama.Client` (`FakeClient` w `conftest.py`) |

Poza modułem: `whisper/transcribe.py` ma funkcję `transcribe_segments(path)`, która zwraca segmenty z czasami. `cli --audio` grupuje je w okna (`--window`, domyślnie 8 s), żeby udawać transkrypcję na żywo.

## Testy

`.venv/bin/python -m pytest ai/tests` działa bez Ollamy i trwa poniżej sekundy. Sprawdza:
- wstępne czyszczenie: halucynacje, także doklejone do prawdziwej wypowiedzi, powtórzenia, liczebniki, znaczniki, puste fragmenty;
- scalanie: kontrolę cytatów, zachowanie znanych pól, poprawkę adresu, niepotwierdzoną zmianę, liczbę osób;
- cleaner: kształt zapytania (`think=False`, `format`, temperatura), ponowną próbę, rezygnację, brak Ollamy, blok `<think>`, przycinanie;
- potok: pełny przebieg, `basal_input`, podłączenie klasyfikatora i jego błąd, utrzymanie stanu przy awarii LLM, SMS, łączenie fragmentów przychodzących w trakcie obliczeń (test wielowątkowy).

## Wyniki na modelu

Pomiar z 6.12.2026: `qwen3:4b` (Q4_K_M, 2,5 GB na dysku, **3,2 GB w pamięci**, 100% GPU), Apple M4 Pro, 24 GB RAM, Ollama 0.40.21, `python -m ai.eval` na 9 przypadkach z [data/eval](../data/eval/README.md).

| Wersja | Adres | Liczba osób | Czas przebiegu (mediana / p95) |
|---|---|---|---|
| Pierwsza: liczby słownie zamieniał model | 5/9 (56%) | 8/9 (89%) | 3,35 s / 5,2 s |
| **Obecna: liczby zamienia kod, poprawki promptu** | **9/9 (100%)** | **9/9 (100%)** | 3,40 s / 4,1 s |

Co poprawiło wynik:
1. **Zamiana liczebników na cyfry w kodzie** (`precleaner.words_to_digits`). Model 4B mylił się przy liczbach słownie: „czterysta jeden” → 41, „sto dwadzieścia” → 20, „czternaście” → 13. Teraz dostaje już `401`, `120` i `14`, a prompt każe przepisywać cyfry bez zmian.
2. **Słowa zamiast `null`.** Model wpisywał `"unknown"` w `address.value`. Kod zamienia takie słowa (`unknown`, `brak`, `nieznany`…) na `null`, a prompt tego zabrania.
3. **Liczby przybliżone** („chyba z 6 osób”): zasada 6 z przykładem. Przykłady w prompcie celowo różnią się od przypadków w `data/eval`, żeby nie zawyżać wyniku.

**Czas.** Prawie cały przebieg to generowanie odpowiedzi: ok. 280 tokenów przy 72 tok/s, a wczytanie promptu (1300 tokenów) to 0,16 s. Mediana 3,4 s jest trochę powyżej celu 3 s. Opcje, jeśli to za wolno: krótszy `clean_text` (np. same fakty w punktach), rezygnacja z `missing` albo `detail`. Każda z nich zmienia kontrakt z basalem, więc wymaga decyzji. Przy rozmowie na żywo opóźnienie nie rośnie, bo fragmenty przychodzące w trakcie przebiegu są łączone.

**Jakość streszczeń** jest poprawna, ale model 4B czasem pisze niezgrabnie albo przekręca szczegóły. Przykład: w SMS-ie o zalanej piwnicy streszczenie mówi, że starsza pani „mieszka w piwnicy”. Pola, które liczy silnik reguł (adres, liczba osób), są chronione kontrolą cytatów, a streszczenie nie jest. Operator powinien je traktować jako podpowiedź.

**Zbiór jest mały** (9 przypadków), więc 100% oznacza tylko, że znane trudności są obsłużone, a nie że model się nie myli. Kolejne przypadki warto dopisywać z prawdziwych nagrań demo.

## Ograniczenia i dalsze kroki

- **Brak zapisu do backendu.** Następny krok: po każdym wyniku `POST /reports` (pierwszy raz) albo aktualizacja zgłoszenia, gdy backend dostanie odpowiedni endpoint.
- **Stan rozmów jest w pamięci procesu.** Restart gubi trwające rozmowy, ale transkrypcja zostaje w bazie (`transcript_chunks`), więc można ją odtworzyć.
- **Brak rozróżnienia rozmówców.** Whisper go nie daje. Prompt każe traktować pytania jako dyspozytora, a odpowiedzi jako zgłaszającego.
- **Lista halucynacji Whispera jest ręczna.** Nowe frazy dopisz do `HALLUCINATIONS` w `precleaner.py`.
- **Silnik reguł** musi używać przedziałów `2-4` i `5+` zamiast `2–5` i `6+` z dokumentu (zapisane w `docs/DECISIONS.md`).
