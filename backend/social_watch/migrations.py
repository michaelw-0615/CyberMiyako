"""Additive, transactional SQLite migrations."""

LATEST_SCHEMA_VERSION = 5

def run_migrations(conn):
    conn.execute("BEGIN IMMEDIATE")
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > LATEST_SCHEMA_VERSION:
        raise RuntimeError("Database schema is newer than supported.")
    migrations = {
        2: ["CREATE TABLE worker_state (id INTEGER PRIMARY KEY CHECK(id=1), worker_id TEXT NOT NULL, pid INTEGER NOT NULL, started_at TEXT NOT NULL, last_heartbeat_at TEXT NOT NULL, status TEXT NOT NULL, version TEXT NOT NULL)"],
        3: ["ALTER TABLE monitor_state ADD COLUMN retry_not_before TEXT"],
        4: ["ALTER TABLE social_items ADD COLUMN media_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE social_items ADD COLUMN references_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE social_items ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}'"],
        5: ["CREATE TABLE social_events (id INTEGER PRIMARY KEY, event_key TEXT UNIQUE NOT NULL, event_type TEXT NOT NULL, title TEXT NOT NULL, scheduled_at TEXT, timezone TEXT, status TEXT NOT NULL, extraction_method TEXT NOT NULL, confidence REAL NOT NULL, evidence_text TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)",
            "CREATE TABLE social_event_sources (event_id INTEGER REFERENCES social_events(id) ON DELETE CASCADE, item_id INTEGER REFERENCES social_items(id) ON DELETE CASCADE, PRIMARY KEY(event_id,item_id))",
            "CREATE TABLE event_processing_state (item_id INTEGER PRIMARY KEY REFERENCES social_items(id) ON DELETE CASCADE, processed_revision INTEGER NOT NULL, extractor_version TEXT NOT NULL)",
            "CREATE INDEX idx_social_events_schedule ON social_events(scheduled_at,status)"],
    }
    for target in range(version + 1, LATEST_SCHEMA_VERSION + 1):
        for sql in migrations[target]:
            conn.execute(sql)
        conn.execute(f"PRAGMA user_version = {target}")
