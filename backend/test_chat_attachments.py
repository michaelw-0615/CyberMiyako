"""Offline migration, attachment lifecycle and Responses input regression."""
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image
from chat_attachments import model_input, validate, AttachmentInput


def upload(name, data):
    return {"filename": name, "data": base64.b64encode(data).decode("ascii")}


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        shutil.copyfile(Path(__file__).with_name("main.py"), root / "main.py")
        spec = importlib.util.spec_from_file_location("attachment_test_app", root / "main.py")
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            spec.loader.exec_module(self.module)
        self.client = TestClient(self.module.app)
        self.addCleanup(self.client.close)
        self.sid = self.client.post("/api/sessions").json()["id"]
        buf = io.BytesIO()
        Image.new("RGB", (2, 2)).save(buf, "PNG")
        self.png = buf.getvalue()

    def send(self, text="", files=None, language=None):
        result = self.client.post(f"/api/sessions/{self.sid}/chat",
                                  json={"content": text, "attachments": files or [], "language": language})
        self.assertEqual(result.status_code, 200, result.text)
        events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "done", events)
        return events

    def test_upload_history_download_and_delete(self):
        events = self.send(files=[upload("図.png", self.png), upload("notes.md", b"hello")])
        files = events[0]["attachments"]
        self.assertEqual(len(files), 2)
        self.assertNotIn("data", files[0])
        rows = self.client.get(f"/api/sessions/{self.sid}/messages").json()
        self.assertEqual(rows[0]["attachments"], files)
        url = f"/api/sessions/{self.sid}/attachments/{files[0]['id']}"
        response = self.client.get(url)
        self.assertEqual(response.content, self.png)
        self.assertEqual(response.headers["content-type"], "image/png")
        other = self.client.post("/api/sessions").json()["id"]
        self.assertEqual(self.client.get(url.replace(self.sid, other)).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/sessions/{self.sid}").status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(list(self.module.UPLOAD_ROOT.iterdir()))

    def test_validation_and_commands(self):
        for files, status in [
            ([upload("../a.png", self.png)], 422),
            ([upload("a.exe", b"bad")], 415),
            ([upload("a.png", b"not png")], 422),
            ([upload("a.txt", b"\xff")], 422),
            ([upload("a.pdf", b"not pdf")], 422),
            ([upload("a.txt", b"ok")]*5, 422),
        ]:
            r = self.client.post(f"/api/sessions/{self.sid}/chat", json={"attachments": files})
            self.assertEqual(r.status_code, status, r.text)
        for command in ("EXIT", "CONVERSATION"):
            r = self.client.post(f"/api/sessions/{self.sid}/chat",
                                 json={"content": command, "attachments": [upload("a.txt", b"ok")]})
            self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get(f"/api/sessions/{self.sid}/messages").json(), [])

    def test_input_parts_pdf_and_text(self):
        files = validate([AttachmentInput(**upload("a.pdf", b"%PDF-1.4\n%%EOF")),
                          AttachmentInput(**upload("a.md", b"hello"))])
        parts = model_input([], "read", files, Path(self.temp.name))[0]["content"]
        self.assertEqual(parts[1]["type"], "input_file")
        self.assertTrue(parts[1]["file_data"].startswith("data:application/pdf;base64,"))
        self.assertIn("hello", parts[2]["text"])

    def test_real_request_shape_replay_and_mode_boundary(self):
        class Stream:
            async def __aenter__(self): return self
            async def __aexit__(self, *args): pass
            async def __aiter__(self):
                yield SimpleNamespace(type="response.output_text.delta", delta="test")
                yield SimpleNamespace(type="response.completed")
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock()
        client.responses.create = AsyncMock(side_effect=lambda **kw: Stream())
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test"}), \
             patch.object(self.module, "MOCK", False), \
             patch.object(self.module, "RETRIEVAL_ENABLED", False), \
             patch("openai.AsyncOpenAI", return_value=client, create=True):
            self.send("image", [upload("a.png", self.png)])
            args = client.responses.create.call_args.kwargs
            self.assertEqual(args["input"][-1]["content"][-1]["type"], "input_image")
            self.assertFalse(args["store"])
            self.send("What color was it?")
            self.assertEqual(client.responses.create.call_args.kwargs["input"][0]["content"][-1]["type"], "input_image")
            self.send("CONVERSATION", language="en-US")
            self.assertEqual(client.responses.create.call_args.kwargs["input"], [{"role": "user", "content": "CONVERSATION"}])


if __name__ == "__main__":
    unittest.main()
