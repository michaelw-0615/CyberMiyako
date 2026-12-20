"""Local attachment storage, validation and bounded Responses API input.

Only explicit chat attachments are handled here: never import into persona
corpora, web search queries, or Social Watch.
"""
import base64
import binascii
import hashlib
import io
import logging
from pathlib import Path
import re
import uuid

from fastapi import HTTPException
from starlette.responses import JSONResponse
from pydantic import BaseModel, Field

MAX_FILES = 4
MAX_FILE = 8 * 1024 * 1024
MAX_TOTAL = 12 * 1024 * 1024
MAX_REPLAY = 16 * 1024 * 1024
MAX_TEXT = 256 * 1024
MEDIA = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".webp": "image/webp", ".pdf": "application/pdf",
         ".txt": "text/plain", ".md": "text/markdown"}


class ChatPayloadLimit:
    """Bound JSON request bytes before FastAPI parses an attachment payload."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope["method"] == "POST" and
                re.fullmatch(r"/api/sessions/[^/]+/chat", scope["path"])):
            headers = dict(scope["headers"])
            try:
                length = int(headers.get(b"content-length", b"-1"))
            except ValueError:
                length = -1
            if length < 0 or length > 18 * 1024 * 1024:
                status = 411 if length < 0 else 413
                await JSONResponse({"detail": "Chat request requires a bounded Content-Length"},
                                   status_code=status)(scope, receive, send)
                return
        await self.app(scope, receive, send)


class AttachmentInput(BaseModel):
    filename: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=1, max_length=4 * ((MAX_FILE + 2) // 3))


def initialize(c):
    c.execute("""CREATE TABLE IF NOT EXISTS attachments(
        id TEXT PRIMARY KEY,
        message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
        filename TEXT NOT NULL, mime_type TEXT NOT NULL,
        size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    c.execute("CREATE INDEX IF NOT EXISTS attachments_message ON attachments(message_id)")


def validate(inputs):
    if len(inputs) > MAX_FILES:
        raise HTTPException(413, "Too many attachments")
    total = 0
    result = []
    for item in inputs:
        name = item.filename
        if name in {".", ".."} or re.search(r'[\\/:\x00-\x1f\x7f]', name):
            raise HTTPException(422, "Invalid attachment filename")
        mime = MEDIA.get(Path(name).suffix.lower())
        if not mime:
            raise HTTPException(415, "Unsupported attachment type")
        try:
            data = base64.b64decode(item.data, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "Invalid attachment encoding")
        total += len(data)
        if not data or len(data) > MAX_FILE or total > MAX_TOTAL:
            raise HTTPException(413, "Attachment size limit exceeded")
        if mime.startswith("image/"):
            from PIL import Image
            try:
                with Image.open(io.BytesIO(data)) as image:
                    if Image.MIME.get(image.format) != mime or image.width * image.height > 20_000_000:
                        raise ValueError("Invalid image type or dimensions")
                    if getattr(image, "n_frames", 1) != 1:
                        raise ValueError("Animated images not supported")
                    image.verify()
                with Image.open(io.BytesIO(data)) as image:
                    image.load()
            except Exception:
                raise HTTPException(422, "Invalid or unsupported image")
        elif mime == "application/pdf":
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-2048:]:
                raise HTTPException(422, "Invalid PDF")
        else:
            if len(data) > MAX_TEXT:
                raise HTTPException(413, "Text attachment exceeds 256 KiB")
            try:
                text = data.decode("utf-8-sig")
                if "\x00" in text:
                    raise ValueError("Binary text")
            except ValueError:
                raise HTTPException(422, "Text attachments must be UTF-8")
        result.append({"id": uuid.uuid4().hex, "filename": name, "mime_type": mime,
                       "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "data": data})
    return result


def file_path(root, ident):
    if not re.fullmatch(r"[a-f0-9]{32}", ident):
        raise ValueError("Invalid attachment ID")
    return root / ident


def metadata(row):
    return {k: row[k] for k in ("id", "filename", "mime_type", "size_bytes", "sha256")}


def save(c, root, message_id, files, written):
    if files:
        root.mkdir(parents=True, exist_ok=True)
    for item in files:
        path = file_path(root, item["id"])
        with path.open("xb") as output:
            written.append(item["id"])
            output.write(item["data"])
        c.execute("""INSERT INTO attachments(id,message_id,filename,mime_type,size_bytes,sha256)
                     VALUES (?,?,?,?,?,?)""",
                  (item["id"], message_id, item["filename"], item["mime_type"],
                   item["size_bytes"], item["sha256"]))


def remove_files(root, ids):
    for ident in ids:
        try:
            file_path(root, ident).unlink(missing_ok=True)
        except OSError:
            logging.warning("Could not remove local attachment %s", ident)


def history_metadata(c, sid):
    out = {}
    for row in c.execute("""SELECT a.* FROM attachments a JOIN messages m ON m.id=a.message_id
                            WHERE m.session_id=? ORDER BY a.rowid""", (sid,)):
        out.setdefault(row["message_id"], []).append(metadata(row))
    return out


def read_verified(root, item):
    path = file_path(root, item["id"])
    with path.open("rb") as handle:
        data = handle.read(MAX_FILE + 1)
    if len(data) != item["size_bytes"] or hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise ValueError("Attachment unavailable or changed")
    return data


def parts(text, files):
    content = [{"type": "input_text", "text": text}] if text else []
    for item in files:
        mime = item["mime_type"]
        data = item["data"]
        if mime.startswith("image/"):
            content.append({"type": "input_text", "text": "User attachment: " + item["filename"]})
            content.append({"type": "input_image", "image_url": "data:" + mime + ";base64," +
                            base64.b64encode(data).decode("ascii"), "detail": "auto"})
        elif mime == "application/pdf":
            content.append({"type": "input_file", "filename": item["filename"],
                            "file_data": "data:application/pdf;base64," + base64.b64encode(data).decode("ascii")})
        else:
            content.append({"type": "input_text", "text": "User-provided document (" + item["filename"] +
                            "):\n" + data.decode("utf-8-sig")})
    return content


def model_input(past, text, current, root):
    # Current files always win. Replay recent attachments only in the already
    # mode-filtered 20-message history, within a total byte and item budget.
    remaining = MAX_REPLAY - sum(f["size_bytes"] for f in current)
    slots = MAX_FILES - len(current)
    previous = []
    for m in reversed(past[-20:]):
        files = []
        omitted = 0
        for item in m.get("attachments", []):
            if slots <= 0 or item["size_bytes"] > remaining:
                omitted += 1
                continue
            try:
                data = read_verified(root, item)
            except (OSError, ValueError):
                omitted += 1
                continue
            files.append({**item, "data": data})
            remaining -= len(data)
            slots -= 1
        body = m["content"]
        if omitted:
            body += f"\n[{omitted} earlier attachment(s) unavailable in current model context.]"
        previous.append({"role": m["role"], "content": parts(body, files) if files else body})
    previous.reverse()
    previous.append({"role": "user", "content": parts(text, current) if current else text})
    return previous
