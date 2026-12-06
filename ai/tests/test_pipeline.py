import threading

from ai.pipeline import Pipeline
from ai.schemas import Label

from .conftest import llm_json

ADDR = llm_json(address="Długa 12", quote="długa 12", victims="1", vquote="sąsiad leży",
                clean_text="Sąsiad leży na klatce. Ul. Długa 12.", summary="Mężczyzna leży na klatce, Długa 12.")


def test_full_flow_builds_result_and_basal_input(make_cleaner):
    cleaner, client = make_cleaner([llm_json(victims="1", vquote="sąsiad leży"), ADDR])
    pipe = Pipeline(cleaner=cleaner)
    r1 = pipe.on_chunk(7, 1, "halo halo sąsiad leży na klatce")
    r2 = pipe.on_chunk(7, 2, "długa dwanaście drugie piętro")
    assert (r1.revision, r2.revision) == (1, 2)
    assert r2.transcript.raw == "halo sąsiad leży na klatce długa 12 drugie piętro"
    assert r2.fields.address.value == "Długa 12" and r2.fields.address.status == "ok"
    assert r2.fields.victims.since_seq == 1
    assert r2.basal_input.model_dump() == {
        "incident_id": 7, "seq": 2, "source": "call", "text": "Sąsiad leży na klatce. Ul. Długa 12.",
        "summary": "Mężczyzna leży na klatce, Długa 12.", "fields": {"address": "Długa 12", "victims": "1"},
    }
    assert r2.labels == {} and r2.meta.model == "fake"
    # drugi przebieg dostaje stan po scaleniu jako POPRZEDNI WYNIK
    assert '"victims":{"value":"1"' in client.calls[1]["messages"][1]["content"]


def test_classifier_labels_are_attached(make_cleaner):
    class Basal:
        def classify(self, inp):
            assert inp.fields["address"] == "Długa 12"
            return {"zagrozenie_zycia": Label(value=True, confidence=0.87)}

    cleaner, _ = make_cleaner([ADDR])
    r = Pipeline(cleaner=cleaner, classifier=Basal()).on_chunk(1, 1, "sąsiad leży długa dwanaście")
    assert r.labels["zagrozenie_zycia"].confidence == 0.87


def test_classifier_error_does_not_stop_pipeline(make_cleaner):
    class Broken:
        def classify(self, inp):
            raise RuntimeError("basal padł")

    cleaner, _ = make_cleaner([ADDR])
    r = Pipeline(cleaner=cleaner, classifier=Broken()).on_chunk(1, 1, "sąsiad leży długa dwanaście")
    assert "basal_error" in r.flags and r.summary


def test_llm_failure_keeps_previous_state(make_cleaner):
    cleaner, _ = make_cleaner([ADDR, ConnectionError("padło")])
    pipe = Pipeline(cleaner=cleaner)
    pipe.on_chunk(1, 1, "sąsiad leży długa dwanaście")
    r = pipe.on_chunk(1, 2, "oddycha chrapliwie")
    assert r.seq == 2 and r.revision == 1 and r.fields.address.value == "Długa 12"
    assert r.flags == ["llm_unavailable", "kept_previous_state"]


def test_empty_chunk_skips_llm(make_cleaner):
    cleaner, client = make_cleaner([ADDR])
    pipe = Pipeline(cleaner=cleaner)
    assert pipe.on_chunk(1, 1, "Dziękuję za obejrzenie.") is None
    pipe.on_chunk(1, 2, "sąsiad leży długa dwanaście")
    r = pipe.on_chunk(1, 3, "[MUZYKA]")
    assert r.flags == ["empty_chunk"] and r.seq == 3 and len(client.calls) == 1
    assert r.transcript.dropped == ["Dziękuję za obejrzenie."]


def test_sms(make_cleaner):
    sms = llm_json(address="Wał Miedzeszyński 401", quote="wał miedzeszyński 401", victims="0", vquote="nikt nie jest ranny")
    cleaner, client = make_cleaner([sms])
    r = Pipeline(cleaner=cleaner).on_sms("+48500100200", "Zalało piwnicę, Wał Miedzeszyński 401, nikt nie jest ranny")
    assert r.source == "sms" and r.incident_id is None and r.fields.victims.value == "0"
    assert "SMS od obywatela" in client.calls[0]["messages"][1]["content"]


def test_chunks_arriving_during_run_are_coalesced(make_cleaner):
    gate = threading.Event()
    cleaner, client = make_cleaner([ADDR], gate=gate)
    pipe = Pipeline(cleaner=cleaner)
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("r", pipe.on_chunk(1, 1, "sąsiad leży")))
    t.start()
    assert client.entered.wait(2)
    assert pipe.on_chunk(1, 2, "długa dwanaście") is None   # wchłonięty przez trwający przebieg
    assert pipe.on_chunk(1, 3, "drugie piętro") is None
    gate.set()
    t.join(5)
    r = box["r"]
    assert r.seq == 3 and r.meta.skipped_seqs == [2] and len(client.calls) == 2
    assert pipe.result(1).seq == 3
