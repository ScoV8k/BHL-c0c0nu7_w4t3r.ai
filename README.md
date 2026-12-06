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

## Demo: pełny workflow z dashboardu
```bash
pip install -r requirements.txt
python data/scripts/make_demo_audio.py        # nagrania R1-R8 w data/audio (TTS); własne nagrania też działają
python backend/seed.py --reset                # dane demo (UWAGA: kasuje data/app.db)
python -m uvicorn backend.app.main:app --port 8000
cd dashboard && npm install && npm run dev     # http://localhost:5173
```
- **Zgłoszenia → „Nowe zgłoszenie”**: losowe nagranie → Whisper → LLM czyszczący i basal-omni (bez Ollamy: plan B na słowach
  kluczowych) → reguły → powiadomienie wolontariuszy. Konkretne nagranie albo rozmowa wpisywana ręcznie: menu „Symuluj rozmowę”.
- **Wolontariusze → „Rozmowa z wolontariuszem”**: przykładowa rozmowa SMS (START, zgoda, quiz, profil), potem zadanie: powiadomienie,
  TAK, KONIEC.
- Z modelem: `ollama serve` + `ollama pull qwen3:4b`; basal-omni: `BASAL_URL=http://127.0.0.1:<port>`.
