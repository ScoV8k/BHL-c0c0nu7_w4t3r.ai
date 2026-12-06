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
z modelem `qwen3:4b` i zainstalowanego basal-serve (`basal/README.md`).
