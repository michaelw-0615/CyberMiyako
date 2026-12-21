"""Local D1 database; never imported by the chat runtime."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "corpus" / "corpus.sqlite"
DEFAULT_SOURCES = ROOT / "data" / "corpus" / "sources.json"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def iso(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timestamp requires timezone")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()



@contextmanager
def exclusive_lock(path):
    """Single writer/worker, OS releases lock after a crash."""
    with open(path, "a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if __import__("os").name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RuntimeError("Corpus is busy; wait for the active command") from None
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("Corpus is busy; wait for the active command") from None
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

@contextmanager
def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(db):
    if db.execute("PRAGMA user_version").fetchone()[0] > 1:
        raise ValueError("Unsupported corpus schema")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS sources (
      id TEXT PRIMARY KEY, platform TEXT NOT NULL, handle TEXT NOT NULL,
      url TEXT NOT NULL, start TEXT, subject TEXT NOT NULL, rights_ref TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS documents (
      id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
      external_id TEXT NOT NULL, url TEXT NOT NULL, published_at TEXT,
      title TEXT NOT NULL, kind TEXT NOT NULL, author TEXT NOT NULL,
      metadata TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'DISCOVERED',
      partition TEXT NOT NULL, rights_ref TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL, UNIQUE(source_id,external_id,kind)
    );
    CREATE TABLE IF NOT EXISTS segments (
      document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
      ordinal INTEGER NOT NULL, start_ms INTEGER, end_ms INTEGER,
      speaker TEXT NOT NULL, text TEXT NOT NULL, normalized TEXT NOT NULL,
      quality TEXT NOT NULL, confidence REAL, PRIMARY KEY(document_id,ordinal)
    );
    CREATE TABLE IF NOT EXISTS checkpoints (
      key TEXT PRIMARY KEY, cursor TEXT, complete INTEGER NOT NULL DEFAULT 0,
      fetched INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS jobs (
      id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL UNIQUE REFERENCES documents(id) ON DELETE CASCADE,
      path TEXT NOT NULL, file_hash TEXT NOT NULL, model TEXT NOT NULL,
      device TEXT NOT NULL, compute_type TEXT NOT NULL, speaker TEXT NOT NULL,
      duration_ms INTEGER NOT NULL, chunk_ms INTEGER NOT NULL,
      next_ms INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'PENDING',
      error TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS suppressed (
      source_id TEXT NOT NULL, external_id TEXT NOT NULL, kind TEXT NOT NULL,
      PRIMARY KEY(source_id,external_id,kind)
    );
    CREATE TABLE IF NOT EXISTS usage (
      id INTEGER PRIMARY KEY, service TEXT NOT NULL, operation TEXT NOT NULL,
      returned INTEGER NOT NULL, recorded_at TEXT NOT NULL
    );
    PRAGMA user_version=1;
    """)


def sync_sources(db, path):
    entries = json.loads(Path(path).read_text(encoding="utf-8"))["sources"]
    if len({s["id"] for s in entries}) != len(entries):
        raise ValueError("Duplicate source IDs")
    accounts=[(x["platform"],x["handle"].lstrip("@").lower()) for x in entries if x["platform"] in ("x","youtube")]
    if len(set(accounts))!=len(accounts):
        raise ValueError("Duplicate platform account")
    for s in entries:
        if s["platform"] not in {"x","youtube","note","website","other"}:
            raise ValueError("Unsupported platform")
        old = db.execute("SELECT platform,handle,url,subject FROM sources WHERE id=?", (s["id"],)).fetchone()
        if old and tuple(old) != (s["platform"],s["handle"],s["url"],s["subject"]):
            raise ValueError("Source identity changed; use a new source ID")
        db.execute("""INSERT INTO sources VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(id) DO UPDATE SET start=excluded.start,rights_ref=excluded.rights_ref""",
          (s["id"],s["platform"],s["handle"],s["url"],iso(s.get("start")),s["subject"],s.get("rights_ref","")))
    ids = [s["id"] for s in entries]
    for row in db.execute("SELECT id FROM sources").fetchall():
        if row["id"] not in ids:
            db.execute("UPDATE sources SET rights_ref='' WHERE id=?", (row["id"],))
    return len(entries)


