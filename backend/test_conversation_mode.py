"""SQLite migration and runtime mode tests; no API calls or real chat DB."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from contextlib import closing
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient


class ConversationModeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        shutil.copyfile(Path(__file__).with_name("main.py"), root / "main.py")
        with closing(sqlite3.connect(root / "chat.sqlite")) as conn, conn:
            conn.executescript("""
                CREATE TABLE sessions(id TEXT PRIMARY KEY,title TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE messages(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    role TEXT NOT NULL,content TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                INSERT INTO sessions(id,title) VALUES ('legacy','Old chat'), ('exited','Old exit');
                INSERT INTO messages(session_id,role,content) VALUES
                    ('legacy','assistant','Old persona reply'),
                    ('exited','user','EXIT'), ('exited','assistant','See you!');
            """)
        spec = importlib.util.spec_from_file_location("mode_test_app", root / "main.py")
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"MOCK_MODE": "true"}):
            spec.loader.exec_module(self.module)
        self.client = TestClient(self.module.app)
        self.addCleanup(self.client.close)

    def send(self, sid, content, language=None):
        response = self.client.post(f"/api/sessions/{sid}/chat", json={
            "content": content, "language": language,
        })
        self.assertEqual(response.status_code, 200, response.text)
        events = [json.loads(line[6:]) for line in response.text.splitlines()
                  if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "done", events)
        return events

    def session(self, sid):
        return next(r for r in self.client.get("/api/sessions").json() if r["id"] == sid)

    def history(self, sid):
        return self.client.get(f"/api/sessions/{sid}/messages").json()

    def test_legacy_migration(self):
        self.assertEqual(self.session("legacy")["mode"], "conversation")
        self.assertEqual(self.session("exited")["mode"], "assistant")
        self.assertEqual(self.history("exited")[-1]["mode"], "conversation")

    def test_switch_preserves_history_and_isolates_sessions(self):
        sid = self.client.post("/api/sessions").json()["id"]
        other = self.client.post("/api/sessions").json()["id"]
        self.assertEqual(self.session(sid)["mode"], "assistant")
        self.send(sid, "Hello")
        self.assertEqual(self.history(sid)[-1]["mode"], "assistant")
        invalid = self.client.post(f"/api/sessions/{sid}/chat", json={"content": "CONVERSATION"})
        self.assertEqual(invalid.status_code, 422)
        self.send(sid, "CONVERSATION", "ja-JP")
        self.assertEqual(self.session(sid)["language"], "ja-JP")
        self.send(sid, "こんにちは")
        self.assertEqual(self.session(sid)["language"], "ja-JP")
        self.assertEqual(self.history(sid)[-1]["mode"], "conversation")
        self.assertEqual(self.session(other)["mode"], "assistant")
        # EXIT must not need persona resources, a model, or an API key.
        with patch.object(self.module, "MOCK", False), patch.dict(os.environ, {"OPENAI_API_KEY": ""}), patch.object(self.module, "missing_files", side_effect=AssertionError("Unexpected persona load")):
            events = self.send(sid, " EXIT ")
        self.assertEqual(events[0]["message_mode"], "system")
        self.assertEqual(self.session(sid)["mode"], "assistant")
        self.assertIsNone(self.session(sid)["language"])
        self.assertEqual(self.history(sid)[-1]["content"], "Conversation mode ended.")
        self.assertEqual(self.history(sid)[-1]["mode"], "system")
        self.send(sid, "Explain this code")
        self.assertIn("conversation", [m["mode"] for m in self.history(sid)])
        self.assertEqual(self.history(sid)[-1]["mode"], "assistant")
        self.send(sid, "CONVERSATION", "en-US")
        self.assertEqual(self.session(sid)["language"], "en-US")


if __name__ == "__main__":
    unittest.main()
