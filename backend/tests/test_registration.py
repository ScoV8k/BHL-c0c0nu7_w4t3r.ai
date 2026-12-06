"""Rejestracja wolontariusza SMS-em: START -> zgoda -> 6 pytań -> pytanie otwarte -> aktywny."""
import pytest

from backend.app import registration as reg

PHONE = "+48500111222"


def sms(client, text):
    return client.post("/sms/inbound", json={"od": PHONE, "tekst": text, "kanal": "wolontariusz"}).json()


def me(client):
    return next(v for v in client.get("/volunteers").json() if v["phone"] == PHONE)


def last_reply(client):
    """Ostatnia odpowiedź systemu (GET /sms zwraca od najnowszych)."""
    return next(s["body"] for s in client.get("/sms", params={"phone": PHONE}).json() if s["direction"] == "out")


def test_full_registration(client):
    sms(client, "START")
    assert me(client)["status"] == "oczekuje" and last_reply(client) == reg.CONSENT
    sms(client, "tak")
    assert me(client)["consent_at"] and reg.QUESTIONS[0][0] in last_reply(client)
    for answer in ["A", "a", "D", "C", "a, d", "B"]:
        sms(client, answer)
    assert last_reply(client) == reg.OPEN_QUESTION
    sms(client, "znam się na komputerach")                     # brak dzielnicy: pytamy ponownie
    assert last_reply(client) == reg.OPEN_RETRY and me(client)["status"] == "oczekuje"
    sms(client, "Umiem udzielać pierwszej pomocy, mieszkam na Mokotowie")
    v = me(client)
    assert v["status"] == "aktywny" and last_reply(client) == reg.DONE
    assert set(v["labels"]) == {"first_aid", "car", "cleanup", "carrying", "transport"}
    assert v["max_distance_km"] == 10 and v["lat"] and v["lon"]
    assert v["profile"]["rejon"] == "Mokotów" and v["profile"]["ograniczenia"] == "nie może dźwigać"
    assert "reg_step" not in v["profile"]


def test_bad_answer_repeats_question(client):
    sms(client, "START")
    sms(client, "TAK")
    out = sms(client, "X")
    assert out == {"changed": False, "registration_step": 1} and reg.QUESTIONS[0][0] in last_reply(client)
    assert sms(client, "A B")["changed"] is False              # pytanie 1 jest jednokrotnego wyboru


def test_consent_refused(client):
    sms(client, "START")
    sms(client, "NIE")
    assert me(client)["status"] == "nieaktywny" and not me(client)["consent_at"]


def test_find_district():
    assert reg.find_district("Praga Południe, Grochów")["name"] == "Praga-Południe"
    assert reg.find_district("na Woli")["name"] == "Wola"
    assert reg.find_district("nic") is None


@pytest.mark.parametrize("text,name", [("Mieszkam na Pradze-Północ", "Praga-Północ"), ("na Pradze-Południe", "Praga-Południe"),
                                       ("Mieszkam na Białołęce", "Białołęka"), ("Białołęka", "Białołęka"),
                                       ("na Grochowie", "Praga-Południe"), ("na Ochocie", "Ochota")])
def test_district_forms(text, name):
    assert reg.find_district(text)["name"] == name
