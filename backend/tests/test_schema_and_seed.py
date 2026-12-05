"""Kontrakt bazy: jeśli ktoś zmieni schemat albo seed i coś się rozjedzie, te testy to wyłapią."""
import pytest
from backend.app import db

TABLES = {"calls", "transcript_chunks", "reports", "classifications", "incidents", "units",
          "volunteers", "assignments", "sms", "approvals", "procedures", "audit_log"}


def test_schema_has_all_tables_and_views(empty_db):
    with db.conn() as c:
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    assert TABLES <= names
    assert {"unit_counts", "incident_assignment_counts"} <= names


def test_init_is_idempotent(empty_db):
    db.init(); db.init()


def test_foreign_keys_enforced(empty_db):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn() as c:
            c.execute("INSERT INTO transcript_chunks(call_id,seq,text) VALUES(999,1,'x')")


def test_check_constraints(empty_db):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn() as c:
            c.execute("INSERT INTO incidents(priority) VALUES(9)")


def test_seed_counts(seeded_db):
    with db.conn() as c:
        n = lambda t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        assert n("volunteers") == 12
        assert n("incidents") == 8
        assert 20 <= n("reports") <= 30
        assert n("units") == 14
        assert n("classifications") == n("reports")


def test_seed_is_deterministic(empty_db):
    from backend import seed
    def snapshot():
        seed.run(seed=5, reset=True)
        with db.conn() as c:
            return [tuple(r) for r in c.execute("SELECT address,priority,hazard FROM incidents ORDER BY id")]
    assert snapshot() == snapshot()


def test_seed_data_valid(seeded_db):
    with db.conn() as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        # każde zgłoszenie z seeda wskazuje istniejący incydent
        assert c.execute("SELECT COUNT(*) FROM reports WHERE incident_id IS NULL").fetchone()[0] == 0
        # opcja 1 (tylko służby) nie ma przydziałów wolontariuszy
        assert c.execute("""SELECT COUNT(*) FROM assignments a JOIN incidents i ON i.id=a.incident_id
                            WHERE i.handling_option=1""").fetchone()[0] == 0
