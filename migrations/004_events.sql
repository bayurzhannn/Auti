CREATE TABLE IF NOT EXISTS event_profiles(
 profile TEXT PRIMARY KEY, family TEXT UNIQUE NOT NULL REFERENCES families(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, profile TEXT NOT NULL REFERENCES event_profiles(profile) ON DELETE CASCADE,
 quest TEXT NOT NULL, run TEXT NOT NULL, name TEXT NOT NULL, step INTEGER,
 ts_ms INTEGER NOT NULL, duration_ms INTEGER NOT NULL, support TEXT
);
CREATE INDEX IF NOT EXISTS timeline ON events(profile, ts_ms);
CREATE TABLE IF NOT EXISTS diagnostics(
 id INTEGER PRIMARY KEY, request_id TEXT NOT NULL, ts INTEGER, stage TEXT, provider TEXT,
 duration_ms INTEGER, ok INTEGER, retry INTEGER, cost REAL
);
