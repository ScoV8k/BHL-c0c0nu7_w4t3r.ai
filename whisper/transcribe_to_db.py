"""Transkrybuje plik audio Whisperem i zapisuje wynik w bazie (przez backend/app/repo.py).
Użycie: python whisper/transcribe_to_db.py "data/audio/Test whisper.m4a" [--chunk-s 30]
Tworzy rozmowę (calls) i fragmenty (transcript_chunks), jeden na segment Whispera."""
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
    call_id = repo.create_call(audio_path=str(path.relative_to(ROOT)) if ROOT in path.parents else str(path),
                               actor="whisper")
    n = 0
    for seq, s in enumerate(segments, start=1):
        repo.add_chunk(call_id, seq, s.text.strip(), actor="whisper")
        n += 1
    repo.end_call(call_id, actor="whisper")
    print(f"call_id={call_id} fragmentów={n} czas_audio={info.duration:.1f}s")
    print(repo.get_transcript(call_id))


if __name__ == "__main__":
    main()
