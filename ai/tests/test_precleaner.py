from ai.precleaner import collapse_repeats, is_meaningful, preclean


def test_drops_whisper_hallucinations():
    r = preclean("Dziękuję za obejrzenie. Sąsiad leży na klatce. Napisy stworzone przez społeczność Amara.org")
    assert r.text == "Sąsiad leży na klatce."
    assert len(r.dropped) == 2


def test_keeps_real_speech_glued_to_hallucination():
    r = preclean("ile ma lat chyba sześćdziesiąt mieszka sam Dziękuję za obejrzenie.")
    assert r.text == "ile ma lat chyba 60 mieszka sam"
    assert r.dropped == ["Dziękuję za obejrzenie."]


def test_collapses_repeated_words_and_bigrams():
    assert collapse_repeats("halo halo halo sąsiad") == "halo sąsiad"
    assert collapse_repeats("nie wiem nie wiem gdzie") == "nie wiem gdzie"


def test_drops_consecutive_duplicate_sentence():
    r = preclean("Pomocy. Pomocy. Pali się.")
    assert r.text == "Pomocy. Pali się."
    assert r.dropped == ["Pomocy."]


def test_removes_sound_tags_and_whitespace():
    assert preclean("  drzewo   spadło [MUZYKA] na ulicę ").text == "drzewo spadło na ulicę"


def test_meaningful():
    assert not is_meaningful("...")
    assert not is_meaningful("12")
    assert not preclean("[MUZYKA]").meaningful
    assert is_meaningful("tak")


def test_number_words_to_digits():
    from ai.precleaner import words_to_digits
    assert words_to_digits("wał miedzeszyński czterysta jeden") == "wał miedzeszyński 401"
    assert words_to_digits("aleje jerozolimskie pięćdziesiąt cztery") == "aleje jerozolimskie 54"
    assert words_to_digits("nie dziesięć tylko czternaście") == "nie 10 tylko 14"
    assert words_to_digits("dwie osoby, drugie piętro") == "2 osoby, drugie piętro"
    assert words_to_digits("dwa trzy") == "2 3"


def test_preclean_converts_numbers():
    assert preclean("grochowska sto dwadzieścia").text == "grochowska 120"


def test_hallucination_inside_joined_transcript_keeps_rest():
    # get_llm_input skleja fragmenty spacją: brak kropki po halucynacji nie może skasować zgłoszenia
    r = preclean("Napisy stworzone przez społeczność Amara.org dzień dobry drzewo spadło na ulicę puławska trzysta")
    assert r.text == "dzień dobry drzewo spadło na ulicę puławska 300"
    assert r.dropped == ["Napisy stworzone przez społeczność Amara.org"]
