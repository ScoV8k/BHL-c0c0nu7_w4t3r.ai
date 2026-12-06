import os, sys, pathlib
import pytest

os.environ.setdefault("BHL_EXPIRE_LOOP", "0")      # pętla wygaszania w tle nie działa w testach (włączają ją same testy)
os.environ.setdefault("BHL_AGENT", "0")            # odprawa agenta (Ollama) wyłączona; testy agent_hook włączają ją same

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app import db  # noqa: E402


@pytest.fixture
def empty_db(tmp_path, monkeypatch):
    """Czysta baza ze schematem, bez danych."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    db.init()
    return db.DB_PATH


@pytest.fixture
def seeded_db(empty_db):
    """Baza z danymi z seed.py (seed=42, powtarzalna)."""
    from backend import seed
    seed.run(seed=42, reset=True)
    return empty_db


@pytest.fixture
def client(seeded_db):
    from fastapi.testclient import TestClient
    from backend.app.main import app
    return TestClient(app)
