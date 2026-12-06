"""Transkrybuje plik audio Whisperem i zapisuje wynik w bazie (przez backend/app/repo.py).
Użycie: python whisper/transcribe_to_db.py "data/audio/Test whisper.m4a"
Tworzy zgłoszenie (incidents, status 'nowe') i fragmenty (transcript_chunks), jeden na segment Whispera.
Cała rozmowa jest transkrybowana po zakończeniu; potem LLM czyszczący czyta repo.get_llm_input(id)."""
import sys, pathlib, argparse
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from faster_whisper import WhisperModel
from backend.app import db, repo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--model", default="small")
    ap.add_argument("--device", default="cpu", help="cpu | cuda (cuda wymaga cuBLAS/cuDNN 12)")
    a = ap.parse_args()
    path = pathlib.Path(a.audio).resolve()
    db.init()
    model = WhisperModel(a.model, device=a.device, compute_type="int8")
    segments, info = model.transcribe(str(path), language="pl", vad_filter=True)
    audio = str(path.relative_to(ROOT)) if ROOT in path.parents else str(path)
    texts = [s.text.strip() for s in segments if s.text.strip()]
    if not texts:
        sys.exit("Whisper nie rozpoznał mowy w pliku")
    incident_id = None
    for text in texts:
        res = repo.ingest_transcript(text, incident_id, source="call", audio_path=audio, actor="whisper")
        incident_id = res["incident_id"]
    print(f"incident_id={incident_id} fragmentów={len(texts)} czas_audio={info.duration:.1f}s")
    print(repo.get_transcript(incident_id))


if __name__ == "__main__":
    main()
