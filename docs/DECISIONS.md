# Decyzje i użyte zbiory danych
(dopisujemy na bieżąco: co wybraliśmy i dlaczego, skąd dane - wymagane w dokumentacji)

## Poprawki z przeglądu (branch review-fixes)
- Tożsamość żądania (PoC): nagłówki `X-Role` (operator|agent), `X-Token`, `X-Operator`; tokeny w env `BHL_OPERATOR_TOKEN`
  i `BHL_AGENT_TOKEN`. Bez ustawionych tokenów tryb deweloperski (jak dotąd). Z tokenami: zgoda człowieka i `source=operator`
  tylko od operatora, `actor`/`author`/`approved_by` ustala serwer. Tokeny są współdzielone, bez wygasania: wystarczy na demo.
- Odrzucone akcje (403/404/409/422) trafiają do `audit_log` z `reason="odrzucone"` i `result.error`.
- Baza: tryb WAL, `busy_timeout`, `BEGIN IMMEDIATE` przy zapisach na zgłoszeniu, `_bump` z warunkiem na wersję.
- Treść SMS zadania: `backend/config/sms_warnings.yaml` (ostrzeżenia wg rodzaju, nazwy rodzajów po polsku).
- Whisper (`whisper/transcribe_to_db.py`) pisze tylko przez `POST /ingest/transcript` (adres: `BHL_API`).
- Pętla wygaszania braku odpowiedzi w tle: `BHL_EXPIRE_LOOP` (domyślnie włączona; `0` wyłącza), `BHL_EXPIRE_INTERVAL` (domyślnie 30 s).
- `close_incident` zawsze wymaga zgody człowieka; wyjątek tylko `by_volunteer_sms=True` (KONIEC, scenariusze 1 i 3).
- `EXTRA_CANDIDATES = 0` zostaje (decyzja zespołu, commit 686a4b5).