def source(db, sid, platform=None, require_rights=False):
    s = db.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()
    if not s or (platform and s["platform"] != platform):
        raise ValueError("Source not registered for this platform")
    if require_rights and not s["rights_ref"].strip():
        raise ValueError("Source needs a rights_ref documenting permitted collection and analysis")
    return s


def document(db, s, external_id, url, published, title, kind, author, metadata=None):
    if db.execute("SELECT 1 FROM suppressed WHERE source_id=? AND external_id=? AND kind=?", (s["id"],external_id,kind)).fetchone():
        return None
    # Holdout assignment at video/post/article level, not individual segment level.
    partition = "holdout" if int(digest(s["platform"]+":"+external_id)[:8],16)%5 == 0 else "development"
    db.execute("""INSERT INTO documents(source_id,external_id,url,published_at,title,kind,author,metadata,partition,rights_ref,updated_at)
       VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id,external_id,kind) DO UPDATE SET
       url=excluded.url,published_at=coalesce(excluded.published_at,documents.published_at),
       title=CASE WHEN excluded.title='' THEN documents.title ELSE excluded.title END,
       author=excluded.author,metadata=CASE WHEN excluded.metadata='{}' THEN documents.metadata ELSE excluded.metadata END,
       rights_ref=excluded.rights_ref,updated_at=excluded.updated_at""",
       (s["id"],external_id,url,iso(published),title,kind,author,json.dumps(metadata or {},ensure_ascii=False),partition,s["rights_ref"],now()))
    return db.execute("SELECT id FROM documents WHERE source_id=? AND external_id=? AND kind=?", (s["id"],external_id,kind)).fetchone()[0]


def add_segments(db, doc, segments, *, replace=False):
    import unicodedata
    if replace:
        db.execute("DELETE FROM segments WHERE document_id=?", (doc,))
    for ordinal, start, end, speaker, text, quality, confidence in segments:
        if not text.strip():
            continue
        # Preserve raw text, punctuation, emoji and spacing; NFC only for analysis.
        normalized = unicodedata.normalize("NFC", text)
        db.execute("""INSERT OR REPLACE INTO segments VALUES(?,?,?,?,?,?,?,?,?)""",
                   (doc,ordinal,start,end,speaker,text,normalized,quality,confidence))


def usage(db, service, op, count):
    db.execute("INSERT INTO usage(service,operation,returned,recorded_at) VALUES(?,?,?,?)",(service,op,count,now()))


def checkpoint(db, key, cursor, done, count):
    db.execute("""INSERT INTO checkpoints VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET
      cursor=excluded.cursor,complete=excluded.complete,fetched=checkpoints.fetched+excluded.fetched,updated_at=excluded.updated_at""",
      (key,cursor,int(done),count,now()))


def report(db):
    return {
      "documents":[dict(r) for r in db.execute("SELECT source_id,kind,status,partition,count(*) AS count FROM documents GROUP BY 1,2,3,4")],
      "coverage":[dict(r) for r in db.execute("SELECT source_id,kind,min(published_at) AS earliest,max(published_at) AS latest,count(*) AS documents FROM documents GROUP BY 1,2")],
      "segments":[dict(r) for r in db.execute("SELECT speaker,quality,count(*) AS count,sum(length(text)) AS characters FROM segments GROUP BY 1,2")],
      "jobs":[dict(r) for r in db.execute("SELECT id,status,next_ms,duration_ms,model,error FROM jobs ORDER BY id")],
      "usage":[dict(r) for r in db.execute("SELECT service,operation,count(*) AS requests,sum(returned) AS returned FROM usage GROUP BY 1,2")],
      "checkpoints":[{k:r[k] for k in ("key","complete","fetched","updated_at")} for r in db.execute("SELECT * FROM checkpoints")]
    }
