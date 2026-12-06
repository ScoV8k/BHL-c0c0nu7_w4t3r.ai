"""Demo workflow (backend/app/simulation.py): rozmowa z audio, analiza rozmowy wpisanej ręcznie, rozmowa z wolontariuszem.
Whisper i LLM są atrapami (bez modeli), sprawdzenie Ollamy podmienione; pauzy SMS wyłączone."""
import json
from types import SimpleNamespace

import pytest

import ai.pipeline
import basal.classify
from ai.cleaner import Cleaner
from ai.health import ModelUnavailable
from backend.app import repo, simulation as sim

R2 = ["Numer alarmowy 112, słucham.", "Dzień dobry, mam zalaną piwnicę, a w niej jest piec i skrzynka z prądem.",
      "Gdzie to jest? Proszę o adres.", "Wał Miedzeszyński czterdzieści pięć, dom przy samym wale.",
      "Czy czuje pan zapach gazu?", "Gazu nie czuję. Mieszkam sam, mam siedemdziesiąt dwa lata."]
NO_MODEL = "Nie znaleziono modelu qwen3:4b w Ollamie (http://localhost:11434); dostępne: brak. Uruchom: ollama pull qwen3:4b"


class FakeWhisper:
    def __init__(self, texts):
        self.texts = texts

    def transcribe(self, path, **kw):
        segs = (SimpleNamespace(start=i, end=i + 1, text=t) for i, t in enumerate(self.texts))   # generator jak w faster-whisper
        return segs, SimpleNamespace(duration=float(len(self.texts)))


class FakeChat:
    """Odpowiedź LLM czyszczącego (format jak ollama.Client.chat)."""
    def chat(self, **kw):
        out = {"clean_text": " ".join(R2), "summary": "Senior, zalana piwnica z piecem i prądem, Wał Miedzeszyński 45.",
               "address": {"value": "Wał Miedzeszyński 45", "kind": "adres", "detail": None,
                           "quote": "Wał Miedzeszyński czterdzieści pięć"},
               "victims": {"value": "1", "quote": "Mieszkam sam"}, "missing": []}
        return {"message": {"content": json.dumps(out, ensure_ascii=False)}}


def llm_labels(text, model="", url=""):
    """Etykiety z LLM (wymuszony JSON), pewność 0.5 jak basal.classify.FALLBACK_CONFIDENCE."""
    vals = {"event_type": "aftermath_of_natural_disaster", "life_danger": False, "critical_time": False,
            "injured_people": "1", "safe_for_volunteers": True, "hands_demand": "low"}
    return {"labels": {k: {"value": v, "confidence": 0.5, "probabilities": {}} for k, v in vals.items()}}


