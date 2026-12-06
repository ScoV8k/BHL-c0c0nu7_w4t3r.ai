"""Uruchomienie potoku z terminala.

  python -m ai.cli --text data/eval/b_zaslabniecie.json   # fragmenty z pliku eval albo .txt (linia = fragment)
  python -m ai.cli --audio data/audio/rozmowa.wav --window 8
  python -m ai.cli --sms "Zalało piwnicę, Wał Miedzeszyński 401, nikt nie jest ranny"
  python -m ai.cli --incident 14                          # rozmowa z bazy (repo.get_llm_input)
  python -m ai.cli --incident 14 --api http://localhost:8000 --send   # zapisz wynik w backendzie (token: BHL_AGENT_TOKEN)
  python -m ai.worker --api http://localhost:8000                   # w tle: po rozmowie i SMS-ie sam uruchamia potok

Wyniki (PipelineResult) idą na stdout jako JSON, logi na stderr.
"""
import argparse
import json
import logging
import sys
from pathlib import Path

from .cleaner import Cleaner
from .pipeline import Pipeline


def load_chunks(path: str) -> list[str]:
    p = Path(path)
    if p.suffix == ".json":
        return json.loads(p.read_text(encoding="utf-8"))["chunks"]
    return [line.strip() for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def audio_chunks(path: str, window: float) -> list[str]:
    """Segmenty Whispera grupowane w okna czasowe, jak przy transkrypcji na żywo."""
    from whisper.transcribe import transcribe_segments

    chunks, current, start = [], [], 0.0
    for s, e, text in transcribe_segments(path):
        if current and e - start > window:
            chunks.append(" ".join(current))
            current, start = [], s
        current.append(text)
    if current:
        chunks.append(" ".join(current))
    return chunks


def main() -> int:
    ap = argparse.ArgumentParser(description="LLM czyszczący: transkrypcja -> streszczenie i pola")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="plik .txt (linia = fragment) albo .json z data/eval")
    src.add_argument("--audio", help="nagranie rozmowy")
    src.add_argument("--sms", help="treść SMS obywatela")
    src.add_argument("--incident", type=int, help="zgłoszenie z bazy: cała rozmowa naraz")
    ap.add_argument("--api", help="adres backendu; bez niego --incident czyta bazę przez repo")
    ap.add_argument("--send", action="store_true", help="z --incident: wyślij wynik na POST /incidents/{id}/evaluate")
    ap.add_argument("--window", type=float, default=8.0, help="długość fragmentu audio w sekundach")
    ap.add_argument("--model", help="nadpisuje CLEANER_MODEL")
    ap.add_argument("--final", action="store_true", help="wypisz tylko wynik po ostatnim fragmencie")
    ap.add_argument("--basal", action="store_true", help="klasyfikuj basal-omni (serwer basal-serve, BASAL_URL)")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    cleaner = Cleaner(model=args.model) if args.model else Cleaner()
    classifier = None
    if args.basal:
        from .basal import BasalOmni

        classifier = BasalOmni()
    pipe = Pipeline(cleaner=cleaner, classifier=classifier)

    if args.incident is not None:
        from .backend_io import clean_incident, evaluate_payload, send_evaluation

        res = clean_incident(args.incident, pipe, args.api)
        print(res.model_dump_json(indent=2))
        if args.send:
            if not args.api:
                ap.error("--send wymaga --api (zapis tylko przez API backendu)")
            out = send_evaluation(args.incident, res, args.api)
            logging.info("wysłano na POST /incidents/%d/evaluate, status zgłoszenia: %s", args.incident, (out.get("rules") or {}).get("priority"))
        else:
            logging.info("POST /incidents/%d/evaluate (nie wysłano, dodaj --send): %s", args.incident, evaluate_payload(res))
        return 0

    if args.sms:
        print(pipe.on_sms("+48000000000", args.sms).model_dump_json(indent=2))
        return 0

    chunks = load_chunks(args.text) if args.text else audio_chunks(args.audio, args.window)
    last = None
    for seq, text in enumerate(chunks, start=1):
        logging.info("fragment %d: %s", seq, text)
        res = pipe.on_chunk(incident_id=1, seq=seq, text=text)
        if res is None:
            continue
        last = res
        if not args.final:
            print(res.model_dump_json(indent=2))
        logging.info("seq %d: %d ms, flagi %s", seq, res.meta.latency_ms, res.flags)
    if args.final and last:
        print(last.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
