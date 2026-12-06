"""Atomowa blokada wersji: dwa równoległe zapisy z tą samą wersją, dokładnie jeden wygrywa (punkt 3 przeglądu)."""
import threading
import pytest
from backend.app import db, repo


def _race(fn_a, fn_b):
    barrier, out = threading.Barrier(2), {}

    def run(name, fn):
        barrier.wait()
        try:
            out[name] = fn()
        except Exception as e:                      # noqa: BLE001
            out[name] = e
    ts = [threading.Thread(target=run, args=(n, f)) for n, f in (("a", fn_a), ("b", fn_b))]
    [t.start() for t in ts]; [t.join() for t in ts]
    return out


def test_two_writers_same_version_exactly_one_wins(empty_db):
    iid = repo.create_incident()
    v = repo.get_incident(iid)["version"]
    out = _race(lambda: repo.update_field(iid, "priority", "P2", "operator", v, "ala"),
                lambda: repo.update_field(iid, "kind", "medyczne", "operator", v, "ola"))
    wins = [r for r in out.values() if isinstance(r, dict)]
    losses = [r for r in out.values() if isinstance(r, repo.Conflict)]
    assert len(wins) == 1 and len(losses) == 1, out
    inc = repo.get_incident(iid)
    assert inc["version"] == v + 1 and len(inc["fields"]) == 1          # nic nie zgubione ani nie dopisane podwójnie


def test_many_writers_one_version_one_winner(empty_db):
    iid = repo.create_incident()
    v = repo.get_incident(iid)["version"]
    barrier, results = threading.Barrier(6), []

    def w(i):
        barrier.wait()
        try:
            results.append(repo.update_field(iid, "units_needed", i, "operator", v, f"op{i}"))
        except repo.Conflict as e:
            results.append(e)
    ts = [threading.Thread(target=w, args=(i,)) for i in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(isinstance(r, dict) for r in results) == 1 and sum(isinstance(r, repo.Conflict) for r in results) == 5


def test_sequential_edits_with_fresh_versions_keep_all_fields(empty_db):
    iid = repo.create_incident()
    for i, (f, val) in enumerate([("priority", "P2"), ("kind", "pozar"), ("scenario", 4)]):
        repo.update_field(iid, f, val, "operator", i + 1, "ala")
    assert set(repo.get_incident(iid)["fields"]) == {"priority", "kind", "scenario"}


def test_concurrent_evaluate_and_patch_do_not_lose_suggestions_or_fields(empty_db):
    iid = repo.create_incident()
    repo.update_field(iid, "priority", "P1", "operator", 1, "ala")
    labels = {"rodzaj_zdarzenia": {"value": "medyczne", "confidence": 0.9}}
    out = _race(lambda: repo.evaluate_incident(iid, "x", None, labels, dict(priority="P3", scenario=4)),
                lambda: repo.update_field(iid, "units_needed", 2, "operator", 2, "ola"))
    inc = repo.get_incident(iid)
    assert inc["fields"]["priority"]["value"] == "P1"
    assert any(s["field"] == "priority" for s in inc["suggestions"])        # AI nie obniżyło, została sugestia
    assert isinstance(out["a"], dict)                                        # evaluate nie wymaga wersji
    assert "units_needed" in inc["fields"] or isinstance(out["b"], repo.Conflict)


def test_wal_and_busy_timeout_are_set(empty_db):
    with db.conn() as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert c.execute("PRAGMA busy_timeout").fetchone()[0] >= 5000