@pytest.fixture
def fast(monkeypatch, tmp_path):
    monkeypatch.setattr(sim, "SMS_PAUSE_S", 0)
    monkeypatch.delenv("BHL_SIM_AI", raising=False)
    monkeypatch.delenv("BASAL_URL", raising=False)
    audio = tmp_path / "audio"
    audio.mkdir()
    (audio / "R2.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(sim, "AUDIO_DIR", audio)
    monkeypatch.setattr(sim, "ROOT", tmp_path)
    monkeypatch.setattr(sim, "_model", lambda: FakeWhisper(R2))
    # bez wątku w tle: zadanie kończy się w ramach żądania i nie przeżywa testu (baza testu znika)
    monkeypatch.setattr(sim, "_spawn", lambda job, fn, *a: (fn(job, *a), job.update(state="done"), dict(job))[-1])


@pytest.fixture
def no_model(monkeypatch):
    def missing():
        raise ModelUnavailable(NO_MODEL)
    monkeypatch.setattr(sim, "require_model", missing)


@pytest.fixture
def models(monkeypatch):
    monkeypatch.setattr(sim, "require_model", lambda: None)
    monkeypatch.setattr(ai.pipeline, "Cleaner", lambda: Cleaner(client=FakeChat(), model="fake"))
    monkeypatch.setattr(basal.classify, "_ollama", llm_labels)


def run_call():
    job = sim._new_job("call", audio="R2.wav")
    sim._run_call(job, sim.AUDIO_DIR / "R2.wav", sim._mode())
    return job, repo.get_incident(job["incident_id"])


def test_no_model_in_ollama_is_503_with_message_and_nothing_starts(client, fast, no_model):
    n = len(repo.list_incidents())
    r = client.post("/simulation/call", json={})
    assert r.status_code == 503 and r.json()["detail"] == NO_MODEL
    assert len(repo.list_incidents()) == n                      # Whisper nawet nie ruszył
    assert any(a["action"] == "simulation_call" and a["reason"] == "odrzucone" for a in repo.list_audit(20))


def test_call_uses_llm_and_llm_labels_when_no_basal(seeded_db, fast, models):
    job, inc = run_call()
    assert inc["transcript"] == R2                              # każdy segment Whispera = osobny fragment
    assert inc["audio_path"] == "audio/R2.wav"
    assert inc["summary"].startswith("Senior, zalana piwnica")   # streszczenie z LLM, nie z heurystyki
    assert inc["address"] == "Wał Miedzeszyński 45" and inc["lat"] is not None
    lab = inc["labels"]["event_type"]
    assert (lab["value"], lab["confidence"], lab["review"]) == ("aftermath_of_natural_disaster", 0.5, True)   # do sprawdzenia
    assert inc["fields"]["kind"]["author"] == "ai:llm" and job["engine"] == "ai:llm"
    assert inc["status"] == "ocenione"
    assert {"create_incident", "add_chunk", "transcribe_audio", "evaluate_incident"} <= {a["action"] for a in repo.list_audit(200)}


def test_model_disappearing_mid_call_fails_loudly(seeded_db, fast, no_model):
    with pytest.raises(ModelUnavailable, match="Nie znaleziono modelu"):
        run_call()
    inc = repo.get_incident(max(i["id"] for i in repo.list_incidents()))
    assert inc["labels"] == {} and inc["status"] == "nowe"      # zostaje "czeka na ocenę AI", bez zgadywania
    assert any(a["action"] == "analyze_incident" and a["reason"] == "model niedostępny" for a in repo.list_audit(20))


def test_keyword_plan_b_only_when_enabled_and_labelled_as_such(seeded_db, fast, no_model, monkeypatch):
    monkeypatch.setenv("BHL_SIM_AI", "fallback")
    job, inc = run_call()
    assert job["engine"] == "keywords" and inc["fields"]["kind"]["author"] == "keywords"
    assert all(lab["confidence"] < 0.6 for lab in inc["labels"].values())       # wszystko "do sprawdzenia"
    assert inc["labels"]["extra_hazard"]["value"] != "gas"     # pytanie dyspozytora i „gazu nie czuję” to nie wyciek


def test_worker_mode_only_transcribes(seeded_db, fast, monkeypatch):
    monkeypatch.setenv("BHL_SIM_AI", "worker")
    _, inc = run_call()
    assert inc["status"] == "nowe" and inc["labels"] == {}       # ocenę zrobi ai.worker


def test_analyze_typed_call(client, fast, models):
    iid = client.post("/ingest/transcript", json={"text": "Zalało mi piwnicę, Wał Miedzeszyński 45."}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/analyze")
    assert r.status_code == 200 and r.json()["engine"] == "ai:llm"
    assert repo.get_incident(iid)["status"] == "ocenione"


def test_analyze_without_model_is_503(client, fast, no_model):
    iid = client.post("/ingest/transcript", json={"text": "Pomocy."}).json()["incident_id"]
    r = client.post(f"/incidents/{iid}/analyze")
    assert r.status_code == 503 and "ollama pull" in r.json()["detail"]


def test_volunteer_gets_task_only_if_matching_passes(seeded_db, fast):
    for _ in range(6):                                          # losowe persony i dzielnice
        job = sim._new_job("volunteer", task=True)
        sim._run_volunteer(job, True)
        v = repo.get_volunteer(job["volunteer_id"])
        assert v["status"] == "aktywny" and v["consent_at"] and v["profile"]["rejon"] and v["labels"] and v["lat"]
        assert "reg_step" not in v["profile"]                     # rejestrację przeprowadził backend do końca
        sms = repo.list_sms(phone=v["phone"], limit=100)
        assert len([s for s in sms if s["direction"] == "in"]) >= 9
        assert sum("Czy zgadzasz się" in s["body"] for s in sms) == 1          # pytania zadaje backend, raz
        if job["incident_id"] is None:
            assert "brak zgłoszenia w zasięgu" in job["step"]
            continue
        inc = repo.get_incident(job["incident_id"])
        assert set(inc["evaluation"]["skills_required"]) <= set(v["labels"])     # przeszedł filtr umiejętności
        assert repo.distance_km(inc["lat"], inc["lon"], v["lat"], v["lon"]) <= v["max_distance_km"]
        a = repo.list_assignments(incident_id=inc["id"], volunteer_id=v["id"])[0]
        assert a["status"] == "zakonczony"                        # TAK -> na miejscu -> KONIEC przez handle_sms


def test_api_endpoints(client, fast, models):
    assert client.get("/simulation/audio").json() == {"files": ["R2.wav"]}
    assert client.post("/simulation/call", json={"audio": "../app.db"}).status_code == 404     # tylko pliki z listy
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
