-- Jedna baza SQLite. Zapisy tylko przez API (backend/app). Opis: claude_database.md
-- Czas: ISO8601 UTC (TEXT). Wartości wyliczeniowe: CHECK zamiast osobnych tabel.
PRAGMA foreign_keys = ON;

-- ---------- Wejście: rozmowy i zgłoszenia ----------
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY,
  started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ended_at TEXT,
  caller_phone TEXT,
  audio_path TEXT,
  summary TEXT);                 -- krótka wersja rozmowy z LLM (wejście agenta); pełny tekst = transcript_chunks

CREATE TABLE IF NOT EXISTS transcript_chunks (
  id INTEGER PRIMARY KEY,
  call_id INTEGER NOT NULL REFERENCES calls(id),
  seq INTEGER NOT NULL,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (call_id, seq));

-- Zgłoszenie = jedno wejście od obywatela (rozmowa lub SMS). Wiele zgłoszeń -> jeden incydent.
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL CHECK (source IN ('call','sms')),
  call_id INTEGER REFERENCES calls(id),
  reporter_phone TEXT,
  raw_text TEXT,                 -- oczyszczony tekst (po LLM Data Clean)
  summary TEXT,
  address TEXT,
  lat REAL, lon REAL,
  geo_confidence REAL,           -- 0..1, niska = sprzeczne/niepewne położenie
  hazard TEXT CHECK (hazard IN ('water','fire_smoke','gas','electric','collapse','medical','supplies','property','info')),
  victims TEXT CHECK (victims IN ('0','1','2-4','5+','unknown')) DEFAULT 'unknown',
  incident_id INTEGER REFERENCES incidents(id),   -- NULL = jeszcze nieprzypisane
  merge_confidence REAL,         -- pewność dopasowania do incydentu
  merged_by TEXT,                -- 'system' | login dyżurnego; scalenie można cofnąć (incident_id = NULL)
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

-- Odpowiedzi basal-omni na 10 pytań z dokumentacji (tak/nie + p).
CREATE TABLE IF NOT EXISTS classifications (
  id INTEGER PRIMARY KEY,
  report_id INTEGER NOT NULL REFERENCES reports(id),
  model TEXT,
  q1_life_threat_now REAL,       -- p(tak), 0..1
  q2_unconscious_bleeding REAL,
  q3_trapped REAL,
  q4_hazard TEXT,                -- enum jak reports.hazard
  q5_victims TEXT,               -- 0 | 1 | 2-4 | 5+ | unknown
  q6_vulnerable REAL,
  q7_worsening TEXT CHECK (q7_worsening IN ('yes','no','unknown')),
  q8_harm_when TEXT CHECK (q8_harm_when IN ('now','hours','none')),
  q9_need TEXT CHECK (q9_need IN ('rescue','medical','evacuation','supplies','property','info')),
  q10_on_site INTEGER,           -- 0/1, NULL = nie wiadomo
  missing_fields TEXT,           -- JSON: lista braków -> sugerowane pytania; brak danych nie obniża priorytetu
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

-- ---------- Incydenty ----------
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY,
  title TEXT,
  summary TEXT,
  address TEXT,
  lat REAL, lon REAL,
  hazard TEXT,
  priority INTEGER NOT NULL DEFAULT 4 CHECK (priority BETWEEN 1 AND 4),   -- P1 najpilniejszy
  priority_reason TEXT,          -- uzasadnienie (AI Act: wyjaśnialność)
  confidence REAL,
  handling_option INTEGER CHECK (handling_option IN (1,2,3)),  -- 1 służby | 2 służby+wolontariusze | 3 wolontariusze
  volunteers_needed INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','analysis','assigned','in_progress','done')),
  merged_into INTEGER REFERENCES incidents(id),   -- scalony duplikat incydentu
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  closed_at TEXT);

CREATE TABLE IF NOT EXISTS units (
  id INTEGER PRIMARY KEY,
  callsign TEXT UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('ambulance','fire','police','rescue_water')),
  status TEXT NOT NULL DEFAULT 'free' CHECK (status IN ('free','dispatched','busy','offline')),
  lat REAL, lon REAL,
  incident_id INTEGER REFERENCES incidents(id));

