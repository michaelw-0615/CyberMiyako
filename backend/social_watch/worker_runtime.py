"""Single-instance lock and worker health."""
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from filelock import FileLock
from . import database as db

WORKER_ID = uuid.uuid4().hex
STARTED_AT = db.utc_now()

@contextmanager
def worker_lock():
    db.SOCIAL_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(db.SOCIAL_DB_PATH.with_suffix(".worker.lock")), timeout=0):
        yield

def write_heartbeat(status):
    with db.database_connection() as conn:
        conn.execute("""INSERT INTO worker_state VALUES (1,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET worker_id=excluded.worker_id,
            pid=excluded.pid, started_at=excluded.started_at,
            last_heartbeat_at=excluded.last_heartbeat_at,
            status=excluded.status, version=excluded.version""",
            (WORKER_ID, os.getpid(), STARTED_AT, db.utc_now(), status, "2d.4"))

def get_worker_state():
    with db.database_connection() as conn:
        row = conn.execute("SELECT * FROM worker_state WHERE id=1").fetchone()
    if not row:
        return {"status": "unknown"}
    result = dict(row)
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(result["last_heartbeat_at"])).total_seconds()
    result["heartbeat_age_seconds"] = max(0, int(age))
    if result["status"] in ("running", "polling") and age > 600:
        result["status"] = "offline"
    return result
