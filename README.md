# BHL-c0c0nu7_w4t3r.ai

## Struktura i podział pracy
| Folder | Co | Właściciel |
|---|---|---|
| `backend/` | SQLite (`schema.sql`), API FastAPI | ? |
| `ai/` | Whisper, klasyfikacja, prompty | ? |
| `agent/` | agent ACP + narzędzia | ? |
| `dashboard/` | React/TS + mapa | ? |
| `data/` | dane syntetyczne, audio (poza gitem) | wszyscy |
| `docs/` | decyzje, zbiory danych | wszyscy |

Start: `pip install -r requirements.txt && python -m backend.app.db`
Każdy pracuje na swojej gałęzi (`feature/...`), małe PR-y do `main`.

## Uruchomienie na pokaz

```
python start_demo.py --reset
```

Jedna komenda uruchamia backend, Whispera na żywo, basal-serve, potok AI (worker) i dashboard, sprawdza Ollamę
i otwiera http://localhost:5173. Ctrl+C zatrzymuje wszystko. Szczegóły i zmienne (`BASAL_SERVE`, `BASAL_MODEL`)
na początku `start_demo.py`. Wymaga: zależności z `requirements.txt`, `npm install` w `dashboard/`, działającej Ollamy
z modelami `qwen3:4b` (LLM czyszczący) i `AGENT_MODEL` (agent, domyślnie `Qwen-9B-uncensored:latest`) oraz basal-serve
(`basal/README.md`; bez niego worker bierze etykiety z LLM). Po ocenie zgłoszenia agent robi odprawę dla operatora (panel zgłoszenia).

## Demo bez mikrofonu: nagrania i rozmowa z wolontariuszem
```bash
pip install -r requirements.txt
ollama serve & ollama pull qwen3:4b             # bez modelu przycisk zwróci komunikat "Nie znaleziono modelu ..."
ollama pull $AGENT_MODEL                       # model agenta (domyślnie Qwen-9B-uncensored:latest), odprawa po ocenie
python data/scripts/make_demo_audio.py        # nagrania R1-R8 w data/audio (TTS); własne nagrania też działają
python backend/seed.py --reset                # dane demo (UWAGA: kasuje data/app.db)
python -m uvicorn backend.app.main:app --port 8000
cd dashboard && npm install && npm run dev     # http://localhost:5173
```
- **Zgłoszenia → „Nowe zgłoszenie”**: losowe nagranie → Whisper → LLM czyszczący + basal-omni (`BASAL_URL`) albo etykiety z LLM →
  reguły → wolontariusze → odprawa agenta (narzędzia przez API, groźne akcje tylko jako propozycja). Konkretne nagranie albo rozmowa wpisywana ręcznie: menu „Symuluj rozmowę”.
- **Wolontariusze → „Rozmowa z wolontariuszem”**: przykładowa rejestracja SMS, a zadanie tylko gdy wolontariusz pasuje do zgłoszenia.
- Bez modeli (awaryjnie): `BHL_SIM_AI=fallback` (słowa kluczowe, oznaczone w panelu jako plan B).
