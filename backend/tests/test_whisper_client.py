"""Skrypt Whispera pisze tylko przez API (POST /ingest/transcript), nie do bazy (punkt 5 przeglądu)."""
import importlib.util, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("transcribe_to_db", ROOT / "whisper" / "transcribe_to_db.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)                      # nie importuje faster_whisper (dopiero w main())
    return mod


def test_send_posts_chunks_through_api(client):
    incident_id, text = _load().send(client, ["Woda w piwnicy.", "Okopowa 3."], "data/audio/x.wav")
    assert text == "Woda w piwnicy. Okopowa 3."
    inc = client.get(f"/incidents/{incident_id}").json()
    assert inc["source"] == "call" and inc["audio_path"] == "data/audio/x.wav" and inc["status"] == "nowe"
    assert any(e["actor"] == "whisper" for e in client.get("/audit?action=add_chunk").json())


def test_whisper_package_does_not_touch_backend_internals():
    for f in (ROOT / "whisper").glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert "backend.app" not in text and "sys.path.insert" not in text, f.name
