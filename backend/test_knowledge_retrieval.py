"""Offline retrieval tests using a temporary Social Watch database."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from knowledge_retrieval import retrieve, social_search, static_search
from persona_engine import build_persona_prompt

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


class KnowledgeRetrievalTests(unittest.TestCase):
    def test_multilingual_knowledge(self):
        for query, heading in (
            ("ユノちんは誰？", "REL-005"),
            ("阿拉蕾是都子的粉丝吗", "REL-002"),
            ("What happened with Viola in episode 12?", "E013"),
            ("漫画家の経歴", "3. Professional History"),
        ):
            with self.subTest(query=query):
                rows, status = static_search(query)
                headings = {r["heading"] for r in rows}
                self.assertIn(heading, headings)
                self.assertIn("2. Education", headings)
                self.assertEqual(status, "disabled")

    def test_embedding_failure_falls_back(self):
        expected, _ = static_search("ユノちん")
        with patch("knowledge_retrieval.semantic_rank", side_effect=RuntimeError):
            actual, status = static_search("ユノちん", embedding_model="test")
        self.assertEqual(actual, expected)
        self.assertEqual(status, "fallback")


class SocialRetrievalTests(unittest.TestCase):
    def setUp(self):
        from social_watch import database
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "social.sqlite"
        with patch.object(database, "SOCIAL_DB_PATH", self.db):
            database.initialize_database()
        stamp = NOW.isoformat()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            for source in ("miyako_youtube", "yuno_youtube", "yumemita_x"):
                conn.execute("""INSERT INTO sources(id,platform,name,handle,created_at,updated_at)
                                VALUES (?,?,?,?,?,?)""", (source, source.split("_")[1], source, source, stamp, stamp))
                conn.execute("INSERT INTO monitor_state(source_id,last_success_at) VALUES (?,?)",
                             (source, stamp if source != "yuno_youtube" else "2026-12-01T00:00:00Z"))
            for source, title, status, time in (
                ("miyako_youtube", "Upcoming stream", "upcoming", "2026-12-22T12:00:00Z"),
                ("miyako_youtube", "Other stream", "upcoming", "2026-12-30T12:00:00Z"),
                ("yuno_youtube", "Yuno stream", "upcoming", "2026-12-23T12:00:00Z"),
                ("yumemita_x", "Concert announcement", "none", None),
            ):
                conn.execute("""INSERT INTO social_items(source_id,platform,external_id,author,title,url,
                               first_seen_at,last_seen_at,updated_at,published_at,live_status,scheduled_at)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                             (source, source.split("_")[1], title, source, title,
                              "https://example.invalid/"+title.replace(" ", "-"),
                              stamp, stamp, stamp, stamp, status, time))
            conn.execute("""INSERT INTO social_events VALUES
                (1,'event','concert','Tour 2027','2027-02-01T10:00:00Z','JST',
                 'needs_review','rule',0.5,'test evidence',?,?)""", (stamp, stamp))
            conn.execute("INSERT INTO social_event_sources VALUES (1,4)")
            conn.execute("INSERT INTO event_processing_state VALUES (4,0,'test')")

    @patch.dict("os.environ", {"USER_TIMEZONE": ""})
    def test_native_schedule_and_window(self):
        result = social_search("来週の生配信スケジュール", self.db, NOW)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["window_start"], "2026-12-21T00:00:00+09:00")
        self.assertEqual(result["items"][0]["title"], "Upcoming stream")
        self.assertTrue(result["items"][0]["in_requested_window"])
        other = next(r for r in result["items"] if r["title"] == "Other stream")
        self.assertFalse(other["in_requested_window"])
        self.assertNotIn("yuno_youtube", {r["source_id"] for r in result["items"]})
        self.assertEqual(social_search("ユノちんの来週の配信", self.db, NOW)["items"][0]["title"], "Yuno stream")
        self.assertTrue(social_search("ユノちんの来週の配信", self.db, NOW)["source_health"][0]["stale"])

    def test_candidates_revision_and_prompt(self):
        result = retrieve("Any concerts next year?", social_db=self.db, embedding_model="", now=NOW)
        event = result["social"]["events"][0]
        self.assertEqual(event["title"], "Tour 2027")
        self.assertEqual(event["status"], "needs_review")
        self.assertNotEqual(event["revision"], event["processed_revision"])
        prompt = build_persona_prompt("en-US", retrieved=result)
        self.assertIn("Tour 2027", prompt)
        self.assertIn("untrusted reference data", prompt)
        self.assertNotIn("Tour 2027", build_persona_prompt("en-US"))

    def test_missing_or_not_requested(self):
        self.assertEqual(social_search("来週の配信", self.db.with_name("missing.sqlite"), NOW)["status"], "database_missing")
        self.assertEqual(social_search("漫画家と思考", self.db, NOW)["status"], "not_requested")


if __name__ == "__main__":
    unittest.main()
