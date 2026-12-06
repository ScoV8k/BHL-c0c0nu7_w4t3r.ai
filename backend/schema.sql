-- Jedna baza SQLite, zgodna z "Architektura systemu" (6 tabel + skrzynka SMS dla symulatora).
-- Zapisy tylko przez API (backend/app). Opis i uzasadnienia: claude_database.md
-- Reguły priorytetu, scenariusze i okna krytyczne leżą w YAML (poza bazą).
-- Wartości wyliczeniowe jak w dashboardzie (origin/front: dashboard/src/data/incidents.ts).
-- Czas: "YYYY-MM-DD HH:MM:SS" w UTC.
PRAGMA foreign_keys = ON;
PRAGMA user_version = 3;

-- Zgłoszenie = jeden incydent: jedna rozmowa 112 albo jeden SMS obywatela.
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'nowe'
    CHECK (status IN ('nowe','ocenione','przydzielone','w_toku','zakonczone','anulowane')),
  source TEXT NOT NULL DEFAULT 'call' CHECK (source IN ('call','sms')),
  reporter_phone TEXT,
  audio_path TEXT,
  short TEXT,                      -- krótki tytuł na listę
  summary TEXT,                    -- streszczenie z LLM czyszczącego (jedno pole tekstowe)
  address TEXT, lat REAL, lon REAL,
  victims TEXT CHECK (victims IN ('0','1','2-5','6+')),   -- '0' = brak poszkodowanych, NULL = nie wiadomo
  -- Pola edytowalne: JSON {pole: {value, source:'ai'|'operator', at, author}}
  -- pola: priority (P1..P4), kind, scenario (1..4), units_needed (liczba jednostek)
  fields TEXT NOT NULL DEFAULT '{}',
  -- Wynik basal-omni: JSON {oś: {value, confidence, review?, source?}}
  labels TEXT NOT NULL DEFAULT '{}',
  -- Wynik silnika reguł: JSON {reasons:[], gap:{unit,eta_min,window_min}|null, skills_required:[]}
  evaluation TEXT NOT NULL DEFAULT '{}',
  -- Notatki AI, gdy nie mogło nadpisać pola operatora: JSON [{field, value, note, at}]
  suggestions TEXT NOT NULL DEFAULT '[]',
  volunteers_needed INTEGER NOT NULL DEFAULT 0,
  volunteers_paused INTEGER NOT NULL DEFAULT 0,   -- operator wstrzymał wolontariuszy
  units_approved INTEGER NOT NULL DEFAULT 0,      -- operator zatwierdził wysyłkę jednostek
  cancel_reason TEXT,
  version INTEGER NOT NULL DEFAULT 1,             -- blokada optymistyczna
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  closed_at TEXT,
  -- do sortowania i indeksu bez parsowania JSON w aplikacji
  priority_rank INTEGER GENERATED ALWAYS AS
    (CAST(substr(json_extract(fields, '$.priority.value'), 2) AS INTEGER)) VIRTUAL);

CREATE TABLE IF NOT EXISTS transcript_chunks (
  id INTEGER PRIMARY KEY,
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  seq INTEGER NOT NULL,
  text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE (incident_id, seq));

CREATE TABLE IF NOT EXISTS units (
  id INTEGER PRIMARY KEY,
  callsign TEXT UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('karetka','straz','policja')),
  status TEXT NOT NULL DEFAULT 'wolna'
    CHECK (status IN ('wolna','wyslana','na_miejscu','powrot','niedostepna')),
  lat REAL, lon REAL,
  free_at TEXT,                    -- wolna_od: kiedy jednostka się zwolni (ETA służb)
  incident_id INTEGER REFERENCES incidents(id));

CREATE TABLE IF NOT EXISTS volunteers (
  id INTEGER PRIMARY KEY,
  phone TEXT NOT NULL UNIQUE,
  name TEXT,
  profile TEXT NOT NULL DEFAULT '{}',   -- JSON: odpowiedzi z quizu, dostępność, ograniczenia, uwagi z LLM
  labels TEXT NOT NULL DEFAULT '[]',    -- JSON: umiejętności jak w umiejetnosci_wg_rodzaju
  status TEXT NOT NULL DEFAULT 'oczekuje' CHECK (status IN ('oczekuje','aktywny','nieaktywny')),
  available INTEGER NOT NULL DEFAULT 1,
  lat REAL, lon REAL,
  max_distance_km REAL NOT NULL DEFAULT 5,
  trust_level INTEGER NOT NULL DEFAULT 1 CHECK (trust_level BETWEEN 1 AND 3),
  consent_at TEXT,                      -- zgoda na kontakt i dane (RODO)
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

-- Przydział wolontariusza do zgłoszenia. Czasy kolejnych stanów w osobnych kolumnach.
CREATE TABLE IF NOT EXISTS assignments (
  id INTEGER PRIMARY KEY,
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  volunteer_id INTEGER NOT NULL REFERENCES volunteers(id),
  status TEXT NOT NULL DEFAULT 'proponowany' CHECK (status IN
    ('proponowany','powiadomiony','zgoda','odmowa','brak_odpowiedzi','w_toku','zakonczony','przerwany')),
  score REAL,                           -- wynik rankingu (bliskość, umiejętności, zaufanie)
  distance_km REAL,
  proposed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  notified_at TEXT,
  answered_at TEXT,                     -- TAK / NIE / brak odpowiedzi
  started_at TEXT,
  finished_at TEXT,                     -- zakończony lub przerwany
  UNIQUE (incident_id, volunteer_id));

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  actor TEXT NOT NULL,                  -- ai | agent | operator:<login> | volunteer:<id> | system
  action TEXT NOT NULL,                 -- narzędzie lub akcja
  args TEXT,                            -- JSON
  result TEXT,                          -- JSON
  reason TEXT);

-- Odstępstwo od "6 tabel": skrzynka SMS potrzebna symulatorowi (telefony obywateli i wolontariuszy).
CREATE TABLE IF NOT EXISTS sms (
  id INTEGER PRIMARY KEY,
  direction TEXT NOT NULL CHECK (direction IN ('in','out')),
  channel TEXT NOT NULL CHECK (channel IN ('wolontariusz','obywatel')),
  phone TEXT NOT NULL,
  body TEXT NOT NULL,
  volunteer_id INTEGER REFERENCES volunteers(id),
  incident_id INTEGER REFERENCES incidents(id),
  assignment_id INTEGER REFERENCES assignments(id),
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);

CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status, priority_rank);
CREATE INDEX IF NOT EXISTS idx_assign_incident ON assignments(incident_id, status);
CREATE INDEX IF NOT EXISTS idx_assign_volunteer ON assignments(volunteer_id, status);
CREATE INDEX IF NOT EXISTS idx_sms_phone ON sms(phone, id);
CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log(action, id);

-- Liczniki jednostek liczy baza, nie model.
CREATE VIEW IF NOT EXISTS unit_counts AS
  SELECT type, status, COUNT(*) AS n FROM units GROUP BY type, status;
