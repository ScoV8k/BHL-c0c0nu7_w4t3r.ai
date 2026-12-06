# agent/ - agent dyspozytor (lokalny LLM przez Ollamę, pętla narzędzi)

Agent z dokumentu architektury ("Agent dyspozytor: lokalny LLM, pętla narzędzi"). Dostaje zdarzenie
(polecenie operatora, nowe zgłoszenie z potoku, SMS wolontariusza), sam wybiera narzędzia w pętli z limitem
kroków i odpowiada po polsku. Model decyduje, kod pilnuje reguł: walidacja argumentów, zgoda człowieka
przed groźnymi akcjami, audyt każdego wywołania.

**Stan:** pętla, walidacja, zgody, kanały i testy działają. Narzędzia wołają **API backendu** (`agent/api.py`, adres `BHL_API`,
domyślnie `http://127.0.0.1:8000`, token `BHL_AGENT_TOKEN`), `classify_report` woła basal-omni. Po ocenie każdego zgłoszenia backend
uruchamia agenta sam (`backend/app/agent_hook.py`, odprawa w panelu zgłoszenia). ACP (JetBrains Air) działa: `python -m agent --acp`.

## Szybki start
```
ollama list                                   # musi być model z AGENT_MODEL
.venv/bin/python -m agent "Co jest teraz najpilniejsze?"
.venv/bin/python -m agent "Wyślij karetkę do zgłoszenia 14"          # pyta o zgodę [t/N] na stderr
.venv/bin/python -m agent --channel volunteer "SMS od +48600100200: TAK"
```
Wynik to JSON na stdout: `reply`, `tool_calls` (nazwa, argumenty, status, wynik), `steps`, `stop_reason`, `seconds`.
Logi (`[audit] ...`) i pytanie o zgodę idą na stderr. Flagi: `--yes` (zgoda na wszystko, tylko demo),
`--deny` (odmowa bez pytania), `--max-steps N` (domyślnie 6).

## Użycie z Pythona
```python
from agent.agent import Agent
from agent.llm import OllamaChat
from agent.events import new_incident_event

agent = Agent(OllamaChat(), channel="dispatcher",
              approve=lambda tool, args: ask_human(tool, args),   # domyślnie: odmowa
              audit=lambda rec: save_to_audit_log(rec))           # każde wywołanie, też odrzucone
res = agent.run("Ile mamy wolnych karetek?")
res.reply, res.tool_calls, res.stop_reason      # "answer" albo "max_steps"
```

## Wynik basal w agencie
- **Nowe zgłoszenie z potoku** (Whisper → LLM czyszczący → basal → reguły): `new_incident_event(id, summary, fields,
  labels, evaluation)` buduje tekst zdarzenia z etykietami basal i wynikiem reguł. Etykiety z pewnością < 0,6
  dostają dopisek "(to review)", a agent mówi o nich operatorowi.
- **Narzędzie `classify_report(text)`** woła `basal.classify.classify()` (prawdziwy model, serwer na porcie 8000),
  np. dla SMS obywatela. Gdy serwer nie działa, agent dostaje błąd narzędzia i mówi o tym operatorowi.
- Etykiety mają **angielskie klucze basal** (`event_type: medical`, `hands_demand: low/high` ...), nazwy osi
  importowane z `basal.classify.QUESTIONS`. Baza (`claude_database.md`) ma polskie, więc prawdziwe narzędzia
  potrzebują mapowania przy zapisie przez API.

## Narzędzia
| Kanał | Narzędzia | Zgoda |
|---|---|---|
| `dispatcher` | `list_incidents`, `get_incident`, `queue_summary`, `explain_priority`, `get_resource_status`, `compute_gap`, `suggest_units`, `suggest_followup_questions`, `update_incident_field`, `find_volunteers`, `notify_volunteers`, `classify_report` | nie |
| `dispatcher` | `dispatch_units`, `edit_dispatch`, `close_incident`, `cancel_incident` | **tak** (`approve`; `/cancel` tylko z tokenem operatora) |
| `volunteer` | `register_volunteer`, `update_volunteer_profile`, `record_consent`, `handle_sms_reply`, `report_problem` | nie |

Kanał wolontariusza nie widzi narzędzi dyspozytorskich (nie trafiają do modelu), a wywołanie ich i tak jest odrzucane.

Statusy w `tool_calls`: `ok`, `error` (wyjątek w narzędziu), `invalid` (złe argumenty), `denied` (brak zgody),
`unknown_tool`. W każdym przypadku poza `ok` model dostaje opis błędu i może poprawić argumenty albo wyjaśnić problem.

## Narzędzia a API
Każdy handler w `tools.py` ma komentarz z endpointem, który woła. Backend pilnuje reguł (pola operatora, wersje, scenariusze, zgoda),
a błąd API (`ApiError("422 ...")`) wraca do modelu jako wynik narzędzia ze statusem `error`. Testy agenta (`agent/tests`) stawiają
bazę z `seed.py` i podpinają `TestClient` przez `api.set_client()`, więc sprawdzają prawdziwe zapisy.

