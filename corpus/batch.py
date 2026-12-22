"""Batch ingestion of already authorized local files; no network downloader."""
import re
from pathlib import Path

from . import store, transcribe

SUBTITLES = (".vtt", ".srt", ".txt", ".md")
MEDIA = (".wav", ".flac", ".m4a", ".mp3", ".opus", ".webm", ".mp4")


def _local(root, video_id, extensions):
    for ext in extensions:
        file = root / (video_id + ext)
        if file.is_file() and file.resolve().is_relative_to(root):
            return file
    return None


def batch(db, source_id, directory, ids_file=None, limit=30, apply=False,
          model="large-v3-turbo", device="cuda", compute="int8_float16",
          chunk_seconds=300):
    store.source(db, source_id, "youtube", True)
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Expected a local media directory")
    rows = {r["external_id"]: r for r in db.execute(
        """SELECT d.*, j.id AS job_id, EXISTS(SELECT 1 FROM segments g
        WHERE g.document_id=d.id) AS has_segments FROM documents d
        LEFT JOIN jobs j ON j.document_id=d.id
        WHERE d.source_id=? AND d.kind='video'
        ORDER BY d.published_at DESC,d.id DESC""", (source_id,))}
    if ids_file:
        ids = list(dict.fromkeys(line.strip() for line in
                   Path(ids_file).read_text(encoding="utf-8-sig").splitlines()
                   if line.strip() and not line.strip().startswith("#")))
        if any(i not in rows for i in ids):
            raise ValueError("Selection contains video IDs absent from this catalog")
    else:
        ids = list(rows)
    result = {"dry_run": not apply, "selected": len(ids), "existing": 0,
              "missing": 0, "deferred": 0, "actions": [], "failed": 0}
    if apply:
        db.commit()
    for eid in ids:
        row = rows[eid]
        if row["job_id"] is not None or row["has_segments"] or row["status"] != "DISCOVERED":
            result["existing"] += 1
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", eid):
            result["missing"] += 1
            continue
        file = _local(root, eid, SUBTITLES)
        kind = "subtitle" if file else "audio"
        file = file or _local(root, eid, MEDIA)
        if not file:
            result["missing"] += 1
            continue
        if len(result["actions"]) >= limit:
            result["deferred"] += 1
            continue
        item = {"video_id": eid, "kind": kind, "file": file.name}
        result["actions"].append(item)
        if not apply:
            continue
        try:
            # Preserve catalog provenance and leave speaker unknown until review.
            args = (db, source_id, eid, file, row["url"],
                    row["published_at"], row["title"], "unknown")
            if kind == "subtitle":
                item["document"] = transcribe.import_file(*args)
            else:
                item["job"] = transcribe.enqueue(*args, model, device, compute, chunk_seconds)
            db.commit()
        except Exception as exc:
            db.rollback()
            item["error"] = type(exc).__name__
            if isinstance(exc, (ValueError, RuntimeError)):
                item["message"] = str(exc)
            result["failed"] += 1
    return result


def run_queue(db, source_id, max_jobs=3, max_chunks=12, retry_failed=False):
    store.source(db, source_id, "youtube", True)
    ids = [r[0] for r in db.execute(
        """SELECT j.id FROM jobs j JOIN documents d ON d.id=j.document_id
        WHERE d.source_id=? AND (j.status IN ('PENDING','PROCESSING')
          OR (? AND j.status='FAILED')) ORDER BY j.id LIMIT ?""",
        (source_id, int(retry_failed), max_jobs))]
    results = []
    # One GPU job at a time; D1 commits every finished chunk.
    for job_id in ids:
        try:
            results.append(transcribe.run(db, job_id, max_chunks))
        except Exception as exc:
            results.append({"job": job_id, "status": "ERROR",
                            "error": type(exc).__name__})
            break
    return {"jobs": results, "selected": len(ids)}
