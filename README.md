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
ollama serve & ollama pull qwen3:4b             # bez modelu przycisk zwróci komunikat "Nie znaleziono modelu ..."
python data/scripts/make_demo_audio.py        # nagrania R1-R8 w data/audio (TTS); własne nagrania też działają
python backend/seed.py --reset                # dane demo (UWAGA: kasuje data/app.db)
python -m uvicorn backend.app.main:app --port 8000
cd dashboard && npm install && npm run dev     # http://localhost:5173
```
- **Zgłoszenia → „Nowe zgłoszenie”**: losowe nagranie → Whisper → LLM czyszczący + basal-omni (`BASAL_URL`) albo etykiety z LLM →
  reguły → wolontariusze. Konkretne nagranie albo rozmowa wpisywana ręcznie: menu „Symuluj rozmowę”.
- **Wolontariusze → „Rozmowa z wolontariuszem”**: przykładowa rejestracja SMS, a zadanie tylko gdy wolontariusz pasuje do zgłoszenia.
- Bez modeli (awaryjnie): `BHL_SIM_AI=fallback` (słowa kluczowe, oznaczone w panelu jako plan B).
