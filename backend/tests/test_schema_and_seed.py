"""Kontrakt bazy: jeśli ktoś zmieni schemat albo seed i coś się rozjedzie, te testy to wyłapią."""
import sqlite3
import pytest
from backend.app import db

TABLES = {"incidents", "transcript_chunks", "units", "volunteers", "assignments", "audit_log", "sms"}


def test_schema_has_expected_tables_and_view(empty_db):
    with db.conn() as c:
        names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    assert TABLES <= names and "unit_counts" in names
    assert not {"calls", "reports", "classifications", "approvals", "procedures"} & names   # stary model


def test_init_idempotent_and_version(empty_db):
    db.init(); db.init()
    with db.conn() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION


def test_old_schema_version_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "old.db")
    raw = sqlite3.connect(db.DB_PATH)
    raw.execute("CREATE TABLE calls(id INTEGER)"); raw.commit(); raw.close()    # wersja 0 z tabelami = stary schemat
    with pytest.raises(RuntimeError, match="seed.py --reset"):
        db.init()


def test_foreign_keys_and_checks(empty_db):
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn() as c:
            c.execute("INSERT INTO transcript_chunks(incident_id,seq,text) VALUES(999,1,'x')")
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn() as c:
            c.execute("INSERT INTO incidents(status) VALUES('wyslane')")
    with pytest.raises(sqlite3.IntegrityError):
        with db.conn() as c:
            c.execute("INSERT INTO units(type) VALUES('helikopter')")


def test_priority_rank_generated_from_fields(empty_db):
    with db.conn() as c:
        c.execute("""INSERT INTO incidents(fields) VALUES('{"priority":{"value":"P2","source":"ai"}}')""")
        c.execute("INSERT INTO incidents DEFAULT VALUES")
        assert [r[0] for r in c.execute("SELECT priority_rank FROM incidents ORDER BY id")] == [2, None]


def test_seed_counts(seeded_db):
    with db.conn() as c:
        n = lambda t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        assert n("incidents") == 12 and n("volunteers") == 12 and n("units") == 14
        assert n("transcript_chunks") >= 12 and n("assignments") > 0
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        statuses = {r[0] for r in c.execute("SELECT DISTINCT status FROM incidents")}
    assert {"nowe", "ocenione", "przydzielone", "zakonczone", "anulowane"} <= statuses


def test_seed_is_deterministic(empty_db):
    from backend import seed
    def snapshot():
        seed.run(seed=5, reset=True)
        with db.conn() as c:
            return [tuple(r) for r in c.execute("SELECT lat,lon,status,fields FROM incidents ORDER BY id")] + \
                   [tuple(r) for r in c.execute("SELECT status,incident_id FROM assignments ORDER BY id")]
    a = snapshot()
    # czasy (at/created_at) zależą od zegara, więc porównujemy bez nich
    strip = lambda rows: [tuple(str(x)[:0] if isinstance(x, str) and x.startswith("{") else x for x in r) for r in rows]
    assert strip(a) == strip(snapshot())
