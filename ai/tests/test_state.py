from ai.schemas import CleanerOutput
from ai.state import address_hesitation, merge_fields, quote_found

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


def test_victims_null_keeps_previous_and_change_updates_since_seq():
    f1, _ = merge_fields(None, out(victims="1", vquote="sąsiad leży"), T, seq=1)
    f2, _ = merge_fields(f1, out(victims=None), T, seq=2)
    assert f2.victims.value == "1" and f2.victims.since_seq == 1
    t = T + " jest ich chyba trzech"
    f3, _ = merge_fields(f2, out(victims="2-5", vquote="jest ich chyba trzech"), t, seq=3)
    assert f3.victims.value == "2-5" and f3.victims.status == "ok" and f3.victims.since_seq == 3


def test_number_corrections():
    from ai.state import number_corrections
    assert number_corrections("grochowska 240 nie przepraszam 214 sąsiadka")[0] == {"240": "214"}
    assert number_corrections("marszałkowska 10 przepraszam nie 10 tylko 14")[0] == {"10": "14"}
    assert number_corrections("długa 5, pomyliłem się, 7a")[0] == {"5": "7a"}
    assert number_corrections("długa 12 a potem 3 piętro ma 80 lat")[0] == {}
    assert number_corrections("numer 240 przepraszam 214 nie 214 tylko 241")[0] == {"240": "241", "214": "241"}


def test_address_before_correction_is_fixed_and_flagged():
    t = "czuć gaz gdzie pan jest grochowska 240 nie przepraszam 214 sąsiadka nie otwiera"
    f, flags = merge_fields(None, out(address="Grochowska 240", quote="grochowska 240"), t, seq=4)
    assert f.address.value == "Grochowska 214" and f.address.status == "do_sprawdzenia"
    assert f.address.quote == "240 nie przepraszam 214"
    assert "address_corrected" in flags and "address_conflict" in flags


def test_correct_address_after_self_correction_needs_confirmation():
    t = "grochowska 240 nie przepraszam 214"
    f, flags = merge_fields(None, out(address="Grochowska 214", quote="przepraszam 214"), t, seq=4)
    assert f.address.value == "Grochowska 214" and f.address.status == "do_sprawdzenia"
    assert flags == ["address_uncertain"]


def test_street_name_hesitation_flags_address():
    t = "na grochowskiej, to znaczy na puławskiej, nie, na grochowskiej, 114. róg kordeckiego"
    f, flags = merge_fields(None, out(address="Grochowska 114", quote="na grochowskiej, 114"), t, seq=3)
    assert f.address.value == "Grochowska 114" and f.address.status == "do_sprawdzenia"
    assert "address_uncertain" in flags


def test_apology_far_from_address_is_not_hesitation():
    t = ("dzień dobry, bardzo przepraszam, że przeszkadzam. słyszałam w radiu, że mają ewakuować ludzi "
         "z naszej okolicy. gdzie pani mieszka? nowy świat 12, czwarte piętro")
    assert address_hesitation("Nowy Świat 12", t) is None
    f, flags = merge_fields(None, out(address="Nowy Świat 12", quote="nowy świat 12"), t, seq=3)
    assert f.address.status == "ok" and flags == []
