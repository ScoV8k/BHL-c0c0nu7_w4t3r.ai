"""Whisper na żywo dla dashboardu: mikrofon w przeglądarce -> fragment audio -> tekst -> POST /ingest/transcript.

  python -m whisper.live_server [--port 8001] [--api http://127.0.0.1:8000] [--model small] [--device cpu]

Dashboard nagrywa rozmowę i tnie ją na fragmenty przy pauzach w mowie. Każdy fragment to surowe PCM:
16 kHz, mono, int16 little-endian (bez nagłówka, więc nie trzeba ffmpeg ani dekodowania webm).
Serwer transkrybuje fragment i wysyła tekst do backendu tą samą ścieżką co whisper/transcribe_to_db.py
(jedna ścieżka zapisu). Etykiety liczy potok AI (ai/worker.py), gdy rozmowa ucichnie, a reguły backend.

Endpointy (dashboard woła je przez proxy Vite /whisper):
  GET  /health                               -> {"ok": true, "model": "small", "ready": bool}
  POST /chunk?incident_id=<id|pusty>         -> {"incident_id", "seq", "text"} albo {"incident_id", "text": ""} (cisza)
Token agenta do backendu: BHL_AGENT_TOKEN (jak w transcribe_to_db.py). Logi na stderr.
"""
import argparse
import logging
import os
import sys
import threading
import time
from typing import Callable, Optional

import httpx
from fastapi import FastAPI, HTTPException, Request

from ai.precleaner import remove_hallucinations

log = logging.getLogger("whisper.live")
SAMPLE_RATE = 16000
MAX_SECONDS = 30                      # dłuższy fragment to błąd po stronie przeglądarki
MIN_SECONDS = 0.3


def auth_headers() -> dict:
    token = os.environ.get("BHL_AGENT_TOKEN")
    return {"X-Role": "agent", "X-Token": token} if token else {}


class WhisperTranscriber:
    """faster-whisper ładowany raz (przy pierwszym fragmencie albo przez warmup()); jeden fragment naraz."""

    def __init__(self, model: str = "small", device: str = "cpu"):
        self.model_name, self.device = model, device
        self._model = None
        self.error: Optional[str] = None      # model się nie załadował (np. brak faster-whisper)
        self._lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return self._model is not None

    def warmup(self):
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel     # ciężki import dopiero tutaj
                    t = time.perf_counter()
                    self._model = WhisperModel(self.model_name, device=self.device, compute_type="int8")
                    self.error = None
                    log.info("model %s gotowy w %.1f s", self.model_name, time.perf_counter() - t)
                except Exception as e:                       # noqa: BLE001 - zgłaszamy w /health, nie wywracamy serwera
                    self.error = f"{type(e).__name__}: {e}"
                    log.error("Whisper nie wstał: %s", self.error)
                    raise

    def __call__(self, pcm: bytes) -> str:
        import numpy as np
        self.warmup()
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        with self._lock:
            segments, _ = self._model.transcribe(audio, language="pl", vad_filter=True, beam_size=1,
                                                 condition_on_previous_text=False)
            return " ".join(s.text.strip() for s in segments).strip()


def clean(text: str) -> str:
    """Bez halucynacji Whispera na ciszy ('Dziękuję za obejrzenie' itp.) i zbędnych spacji."""
    text, _ = remove_hallucinations(text)
    return " ".join(text.split()).strip(" .,")


def create_app(transcribe: Callable[[bytes], str], api: httpx.Client) -> FastAPI:
    app = FastAPI(title="Whisper na żywo")

    @app.get("/health")
    def health():
        error = getattr(transcribe, "error", None)
        return {"ok": error is None, "model": getattr(transcribe, "model_name", "test"),
                "ready": getattr(transcribe, "ready", True), "error": error}

    @app.post("/chunk")
    async def chunk(request: Request, incident_id: Optional[int] = None):
        pcm = await request.body()
        seconds = len(pcm) / 2 / SAMPLE_RATE
        if len(pcm) % 2 or seconds > MAX_SECONDS:
            raise HTTPException(422, f"oczekiwane PCM int16 16 kHz mono, do {MAX_SECONDS} s")
        if seconds < MIN_SECONDS:
            return {"incident_id": incident_id, "text": ""}
        t = time.perf_counter()
        text = clean(transcribe(pcm))
        log.info("fragment %.1f s -> %.1f s: %r", seconds, time.perf_counter() - t, text)
        if not text:
            return {"incident_id": incident_id, "text": ""}
        # Ta sama ścieżka zapisu co transcribe_to_db.py: pierwszy fragment bez incident_id zakłada zgłoszenie.
        r = api.post("/ingest/transcript", json={"text": text, "incident_id": incident_id, "source": "call"})
        if r.status_code >= 400:
            raise HTTPException(r.status_code, f"backend: {r.text}")
        out = r.json()
        return {"incident_id": out["incident_id"], "seq": out.get("seq"), "text": text}

    return app


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8001)
    ap.add_argument("--api", default=os.environ.get("BHL_API", "http://127.0.0.1:8000"))
    ap.add_argument("--model", default=os.environ.get("WHISPER_MODEL", "small"))
    ap.add_argument("--device", default="cpu", help="cpu | cuda")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    import uvicorn
    transcriber = WhisperTranscriber(a.model, a.device)
    def warm():                                   # model ładuje się, zanim padnie pierwsze słowo
        try:
            transcriber.warmup()
        except Exception:                         # noqa: BLE001 - błąd jest już w transcriber.error i w logu
            pass
    threading.Thread(target=warm, daemon=True).start()
    api = httpx.Client(base_url=a.api.rstrip("/"), headers=auth_headers(), timeout=30)
    uvicorn.run(create_app(transcriber, api), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