-- ---------- Wolontariusze ----------
CREATE TABLE IF NOT EXISTS volunteers (
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL UNIQUE,
  name TEXT,
  profile TEXT,                  -- opis własnymi słowami z ankiety (agent go profiluje)
  skills TEXT,                   -- JSON: ["first_aid","boat","car","sandbags","medical"]
  has_car INTEGER NOT NULL DEFAULT 0,
  lat REAL, lon REAL,
  available INTEGER NOT NULL DEFAULT 1,
  consent INTEGER NOT NULL DEFAULT 0,   -- zgoda RODO z ankiety
  status TEXT NOT NULL DEFAULT 'registered' CHECK (status IN ('registered','active','stopped')),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

-- Przydział wolontariusza do incydentu; 7 stanów z dokumentacji.
CREATE TABLE IF NOT EXISTS assignments (
  id INTEGER PRIMARY KEY,
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
  state TEXT NOT NULL DEFAULT 'sent' CHECK (state IN
    ('sent','confirmed','in_progress','done','unconfirmed','replaced','escalated')),
  wave INTEGER NOT NULL DEFAULT 1,      -- fala zaproszeń (nadprzydział x1.5, od najbliższych)
  replaces_id INTEGER REFERENCES assignments(id),
  invited_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at TEXT,                      -- invited_at + 10 min -> kolejna fala
  responded_at TEXT,
  finished_at TEXT,
  UNIQUE (incident_id, volunteer_id));

-- ---------- Komunikacja, zgody, audyt ----------
CREATE TABLE IF NOT EXISTS sms (
  id INTEGER PRIMARY KEY,
  direction TEXT NOT NULL CHECK (direction IN ('in','out')),
  channel TEXT NOT NULL CHECK (channel IN ('citizen','volunteer')),  -- kanał wolontariuszy nigdy nie tworzy zgłoszeń
  phone TEXT NOT NULL,
  body TEXT NOT NULL,
  command TEXT,                  -- START TAK NIE JESTEM KONIEC POMOC STOP (dla 'in')
  volunteer_id INTEGER REFERENCES volunteers(id),   -- NULL = numer niezarejestrowany, nic nie zmienia
  incident_id INTEGER REFERENCES incidents(id),
  assignment_id INTEGER REFERENCES assignments(id),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

-- Akcje groźne czekają tu na człowieka (session/request_permission lub dashboard).
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY,
  action TEXT NOT NULL CHECK (action IN ('dispatch_units','send_volunteers','close_incident','lower_priority','set_option','merge')),
  incident_id INTEGER REFERENCES incidents(id),
  payload TEXT,                  -- JSON z parametrami akcji
  reason TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  requested_by TEXT,             -- 'agent' | 'system'
  decided_by TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  decided_at TEXT);

-- Zatwierdzone procedury (RAG / instrukcje SMS) i zakazane zadania.
CREATE TABLE IF NOT EXISTS procedures (
  id INTEGER PRIMARY KEY,
  hazard TEXT NOT NULL,
  audience TEXT NOT NULL CHECK (audience IN ('citizen','volunteer')),
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  source TEXT,                   -- skąd pochodzi (do dokumentacji zbiorów danych)
  approved INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  actor TEXT NOT NULL,           -- 'agent' | 'dispatcher' | 'volunteer:<id>' | 'system'
  tool TEXT NOT NULL,
  args TEXT,                     -- JSON
  result TEXT,                   -- JSON
  ok INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE INDEX IF NOT EXISTS idx_reports_incident ON reports(incident_id);
CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status, priority);
CREATE INDEX IF NOT EXISTS idx_assign_incident ON assignments(incident_id, state);
CREATE INDEX IF NOT EXISTS idx_sms_phone ON sms(phone, created_at);

-- ---------- Widoki: liczniki liczy baza, nie model ----------
CREATE VIEW IF NOT EXISTS unit_counts AS
  SELECT type, status, COUNT(*) AS n FROM units GROUP BY type, status;

CREATE VIEW IF NOT EXISTS incident_assignment_counts AS
  SELECT incident_id,
         SUM(state IN ('confirmed','in_progress')) AS active,
         SUM(state = 'done') AS done,
         SUM(state = 'sent') AS pending,
         SUM(state IN ('unconfirmed','replaced')) AS dropped,
         SUM(state = 'escalated') AS escalated
  FROM assignments GROUP BY incident_id;
