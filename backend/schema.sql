-- Jedna baza SQLite. Zapisy tylko przez API (backend/app).
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY, started_at TEXT DEFAULT CURRENT_TIMESTAMP, audio_path TEXT);

CREATE TABLE IF NOT EXISTS transcript_chunks (
  id INTEGER PRIMARY KEY, call_id INTEGER REFERENCES calls(id),
  seq INTEGER, text TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY, call_id INTEGER REFERENCES calls(id),
  summary TEXT, address TEXT, lat REAL, lon REAL,
  category TEXT, priority INTEGER, confidence REAL,
  status TEXT DEFAULT 'new',  -- new | pending_approval | dispatched | volunteer | closed
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS units (
  id INTEGER PRIMARY KEY, type TEXT, status TEXT DEFAULT 'free',
  lat REAL, lon REAL, incident_id INTEGER REFERENCES incidents(id));

CREATE TABLE IF NOT EXISTS volunteers (
  id INTEGER PRIMARY KEY, phone TEXT UNIQUE, name TEXT, skills TEXT,
  lat REAL, lon REAL, available INTEGER DEFAULT 1);

CREATE TABLE IF NOT EXISTS sms (
  id INTEGER PRIMARY KEY, direction TEXT, phone TEXT, body TEXT,
  incident_id INTEGER REFERENCES incidents(id), created_at TEXT DEFAULT CURRENT_TIMESTAMP);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY, actor TEXT, tool TEXT, args TEXT, result TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);

-- Liczniki jednostek liczy baza, nie model:
CREATE VIEW IF NOT EXISTS unit_counts AS
  SELECT type, status, COUNT(*) AS n FROM units GROUP BY type, status;
