"""API (FastAPI) - jedyna ścieżka zapisu dla dashboardu i agenta.
Start: uvicorn backend.app.main:app --reload"""
from fastapi import FastAPI
from . import db

app = FastAPI()
db.init()

@app.post("/calls/{call_id}/chunks")
def add_chunk(call_id: int, seq: int, text: str):
    with db.conn() as c:
        c.execute("INSERT INTO transcript_chunks(call_id,seq,text) VALUES(?,?,?)", (call_id, seq, text))
    return {"ok": True}

@app.get("/incidents")
def incidents():
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM incidents ORDER BY id DESC")]
