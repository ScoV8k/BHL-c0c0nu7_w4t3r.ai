"""Whisper: audio -> tekst. Interfejs: transcribe_chunk(path) -> str"""
from faster_whisper import WhisperModel

_model = None

def transcribe_chunk(path: str) -> str:
    global _model
    if _model is None:
        _model = WhisperModel("small", compute_type="int8")  # "medium" jeśli za słabo
    segments, _ = _model.transcribe(path, language="pl", vad_filter=True)
    return " ".join(s.text.strip() for s in segments)

if __name__ == "__main__":
    import sys; print(transcribe_chunk(sys.argv[1]))
