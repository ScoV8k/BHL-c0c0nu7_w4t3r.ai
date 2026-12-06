import sqlite3, pathlib, os, contextlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
# BHL_DB pozwala podmienić plik bazy (np. w testach); DB_PATH jest czytane przy każdym połączeniu.
DB_PATH = pathlib.Path(os.environ.get("BHL_DB", ROOT / "data" / "app.db"))
SCHEMA_VERSION = 3   # musi się zgadzać z PRAGMA user_version w schema.sql


@contextlib.contextmanager
def conn():
    """Połączenie z commitem na końcu (rollback przy wyjątku) i zamknięciem."""
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA busy_timeout = 10000")  # drugi pisarz czeka na zamek zamiast od razu dostać 'database is locked'
    c.execute("PRAGMA journal_mode = WAL")    # czytelnicy nie blokują pisarza; tryb zapisany w pliku bazy
    c.execute("PRAGMA foreign_keys = ON")   # w SQLite działa per połączenie
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


def init():
    """Tworzy schemat. Stara baza w innej wersji = błąd z instrukcją (CREATE IF NOT EXISTS nie migruje)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        has_tables = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0
        if has_tables and ver != SCHEMA_VERSION:
            raise RuntimeError(f"Baza {DB_PATH} ma starą wersję schematu ({ver}, wymagana {SCHEMA_VERSION}). "
                               "Uruchom: python backend/seed.py --reset")
        c.executescript((ROOT / "backend" / "schema.sql").read_text(encoding="utf-8"))


if __name__ == "__main__":
    init(); print("DB gotowa:", DB_PATH)
