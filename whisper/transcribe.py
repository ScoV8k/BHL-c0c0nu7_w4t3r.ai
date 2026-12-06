"""Whisper: audio -> tekst.
Interfejs: transcribe_chunk(path) -> str
           transcribe_segments(path) -> [(start_s, end_s, text)]  (do symulacji rozmowy na żywo)"""
from faster_whisper import WhisperModel

_model = None


def _get_model():
    global _model
    if _model is None:
        _model = WhisperModel("small", compute_type="int8")  # "medium" jeśli za słabo
    return _model


def transcribe_segments(path: str) -> list[tuple[float, float, str]]:
    segments, _ = _get_model().transcribe(path, language="pl", vad_filter=True)
    return [(s.start, s.end, s.text.strip()) for s in segments]


def transcribe_chunk(path: str) -> str:
    return " ".join(t for _, _, t in transcribe_segments(path))


if __name__ == "__main__":
    import sys; print(transcribe_chunk(sys.argv[1]))
