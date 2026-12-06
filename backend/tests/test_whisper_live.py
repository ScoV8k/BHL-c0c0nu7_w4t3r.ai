"""whisper/live_server.py: fragment audio z dashboardu -> tekst -> POST /ingest/transcript (bez prawdziwego Whispera)."""
from fastapi.testclient import TestClient

from whisper.live_server import SAMPLE_RATE, create_app


def pcm(seconds):
    return b"\x00\x00" * int(SAMPLE_RATE * seconds)


def live(backend_client, texts):
    said = iter(texts)
    return TestClient(create_app(lambda _pcm: next(said), backend_client))


def test_first_chunk_creates_incident_next_appends(client):
    w = live(client, ["Halo, mąż upadł i nie oddycha.", "Długa 12, trzecie piętro."])
    a = w.post("/chunk", content=pcm(2)).json()
    assert a["text"] == "Halo, mąż upadł i nie oddycha" and a["incident_id"]
    b = w.post(f"/chunk?incident_id={a['incident_id']}", content=pcm(2)).json()
    assert b["incident_id"] == a["incident_id"]
    inc = client.get(f"/incidents/{a['incident_id']}").json()
    assert inc["status"] == "nowe"
    assert inc["transcript"] == ["Halo, mąż upadł i nie oddycha", "Długa 12, trzecie piętro"]


def test_silence_and_hallucination_do_not_create_incident(client):
    before = len(client.get("/incidents").json())
    w = live(client, ["", "Dziękuję za obejrzenie!"])
    assert w.post("/chunk", content=pcm(2)).json() == {"incident_id": None, "text": ""}
    assert w.post("/chunk", content=pcm(2)).json() == {"incident_id": None, "text": ""}
    assert w.post("/chunk", content=pcm(0.1)).json()["text"] == ""          # za krótki: bez wołania Whispera
    assert len(client.get("/incidents").json()) == before


def test_rejects_bad_audio(client):
    w = live(client, [])
    assert w.post("/chunk", content=b"\x00").status_code == 422             # nieparzysta liczba bajtów
    assert w.post("/chunk", content=pcm(31)).status_code == 422             # dłużej niż 30 s
    assert w.get("/health").json()["ok"] is True
