from .conftest import llm_json


def test_valid_json_and_request_shape(make_cleaner):
    cleaner, client = make_cleaner([llm_json(address="Długa 12", quote="długa dwanaście", victims="1", vquote="leży")])
    run = cleaner.run("sąsiad leży długa dwanaście")
    assert run.output.address.value == "Długa 12" and run.attempts == 1 and run.flags == []
    call = client.calls[0]
    assert call["think"] is False
    assert call["format"]["title"] == "CleanerOutput"
    assert call["options"]["temperature"] == 0
    assert "POPRZEDNI WYNIK: brak" in call["messages"][1]["content"]


def test_retry_after_invalid_json(make_cleaner):
    cleaner, client = make_cleaner(["to nie jest json", llm_json()])
    run = cleaner.run("coś")
    assert run.output is not None and run.attempts == 2 and run.flags == ["llm_retry"]
    assert len(client.calls) == 2


def test_gives_up_after_max_attempts(make_cleaner):
    cleaner, _ = make_cleaner(["{}", "{}"])
    run = cleaner.run("coś")
    assert run.output is None and "llm_invalid_json" in run.flags


def test_unavailable_model(make_cleaner):
    cleaner, _ = make_cleaner([ConnectionError("brak ollamy")])
    run = cleaner.run("coś")
    assert run.output is None and run.flags == ["llm_unavailable"]


def test_nullish_address_words_become_null(make_cleaner):
    cleaner, _ = make_cleaner([llm_json(address="unknown", kind="adres", quote="nie wiem")])
    out = cleaner.run("coś").output
    assert out.address.value is None and out.address.kind == "brak" and out.address.quote is None


def test_strips_think_block_and_tidies(make_cleaner):
    reply = "<think>hmm</think>" + llm_json(address="  ", kind="adres", victims=None, vquote="x",
                                            summary="a" * 400, missing=["", "adres", "b", "c", "d"])
    cleaner, _ = make_cleaner([reply])
    out = cleaner.run("coś").output
    assert out.address.value is None and out.address.kind == "brak"
    assert out.victims.quote is None
    assert len(out.summary) <= 240 and out.summary.endswith("…")
    assert out.missing == ["adres", "b", "c"]


def test_sentence_instead_of_address_goes_to_detail(make_cleaner):
    reply = llm_json(address="nie wiem gdzie jestem jakieś bloki obok jest żabka", kind="miejsce", quote="nie wiem")
    cleaner, _ = make_cleaner([reply])
    a = cleaner.run("coś").output.address
    assert a.value is None and a.kind == "brak" and a.detail == "nie wiem gdzie jestem jakieś bloki obok jest żabka"
