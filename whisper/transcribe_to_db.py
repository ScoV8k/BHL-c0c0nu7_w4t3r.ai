"""Transkrybuje plik audio Whisperem i wysyła wynik do API (POST /ingest/transcript), czyli jedyną ścieżką zapisu.
Użycie: python whisper/transcribe_to_db.py "data/audio/Test whisper.m4a"
Wymaga działającego API (serwer uvicorn z aplikacją FastAPI). Adres: zmienna BHL_API (domyślnie http://127.0.0.1:8000).
Gdy API działa z tokenami, ustaw BHL_AGENT_TOKEN: skrypt wyśle go jako X-Role: agent / X-Token.
Tworzy zgłoszenie (status 'nowe') i fragmenty transkrypcji, jeden na segment Whispera.
Cała rozmowa jest transkrybowana po zakończeniu; potem LLM czyszczący czyta GET /incidents/{id}/llm_input."""
import argparse, os, pathlib, sys
import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = os.environ.get("BHL_API", "http://127.0.0.1:8000").rstrip("/")


def auth_headers():
    token = os.environ.get("BHL_AGENT_TOKEN")
    return {"X-Role": "agent", "X-Token": token} if token else {}


def send(api, texts, audio):
    """Wysyła fragmenty do POST /ingest/transcript; zwraca (incident_id, tekst z GET /incidents/{id}).
    `api`: httpx.Client z base_url (w testach TestClient)."""
    incident_id = None
    for text in texts:
        r = api.post("/ingest/transcript", json={"text": text, "incident_id": incident_id,
                                                 "source": "call", "audio_path": audio})
        r.raise_for_status()
        incident_id = r.json()["incident_id"]
    inc = api.get(f"/incidents/{incident_id}")
    inc.raise_for_status()
    return incident_id, " ".join(inc.json()["transcript"])


def main():
    from faster_whisper import WhisperModel          # ciężki import tylko przy faktycznej transkrypcji
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--model", default="small")
    ap.add_argument("--device", default="cpu", help="cpu | cuda (cuda wymaga cuBLAS/cuDNN 12)")
    a = ap.parse_args()
    path = pathlib.Path(a.audio).resolve()
    model = WhisperModel(a.model, device=a.device, compute_type="int8")
    segments, info = model.transcribe(str(path), language="pl", vad_filter=True)
    audio = str(path.relative_to(ROOT)) if ROOT in path.parents else str(path)
    texts = [s.text.strip() for s in segments if s.text.strip()]
    if not texts:
        sys.exit("Whisper nie rozpoznał mowy w pliku")
    with httpx.Client(base_url=API, timeout=30, headers=auth_headers()) as api:
        incident_id, transcript = send(api, texts, audio)
    print(f"incident_id={incident_id} fragmentów={len(texts)} czas_audio={info.duration:.1f}s")
    print(transcript)


if __name__ == "__main__":
    main()
