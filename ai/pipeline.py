"""Potok: fragment z Whispera (albo SMS) -> wstępne czyszczenie -> LLM -> scalenie pól -> basal-omni.

Każdy przebieg LLM dostaje całą dotychczasową transkrypcję (rozmowy 112 są krótkie)
i poprzedni wynik. Gdy w trakcie obliczeń przyjdą kolejne fragmenty, liczymy tylko
najnowszy stan, a pominięte numery trafiają do meta.skipped_seqs.
"""
import logging
import threading
import time
from datetime import datetime
from typing import Optional

from .basal import Classifier, NullClassifier
from .cleaner import Cleaner
from .precleaner import preclean
from .schemas import (
    BasalInput, CleanerOutput, LlmAddress, LlmVictims, Meta, PipelineResult, Source, Transcript, empty_fields,
)
from .state import CallState, merge_fields

log = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Pipeline:
    def __init__(self, cleaner: Optional[Cleaner] = None, classifier: Optional[Classifier] = None):
        self.cleaner = cleaner or Cleaner()
        self.classifier = classifier or NullClassifier()
        self._states: dict[int, CallState] = {}
        self._lock = threading.Lock()

    # ---- API
    def on_transcript(self, incident_id: Optional[int], text: str, source: Source = "call",
                      seq: int = 1) -> PipelineResult:
        """Cała rozmowa (albo SMS) naraz: jeden przebieg, bez pamiętania stanu.
        To tryb backendu: rozmowa jest transkrybowana po zakończeniu, a tekst daje
        repo.get_llm_input(incident_id). `seq` to liczba fragmentów w bazie."""
        st = CallState(incident_id=incident_id, source=source)
        pre = preclean(text)
        st.dropped.extend(pre.dropped)
        st.chunks[seq] = pre.text if pre.meaningful else ""
        return self._process(st, seq, [])

    def on_sms(self, phone: str, body: str, incident_id: Optional[int] = None) -> PipelineResult:
        """SMS obywatela: jeden przebieg."""
        log.info("SMS od %s", phone)
        return self.on_transcript(incident_id, body, source="sms")

    def on_chunk(self, incident_id: int, seq: int, text: str) -> Optional[PipelineResult]:
        """Tryb na żywo: nowy fragment rozmowy. Zwraca wynik albo None, gdy fragment wchłonął
        trwający przebieg (wynik pojawi się w tym przebiegu) lub gdy nie ma jeszcze nic do pokazania."""
        st = self._state(incident_id)
        pre = preclean(text)
        with st.data_lock:
            st.dropped.extend(pre.dropped)
            if not pre.meaningful:
                st.processed_seq = max(st.processed_seq, seq)
                return self._unchanged(st, seq, "empty_chunk")
            st.chunks[seq] = pre.text
        return self._drain(st)

    def result(self, incident_id: int) -> Optional[PipelineResult]:
        st = self._states.get(incident_id)
        return st.last if st else None

    def end_call(self, incident_id: int) -> Optional[PipelineResult]:
        with self._lock:
            st = self._states.pop(incident_id, None)
        return st.last if st else None

    # ---- wewnętrzne
    def _state(self, incident_id: int) -> CallState:
        with self._lock:
            if incident_id not in self._states:
                self._states[incident_id] = CallState(incident_id=incident_id)
            return self._states[incident_id]

    def _drain(self, st: CallState) -> Optional[PipelineResult]:
        result = None
        while True:
            if not st.run_lock.acquire(blocking=False):
                return result  # inny wątek właśnie liczy i podejmie ten fragment
            try:
                while True:
                    with st.data_lock:
                        target = st.max_seq
                        if target <= st.processed_seq:
                            break
                        skipped = [s for s in sorted(st.chunks) if st.processed_seq < s < target]
                    result = self._process(st, target, skipped)
            finally:
                st.run_lock.release()
            with st.data_lock:  # fragment mógł dojść między końcem pętli a zwolnieniem blokady
                if st.max_seq <= st.processed_seq:
                    return result

    def _unchanged(self, st: CallState, seq: int, flag: str) -> Optional[PipelineResult]:
        if st.last is None:
            return None
        return st.last.model_copy(update={"seq": seq, "flags": [flag], "created_at": _now()}, deep=True)

    def _process(self, st: CallState, target: int, skipped: list[int]) -> PipelineResult:
        with st.data_lock:
            transcript = st.raw_text()
            dropped = list(st.dropped)
        t0 = time.perf_counter()
        run = self.cleaner.run(transcript, st.last_output, st.source) if transcript else None
        latency = int((time.perf_counter() - t0) * 1000)
        meta = Meta(
            model=self.cleaner.model, latency_ms=latency,
            attempts=run.attempts if run else 0, skipped_seqs=skipped,
        )
        flags = list(run.flags) if run else ["empty_chunk"]

        if run is None or run.output is None:
            if st.last is not None:
                result = st.last.model_copy(
                    update={"seq": target, "flags": flags + ["kept_previous_state"], "meta": meta, "created_at": _now()},
                    deep=True,
                )
            else:
                result = PipelineResult(
                    incident_id=st.incident_id, seq=target, source=st.source, revision=st.revision, created_at=_now(),
                    transcript=Transcript(raw=transcript, clean_text="", dropped=dropped),
                    summary="", fields=empty_fields(), flags=flags, meta=meta,
                )
        else:
            out = run.output
            fields, merge_flags = merge_fields(st.last.fields if st.last else None, out, transcript, target)
            st.revision += 1
            basal_input = BasalInput(
                incident_id=st.incident_id, seq=target, source=st.source, text=out.clean_text, summary=out.summary,
                fields={"address": fields.address.value, "victims": fields.victims.value},
            )
            try:
                labels = self.classifier.classify(basal_input)
            except Exception as e:  # basal nie może zatrzymać potoku
                log.error("basal-omni: %s", e)
                labels, merge_flags = {}, merge_flags + ["basal_error"]
            # Dwa źródła liczby osób: cleaner (z cytatem) i basal. Różnicę tylko zgłaszamy; wybór należy do reguł.
            pos = labels.get("injured_people")
            if pos is not None and fields.victims.value is not None and pos.value != fields.victims.value:
                merge_flags = merge_flags + ["victims_basal_mismatch"]
            result = PipelineResult(
                incident_id=st.incident_id, seq=target, source=st.source, revision=st.revision, created_at=_now(),
                transcript=Transcript(raw=transcript, clean_text=out.clean_text, dropped=dropped),
                summary=out.summary, fields=fields, missing=out.missing, flags=flags + merge_flags,
                basal_input=basal_input, labels=labels, meta=meta,
            )
            # Poprzedni wynik dla kolejnego przebiegu to stan po scaleniu, nie surowa odpowiedź modelu.
            st.last_output = CleanerOutput(
                clean_text=out.clean_text, summary=out.summary, missing=out.missing,
                address=LlmAddress(**fields.address.model_dump(include={"value", "kind", "detail", "quote"})),
                victims=LlmVictims(**fields.victims.model_dump(include={"value", "quote"})),
            )

        with st.data_lock:
            st.processed_seq = max(st.processed_seq, target)
            st.last = result
        return result
