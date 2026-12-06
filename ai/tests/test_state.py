from ai.schemas import CleanerOutput
from ai.state import merge_fields, quote_found

from .conftest import llm_json

T = "halo sąsiad leży na klatce gdzie pani jest długa dwanaście drugie piętro"


def out(**kw) -> CleanerOutput:
    return CleanerOutput.model_validate_json(llm_json(**kw))


def test_quote_found_ignores_case_and_punctuation():
    assert quote_found("Długa dwanaście, drugie piętro", T)
    assert not quote_found("Polna 5", T)
    assert not quote_found(None, T)


def test_new_verified_address_is_ok():
    f, flags = merge_fields(None, out(address="Długa 12", quote="długa dwanaście"), T, seq=2)
    assert f.address.status == "ok" and f.address.since_seq == 2 and flags == []


def test_address_without_quote_is_flagged():
    f, flags = merge_fields(None, out(address="Polna 5", quote="polna pięć"), T, seq=2)
    assert f.address.value == "Polna 5" and f.address.status == "do_sprawdzenia"
    assert "address_quote_not_found" in flags


def test_known_address_survives_silent_chunk():
    f1, _ = merge_fields(None, out(address="Długa 12", quote="długa dwanaście"), T, seq=2)
    f2, _ = merge_fields(f1, out(address=None), T, seq=3)
    assert f2.address.value == "Długa 12" and f2.address.since_seq == 2


def test_unverified_change_does_not_replace_verified_address():
    f1, _ = merge_fields(None, out(address="Długa 12", quote="długa dwanaście"), T, seq=2)
    f2, flags = merge_fields(f1, out(address="Krótka 3", quote="krótka trzy"), T, seq=3)
    assert f2.address.value == "Długa 12" and f2.address.status == "ok"
    assert "address_quote_not_found" in flags


def test_verified_address_correction_is_taken_but_flagged():
    t = T + " przepraszam długa czternaście"
    f1, _ = merge_fields(None, out(address="Długa 12", quote="długa dwanaście"), t, seq=2)
    f2, flags = merge_fields(f1, out(address="Długa 14", quote="długa czternaście"), t, seq=3)
    assert f2.address.value == "Długa 14" and f2.address.status == "do_sprawdzenia" and f2.address.since_seq == 3
    assert "address_conflict" in flags


def test_victims_unknown_keeps_previous_and_change_updates_since_seq():
    f1, _ = merge_fields(None, out(victims="1", vquote="sąsiad leży"), T, seq=1)
    f2, _ = merge_fields(f1, out(victims="unknown"), T, seq=2)
    assert f2.victims.value == "1" and f2.victims.since_seq == 1
    t = T + " jest ich chyba trzech"
    f3, _ = merge_fields(f2, out(victims="2-4", vquote="jest ich chyba trzech"), t, seq=3)
    assert f3.victims.value == "2-4" and f3.victims.status == "ok" and f3.victims.since_seq == 3
