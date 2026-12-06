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