Nowe narzędzie: funkcja + `Tool(name, description, parameters, handler, needs_approval)` w `DISPATCHER_TOOLS` albo
`VOLUNTEER_TOOLS`, test w `tests/test_agent.py`. Opis i schemat po angielsku, krótko: model 9B myli się przy długich listach.

## ACP / JetBrains Air
`agent/acp_server.py`: serwer ACP (protokół v1, JSON-RPC rozdzielany nowymi liniami) na stdio, bez zewnętrznego SDK.
stdout niesie tylko ramki protokołu; `sys.stdout` jest przekierowany na stderr, więc `print` w narzędziach go nie zepsuje.

Podłączenie: skopiuj `agent/acp.example.json` do `~/.jetbrains/acp.json` (albo dopisz wpis do `agent_servers`),
podmień `command` i `PYTHONPATH` na ścieżki do swojego repo i venv, zrestartuj Air i wybierz agenta „Dyspozytor 112” w czacie agenta.

| ACP | Agent |
|---|---|
| `initialize`, `session/new` | sesja = kanał `dispatcher` z historią (ostatnie 20 wiadomości) |
| `session/prompt` | `Agent.run(tekst, history)` w wątku roboczym; odpowiedź jako `agent_message_chunk` |
| `session/update` `tool_call` / `tool_call_update` | każde wywołanie narzędzia jako karta w Air (`on_tool_start`, `audit`) |
| `session/request_permission` | `approve` dla `dispatch_units`, `edit_dispatch`, `close_incident`: tylko „Zatwierdź” = zgoda |
| `session/cancel` | `should_stop` przerywa pętlę; otwarte pytanie o zgodę = odmowa; `stopReason: cancelled` |
| `stopReason` | `end_turn`, `max_turn_requests` (limit kroków), `cancelled` |

Audyt: stderr zawsze; gdy ustawione `BHL_API` (np. `http://127.0.0.1:8000`, backend), także `POST /audit` z `X-Role: agent`
(i `X-Token: $BHL_AGENT_TOKEN`, jeśli ustawiony). Uwaga: basal i uvicorn domyślnie chcą portu 8000, uruchom backend na innym.
Kanał wolontariuszy nie idzie przez ACP (to SMS).

Test ręczny bez Air:
```
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1}}' \
  '{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/tmp","mcpServers":[]}}' | .venv/bin/python -m agent --acp
```

## Konfiguracja
| Zmienna | Domyślnie |
|---|---|
| `AGENT_MODEL` | `Qwen-9B-uncensored:latest` |
| `BHL_API` | `http://127.0.0.1:8000` (backend dla narzędzi) |
| `BHL_AGENT` | `1` (`0` = backend nie robi odprawy po ocenie) |
| `OLLAMA_URL` | `http://127.0.0.1:11434` |
| `BASAL_URL` | `http://127.0.0.1:8000` (dla `classify_report`) |
| `BHL_AGENT_TOKEN` | brak (tryb dev backendu) |

`think` jest wyłączone (szybciej). Model zostaje w pamięci 30 min po ostatnim zapytaniu (`keep_alive`).

## Testy
```
.venv/bin/python -m pytest agent -q            # testy jednostkowe (w tym ACP przez pipe), bez sieci (FakeLLM, backend z seed.py przez TestClient)
.venv/bin/python -m pytest agent -q -m live    # 4 testy na prawdziwym modelu (i basal), ~1,5 min
```
Jednostkowe sprawdzają wejście do modelu (wiadomości, schematy narzędzi, format zapytania do Ollamy) i wyjście
(wywołania, statusy, odpowiedź, audyt, limit kroków, zgody, kanały, format etykiet basal). Live sprawdzają wybór
narzędzi przez prawdziwy model; pomijane, gdy Ollama albo basal nie działa.

## Wyniki na prawdziwym modelu (M4, Qwen 9B Q4, jeszcze na mockach narzędzi)
| Zdarzenie | Narzędzia | Czas |
|---|---|---|
| "Ile mamy teraz wolnych karetek?" | `get_resource_status` → "2 wolne karetki" | 8 s (29 s z ładowaniem modelu) |
| "Co jest teraz najpilniejsze?" | `queue_summary` | 8 s |
| "Wyślij karetkę do zgłoszenia 14" | `dispatch_units` → `denied`, bez ponawiania | 5 s |
| nowe zgłoszenie #15 (scenariusz 1) | `find_volunteers`, propozycja SMS do wolontariuszy | 13–40 s |
| SMS obywatela o pożarze | `classify_report` (basal: fire, life_danger) | 20 s |
| wolontariusz: TAK, KONIEC, START, PROBLEM | `handle_sms_reply` / `register_volunteer` / `report_problem` | 5–8 s |

Prompt systemowy wyjaśnia priorytety P1–P4 i scenariusze 1–4. Bez tego model proponował straż dla scenariusza 1,
a w kanale wolontariusza odpowiadał na "TAK" bez wywołania narzędzia.

## Dalej (poza zakresem teraz)
- Decyzja R3 (`docs/DECISIONS.md`): przy włączonych tokenach zatwierdzony w Air `dispatch`/`close` musi pójść z tokenem operatora.
