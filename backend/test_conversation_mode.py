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
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace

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

    def test_hybrid_only_in_active_conversation_and_context_isolated(self):
        from hybrid_retrieval import hybrid_retrieve
        sid = self.client.post("/api/sessions").json()["id"]
        self.send(sid, "Private assistant context")
        self.send(sid, "CONVERSATION", "ja-JP")
        self.send(sid, "ユノちんの来週の配信")

        class Stream:
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                pass
            async def __aiter__(self):
                yield SimpleNamespace(type="response.output_text.delta", delta="test")
                yield SimpleNamespace(type="response.completed")

        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock()
        client.responses.create = AsyncMock(side_effect=lambda **kw: Stream())
        def offline_retrieve(q, past, **kw):
            return hybrid_retrieve(q, past, web_enabled=False, embedding_model="",
                                   social_db=Path(self.temp.name) / "missing.sqlite")

        with patch.dict(os.environ, {"OPENAI_API_KEY": "test"}), \
             patch.object(self.module, "MOCK", False), \
             patch.object(self.module, "RETRIEVAL_ENABLED", True), \
             patch.object(self.module, "HYBRID_RETRIEVAL_ENABLED", True), \
             patch.object(self.module, "LIVE_WEB_ENABLED", False), \
             patch.object(self.module, "hybrid_retrieve", side_effect=offline_retrieve) as lookup, \
             patch("openai.AsyncOpenAI", return_value=client, create=True):
            self.send(sid, "いつ？")
            self.assertEqual(lookup.call_count, 1)
            previous = lookup.call_args.args[1]
            self.assertTrue(any(m["content"] == "ユノちんの来週の配信" for m in previous))
            self.assertFalse(any(m["content"] == "Private assistant context" for m in previous))
            self.assertIn("Hybrid Retrieval Evidence", client.responses.create.call_args.kwargs["instructions"])
            self.assertIn("S2 Active Turn Policy", client.responses.create.call_args.kwargs["instructions"])
            self.send(sid, "EXIT")
            self.send(sid, "General question")
            self.assertEqual(lookup.call_count, 1)
            self.assertNotIn("Hybrid Retrieval Evidence", client.responses.create.call_args.kwargs["instructions"])

            self.assertNotIn("S2 Active Turn Policy", client.responses.create.call_args.kwargs["instructions"])
            self.send(sid, "CONVERSATION", "en-US")
            self.assertNotIn("S2 Active Turn Policy", client.responses.create.call_args.kwargs["instructions"])
            # Failure still sends the turn policy and does not claim a lookup.
            lookup.side_effect = RuntimeError("offline")
            self.send(sid, "I really enjoyed your last stream.")
            prompt = client.responses.create.call_args.kwargs["instructions"]
            self.assertIn("S2 Active Turn Policy", prompt)
            self.assertIn('"retrieval_state": "failed"', prompt)
            self.assertIn('"goal": "social_reaction"', prompt)
            self.assertNotIn("Hybrid Retrieval Evidence", prompt)
            with patch.object(self.module, "HYBRID_RETRIEVAL_ENABLED", False), \
                 patch.object(self.module, "retrieve", return_value={
                     "knowledge": [], "social": {"status": "not_requested", "items": [], "events": []},
                     "embedding_status": "disabled"}):
                self.send(sid, "If you could write a manga with another member, who would you choose?")
                prompt = client.responses.create.call_args.kwargs["instructions"]
                self.assertIn("Local Retrieval Evidence", prompt)
                self.assertIn('"goal": "hypothetical"', prompt)
                self.assertIn('"retrieval_state": "returned"', prompt)
            with patch.object(self.module, "HYBRID_RETRIEVAL_ENABLED", False), \
                 patch.object(self.module, "retrieve", side_effect=RuntimeError("offline")):
                self.send(sid, "Any upcoming livestreams?")
                prompt = client.responses.create.call_args.kwargs["instructions"]
                self.assertIn('"goal": "factual"', prompt)
                self.assertIn('"retrieval_state": "failed"', prompt)
            with patch.object(self.module, "RETRIEVAL_ENABLED", False):
                self.send(sid, "How do you feel about Viola in episode 12?")
                prompt = client.responses.create.call_args.kwargs["instructions"]
                self.assertIn('"frame": "canon"', prompt)
                self.assertIn('"retrieval_state": "disabled"', prompt)
                self.assertIn("The selected conversation language is English", prompt)


if __name__ == "__main__":
    unittest.main()
