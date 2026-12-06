"""Plan B potoku AI (ai/fallback.py): etykiety i adres ze słów kluczowych."""
from ai import fallback

STREETS = ["solec", "wal miedzeszynski", "marszalkowska", "dluga", "targowa"]


def test_cardiac_arrest_is_medical_not_fire():
    t = ("Numer alarmowy 112, słucham. Ktoś nieprzytomny, nie oddycha. Marszałkowska 100. "
         "Proszę położyć go na twardym podłożu.")
    out = fallback.evaluate(t, STREETS)
    lab = out["labels"]
    assert lab["event_type"]["value"] == "medical"           # „twardym” nie zawiera słowa „dym”
    assert lab["critical_condition"]["value"] == "cardiac_arrest"
    assert lab["life_danger"]["value"] is True
    assert out["fields"]["address"] == "Marszałkowska 100"


def test_negated_gas_and_dispatcher_questions_are_ignored():
    t = "Mam zalaną piwnicę. Czy czuje pan zapach gazu? Gazu nie czuję. Wał Miedzeszyński czterdzieści pięć."
    out = fallback.evaluate(t, STREETS)
    assert out["labels"]["extra_hazard"]["value"] == "none"
    assert out["labels"]["event_type"]["value"] == "aftermath_of_natural_disaster"
    assert out["fields"]["address"] == "Wał Miedzeszyński 45"


def test_short_title_skips_greeting_and_dispatcher():
    assert fallback.short_title("Numer alarmowy 112. Słucham. Dzień dobry, woda wchodzi do mieszkania.") == \
        "Woda wchodzi do mieszkania"


def test_short_street_without_number_is_not_an_address():
    assert fallback.find_address("Czekam tak długo na pomoc", STREETS) is None


def test_unknown_text_has_low_confidence():
    lab = fallback.evaluate("Coś się stało.", STREETS)["labels"]
    assert lab["event_type"] == {"value": "other", "confidence": fallback.MISS}
    assert all(x["confidence"] < 0.6 for x in lab.values())       # to nie model: wszystko do sprawdzenia
