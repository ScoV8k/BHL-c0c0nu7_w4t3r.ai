import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))  # project root, like backend/tests


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs a running Ollama (and basal) server; slow")


def pytest_collection_modifyitems(config, items):
    # live tests run only when asked for: pytest -m live
    if "live" not in (config.getoption("-m") or ""):
        import pytest
        skip = pytest.mark.skip(reason="live test; run with -m live")
        for item in items:
            if "live" in item.keywords:
                item.add_marker(skip)


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def backend(tmp_path, monkeypatch):
    """Agent tools call the backend API: every test gets a seeded DB (seed=42) behind a TestClient."""
    monkeypatch.setenv("BHL_EXPIRE_LOOP", "0")
    monkeypatch.setenv("BHL_AGENT", "0")       # no briefing threads from evaluate inside tool tests
    from fastapi.testclient import TestClient

    from agent import api
    from backend import seed
    from backend.app import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "agent.db")
    db.init()
    seed.run(seed=42, reset=True)
    from backend.app.main import app
    api.set_client(TestClient(app))
    yield
    api.set_client(None)
