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
                lambda: repo.update_field(iid, "kind", "medical", "operator", v, "ola"))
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
    for i, (f, val) in enumerate([("priority", "P2"), ("kind", "fire"), ("scenario", 4)]):
        repo.update_field(iid, f, val, "operator", i + 1, "ala")
    assert set(repo.get_incident(iid)["fields"]) == {"priority", "kind", "scenario"}


def test_concurrent_evaluate_and_patch_do_not_lose_suggestions_or_fields(empty_db):
    iid = repo.create_incident()
    repo.update_field(iid, "priority", "P1", "operator", 1, "ala")
    labels = {"event_type": {"value": "medical", "confidence": 0.9}}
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


# ---- R6: pozostałe odczyty-i-zapisy też pod zamkiem zapisu
@pytest.fixture
def slow_reads(monkeypatch):
    """Poszerza okno wyścigu: krótka pauza po każdym odczycie, więc bez zamka oba wątki zdążą przeczytać stary stan."""
    import time
    real = repo._row

    def slow(c, sql, args=()):
        r = real(c, sql, args)
        time.sleep(0.05)
        return r
    monkeypatch.setattr(repo, "_row", slow)


def test_two_dispatches_of_same_unit_exactly_one_wins(empty_db, slow_reads):
    from backend.tests.test_repo import _inc, _unit
    a, b, u = _inc(), _inc(), _unit()
    out = _race(lambda: repo.dispatch_units(a, [u], "operator:ala", "operator:ala"),
                lambda: repo.dispatch_units(b, [u], "operator:ola", "operator:ola"))
    assert sum(isinstance(r, repo.RuleViolation) for r in out.values()) == 1, out
    unit = repo.list_units()[0]
    assert unit["status"] == "wyslana" and unit["incident_id"] in (a, b)
    assert sum(repo.get_incident(i)["units_approved"] for i in (a, b)) == 1


def test_two_volunteers_saying_yes_at_once_fill_only_one_slot(empty_db, slow_reads):
    from backend.tests.test_repo import _inc, _vol
    iid = _inc()                                                    # volunteers_needed = 1
    v1, v2 = _vol(1), _vol(2)
    repo.notify_volunteers(iid, [v1, v2], "agent")
    p1, p2 = (repo.get_volunteer(v)["phone"] for v in (v1, v2))
    out = _race(lambda: repo.handle_sms(p1, "TAK", "wolontariusz"), lambda: repo.handle_sms(p2, "TAK", "wolontariusz"))
    assert all(isinstance(r, dict) for r in out.values()), out      # żaden wątek nie dostał błędu bazy
    states = sorted(a["status"] for a in repo.list_assignments(incident_id=iid))
    assert states == ["przerwany", "zgoda"], (states, out)          # jeden przyjęty, drugi dostał "obsadzone"
    assert sum(1 for r in out.values() if isinstance(r, dict) and r.get("state") == "zgoda") == 1


def test_concurrent_chunks_get_distinct_seq_and_nothing_is_lost(empty_db):
    iid = repo.create_incident()
    out = _race(lambda: repo.add_chunk(iid, "pierwszy"), lambda: repo.add_chunk(iid, "drugi"))
    assert sorted(out.values()) == [1, 2]
    assert sorted(c["text"] for c in repo.get_chunks(iid)) == ["drugi", "pierwszy"]


def test_concurrent_close_and_cancel_one_wins(empty_db, slow_reads):
    iid = repo.create_incident()
    out = _race(lambda: repo.close_incident(iid, "operator:ala", approved_by="operator:ala"),
                lambda: repo.cancel_incident(iid, "duplikat", "operator:ola"))
    assert sum(isinstance(r, repo.RuleViolation) for r in out.values()) == 1, out
    assert repo.get_incident(iid)["status"] in ("zakonczone", "anulowane")
