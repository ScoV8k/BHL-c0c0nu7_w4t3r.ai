"""Backend API for agent tools: the only write path (CLAUDE.md). No SQL, no direct DB access.

BHL_API (default http://127.0.0.1:8000) and BHL_AGENT_TOKEN (secured mode: X-Role agent + X-Token).
Tests inject a FastAPI TestClient with set_client(). HTTP errors become ApiError with the backend's message,
so the model sees e.g. "422 scenariusz nie przewiduje wolontariuszy" and can explain it to the operator.
"""
import os

import httpx

API = (os.environ.get("BHL_API") or "http://127.0.0.1:8000").rstrip("/")   # pusta wartość = domyślny adres
_client = None


class ApiError(RuntimeError):
    pass


def headers() -> dict:
    h = {"X-Role": "agent"}
    if os.environ.get("BHL_AGENT_TOKEN"):
        h["X-Token"] = os.environ["BHL_AGENT_TOKEN"]
    return h


def set_client(client) -> None:
    """Use another client (tests: TestClient(app)); None = back to HTTP on BHL_API."""
    global _client
    _client = client


def client():
    global _client
    if _client is None:
        _client = httpx.Client(base_url=API, headers=headers(), timeout=30)
    return _client


def call(method: str, path: str, params: dict | None = None, body: dict | None = None):
    params = {k: v for k, v in (params or {}).items() if v is not None}
    r = client().request(method, path, params=params or None, json=body, headers=headers())
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = r.text
        raise ApiError(f"{r.status_code} {detail}")
    return r.json()


def get(path: str, **params):
    return call("GET", path, params=params)


def post(path: str, body: dict | None = None, **params):
    return call("POST", path, params=params, body=body or {})


def patch(path: str, body: dict):
    return call("PATCH", path, body=body)
