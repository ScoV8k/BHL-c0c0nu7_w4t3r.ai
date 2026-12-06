"""Ocena LLM czyszczącego na zestawie z data/eval: trafność adresu i liczby osób oraz czasy.

  python -m ai.eval                       # model z CLEANER_MODEL (domyślnie qwen3:4b)
  python -m ai.eval --model gemma3:4b     # porównanie z innym modelem
  python -m ai.eval --mode live           # fragment po fragmencie zamiast całej rozmowy

Każdy plik .json: {"name", "source": "call"|"sms", "chunks": [...],
                   "expected": {"address": "Długa 12" | null, "victims": "0"|"1"|"2-5"|"6+"|null}}
"""
import argparse
import json
import logging
import statistics
import sys
from pathlib import Path

from .cleaner import Cleaner
from .pipeline import Pipeline
from .state import normalize

EVAL_DIR = Path(__file__).resolve().parents[1] / "data" / "eval"


def address_ok(got, expected) -> bool:
    if expected is None:
        return got is None
    return got is not None and normalize(expected) in normalize(got)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--dir", default=str(EVAL_DIR))
    ap.add_argument("--mode", choices=["full", "live"], default="full",
                    help="full: cała rozmowa naraz, jak z get_llm_input (domyślnie); live: fragment po fragmencie")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)

    cleaner = Cleaner(model=args.model) if args.model else Cleaner()
    files = sorted(Path(args.dir).glob("*.json"))
    rows, latencies, addr_hits, vic_hits = [], [], 0, 0
    for f in files:
        case = json.loads(f.read_text(encoding="utf-8"))
        pipe = Pipeline(cleaner=cleaner)
        if case.get("source") == "sms" or args.mode == "full":
            # tak jak repo.get_llm_input: fragmenty sklejone spacją
            res = pipe.on_transcript(1, " ".join(case["chunks"]), case.get("source", "call"), seq=len(case["chunks"]))
            latencies.append(res.meta.latency_ms)
        else:
            res = None
            for seq, text in enumerate(case["chunks"], start=1):
                r = pipe.on_chunk(incident_id=1, seq=seq, text=text)
                if r is not None:
                    res = r
                    latencies.append(r.meta.latency_ms)
        exp = case["expected"]
        a_ok = address_ok(res.fields.address.value, exp["address"])
        v_ok = res.fields.victims.value == exp["victims"]
        addr_hits += a_ok
        vic_hits += v_ok
        rows.append((case["name"], res.fields.address.value, exp["address"], a_ok,
                     res.fields.victims.value, exp["victims"], v_ok, res.flags, res.summary))

    print(f"Model: {cleaner.model}   tryb: {args.mode}   przypadków: {len(files)}\n")
    for name, ag, ae, aok, vg, ve, vok, flags, summary in rows:
        print(f"{'OK ' if aok and vok else 'ŹLE'} {name}")
        print(f"     adres: {ag!r} (oczekiwano {ae!r}) {'✓' if aok else '✗'}")
        print(f"     osoby: {vg!r} (oczekiwano {ve!r}) {'✓' if vok else '✗'}")
        print(f"     flagi: {flags}")
        print(f"     streszczenie: {summary}")
    n = len(files) or 1
    print(f"\nAdres: {addr_hits}/{len(files)} ({addr_hits / n:.0%})   Osoby: {vic_hits}/{len(files)} ({vic_hits / n:.0%})")
    if latencies:
        lat = sorted(latencies)
        p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
        print(f"Czas na przebieg: mediana {statistics.median(lat):.0f} ms, p95 {p95} ms, max {lat[-1]} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
