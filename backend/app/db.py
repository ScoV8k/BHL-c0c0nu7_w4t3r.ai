import sqlite3, pathlib, os, contextlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
# BHL_DB pozwala podmienić plik bazy (np. w testach); czytane przy każdym połączeniu przez DB_PATH.
DB_PATH = pathlib.Path(os.environ.get("BHL_DB", ROOT / "data" / "app.db"))

@contextlib.contextmanager
def conn():
    """Połączenie z commitem na końcu (rollback przy wyjątku) i zamknięciem."""
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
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
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with conn() as c:
        c.executescript((ROOT / "backend" / "schema.sql").read_text(encoding="utf-8"))

if __name__ == "__main__":
    init(); print("DB gotowa:", DB_PATH)
