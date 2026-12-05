import sqlite3, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "app.db"

def conn():
    c = sqlite3.connect(DB_PATH); c.row_factory = sqlite3.Row; return c

def init():
    with conn() as c:
        c.executescript((ROOT / "backend" / "schema.sql").read_text(encoding="utf-8"))

if __name__ == "__main__":
    init(); print("DB gotowa:", DB_PATH)
