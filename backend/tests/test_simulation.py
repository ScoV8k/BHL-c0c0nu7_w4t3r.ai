"""Symulacje demo (backend/app/simulation.py): rozmowa z audio i zmockowana rozmowa SMS z wolontariuszem.
Whisper jest podmieniony atrapą (bez modelu), potok AI w trybie planu B (słowa kluczowe), pauzy SMS wyłączone."""
from types import SimpleNamespace

import pytest

from backend.app import repo, simulation as sim

R2 = ["Numer alarmowy 112, słucham.", "Dzień dobry, mam zalaną piwnicę, a w niej jest piec i skrzynka z prądem.",
      "Gdzie to jest? Proszę o adres.", "Wał Miedzeszyński czterdzieści pięć, dom przy samym wale.",
      "Czy czuje pan zapach gazu?", "Gazu nie czuję. Mieszkam sam, mam siedemdziesiąt dwa lata."]


class FakeWhisper:
    def __init__(self, texts):
        self.texts = texts

    def transcribe(self, path, **kw):
        segs = (SimpleNamespace(start=i, end=i + 1, text=t) for i, t in enumerate(self.texts))   # generator jak w faster-whisper
        return segs, SimpleNamespace(duration=float(len(self.texts)))


@pytest.fixture
def fast(monkeypatch, tmp_path):
    monkeypatch.setattr(sim, "SMS_PAUSE_S", 0)
    monkeypatch.setenv("BHL_SIM_AI", "fallback")
    audio = tmp_path / "audio"
    audio.mkdir()
    (audio / "R2.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(sim, "AUDIO_DIR", audio)
    monkeypatch.setattr(sim, "ROOT", tmp_path)
    monkeypatch.setattr(sim, "_model", lambda: FakeWhisper(R2))
    # bez wątku w tle: zadanie kończy się w ramach żądania i nie przeżywa testu (baza testu znika)
    monkeypatch.setattr(sim, "_spawn", lambda job, fn, *a: (fn(job, *a), job.update(state="done"), dict(job))[-1])


def test_call_from_audio_goes_through_whole_workflow(seeded_db, fast):
    job = sim._new_job("call", audio="R2.wav")
    sim._run_call(job, sim.AUDIO_DIR / "R2.wav")
    inc = repo.get_incident(job["incident_id"])
    assert inc["transcript"] == R2                              # każdy segment Whispera = osobny fragment
    assert inc["audio_path"] == "audio/R2.wav"
    assert inc["status"] == "ocenione" and inc["summary"]
    assert inc["address"] == "Wał Miedzeszyński 45" and inc["lat"] is not None   # geokoder trafił
    assert inc["labels"]["event_type"]["value"] == "aftermath_of_natural_disaster"
    assert inc["labels"]["extra_hazard"]["value"] != "gas"     # pytanie dyspozytora i „gazu nie czuję” to nie wyciek
    assert inc["fields"]["priority"]["value"] in repo.PRIORITIES
    assert job["engine"] == "keywords" and job["step"] == "gotowe"
    actions = [a["action"] for a in repo.list_audit(200)]
    assert {"create_incident", "add_chunk", "transcribe_audio", "evaluate_incident"} <= set(actions)


def test_worker_mode_only_transcribes(seeded_db, fast, monkeypatch):
    monkeypatch.setenv("BHL_SIM_AI", "worker")
    job = sim._new_job("call", audio="R2.wav")
    sim._run_call(job, sim.AUDIO_DIR / "R2.wav")
    inc = repo.get_incident(job["incident_id"])
    assert inc["status"] == "nowe" and inc["labels"] == {}       # ocenę zrobi ai.worker


def test_volunteer_conversation_registers_and_closes_task(seeded_db, fast):
    job = sim._new_job("volunteer", task=True)
    sim._run_volunteer(job, True)
    v = repo.get_volunteer(job["volunteer_id"])
    assert v["status"] == "aktywny" and v["consent_at"] and v["lat"] is not None
    assert v["profile"]["quiz"] and v["profile"]["rejon"]
    thread = repo.list_sms(phone=v["phone"], limit=100)
    assert len([s for s in thread if s["direction"] == "in"]) >= 9     # START, zgoda, 6 odpowiedzi, pytanie otwarte
    a = repo.list_assignments(incident_id=job["incident_id"], volunteer_id=v["id"])[0]
    assert a["status"] == "zakonczony"                                # TAK -> na miejscu -> KONIEC przez handle_sms
    inc = repo.get_incident(job["incident_id"])
    assert set(inc["evaluation"]["skills_required"]) <= set(v["labels"])   # quiz dobrany do zadania


def test_api_endpoints(client, fast):
    assert client.get("/simulation/audio").json() == {"files": ["R2.wav"]}
    r = client.post("/simulation/call", json={"audio": "../app.db"})
    assert r.status_code == 404                                       # tylko pliki z listy
    r = client.post("/simulation/call", json={})
    assert r.status_code == 200 and r.json()["audio"] == "R2.wav"
    job = client.get(f"/simulation/jobs/{r.json()['id']}").json()
    assert job["state"] == "done" and job["incident_id"]
    r = client.post("/simulation/volunteer", json={"task": False})
    assert r.status_code == 200 and r.json()["volunteer_id"]
    assert client.get("/simulation/jobs/nieznane").status_code == 404


def test_no_audio_is_rule_violation(client, fast, monkeypatch, tmp_path):
    monkeypatch.setattr(sim, "AUDIO_DIR", tmp_path / "pusto")
    assert client.post("/simulation/call", json={}).status_code == 422
