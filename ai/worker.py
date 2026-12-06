"""Proces w tle: po rozmowie albo SMS-ie uruchamia potok AI i zapisuje wynik w backendzie.

  python -m ai.worker --api http://localhost:8000 [--basal | --llm-labels] [--interval 3]

--basal: kategorie z basal-omni (BASAL_URL). --llm-labels: bez basala kategorie z tego samego LLM w Ollamie
(wymuszony JSON, pewność 0,5, więc wszystkie „do sprawdzenia”). Bez żadnej z flag: tylko streszczenie, bez kategorii.

Co `interval` sekund pyta backend o zgłoszenia. Zgłoszenie jest przetwarzane, gdy ma nową treść (zmieniła się liczba
fragmentów od ostatniego przebiegu) i przez jeden cykl nic nie dochodziło (rozmowa ucichła). Zgłoszenia, które już mają streszczenie
(z poprzedniego uruchomienia), nie są liczone od nowa, dopóki nie dojdzie treść. Zamknięte i anulowane pomijamy. Token: BHL_AGENT_TOKEN.
Logi na stderr.
"""
import argparse
import logging
import sys
import time

from .backend_io import http_client, process_incident
from .pipeline import Pipeline

log = logging.getLogger(__name__)
TERMINAL = ("zakonczone", "anulowane")


class Worker:
    def __init__(self, http, pipeline=None, process=process_incident):
        self.http, self.pipeline, self.process = http, pipeline or Pipeline(), process
        self.done: dict[int, int] = {}          # id -> liczba fragmentów w ostatnim udanym przebiegu
        self.last_seen: dict[int, int] = {}     # id -> liczba fragmentów w poprzednim cyklu

    def tick(self) -> list[int]:
        """Jeden cykl. Zwraca id zgłoszeń przetworzonych w tym cyklu."""
        resp = self.http.get("/incidents")
        resp.raise_for_status()
        processed = []
        for inc in resp.json():
            iid = inc["id"]
            if inc["status"] in TERMINAL:
                continue
            data = self.http.get(f"/incidents/{iid}/llm_input")
            data.raise_for_status()
            n = data.json()["chunks"]
            if iid not in self.done and inc.get("summary"):
                self.done[iid] = n                  # zgłoszenie z poprzedniego uruchomienia: nie liczymy od nowa
            quiet = self.last_seen.get(iid) == n
            self.last_seen[iid] = n
            if n == 0 or self.done.get(iid) == n or not quiet:
                continue
            try:
                self.process(iid, self.pipeline, http=self.http)
                self.done[iid] = n
                processed.append(iid)
            except Exception:                       # jedno zgłoszenie nie zatrzymuje reszty; ponowimy w następnym cyklu
                log.exception("zgłoszenie %s: przetwarzanie nie powiodło się", iid)
        return processed


def main() -> int:
    ap = argparse.ArgumentParser(description="Potok AI w tle: nowe rozmowy i SMS-y -> backend")
    ap.add_argument("--api", required=True, help="adres backendu")
    ap.add_argument("--interval", type=float, default=3.0)
    ap.add_argument("--basal", action="store_true")
    ap.add_argument("--llm-labels", action="store_true", help="bez basala: etykiety z LLM w Ollamie (do sprawdzenia)")
    ap.add_argument("--once", action="store_true", help="jeden cykl i koniec")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    classifier = None
    if args.basal:
        from .basal import BasalOmni

        classifier = BasalOmni()
    elif args.llm_labels:
        from .basal import OllamaLabels

        classifier = OllamaLabels()
    w = Worker(http_client(args.api), Pipeline(classifier=classifier))
    while True:
        try:
            done = w.tick()
            if done:
                log.info("przetworzono zgłoszenia %s", done)
        except Exception:
            log.exception("cykl nie powiódł się")
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
