"""S3 synthetic fixed-clock integration tests; no web, no real event assertions."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import json
import unittest
from unittest.mock import patch

from hybrid_retrieval import hybrid_retrieve, plan_query, research_query
from knowledge_retrieval import PROJECT_ROOT, ENTITY_REGISTRY
from event_resolution import resolve_events
from structured_knowledge import load_records, search_records
from persona_engine import build_persona_prompt, MAX_PROMPT_CHARS
from session_evidence import SessionEvidence
from social_watch import database

NOW = datetime(2026, 12, 18, 1, tzinfo=timezone.utc)
QUESTIONS = (
    "除了明天的联动之外，接下来七天你还有其他直播计划吗？",
    "Except for tomorrow's collab, any streams in the next seven days?",
    "明日のコラボ以外、これから一週間の配信予定は？",
)


class S3Tests(unittest.TestCase):
    def test_trilingual_calendar(self):
        for q in QUESTIONS:
            with self.subTest(q=q):
                p = plan_query(q, now=NOW, user_timezone="America/New_York")
                t = p["temporal"]
                self.assertEqual(p["tasks"], ["livestream"])
                self.assertEqual(t["calendar_today"], "2026-12-17")
                self.assertEqual(t["window_start"], "2026-12-17T20:00:00-05:00")
                self.assertEqual(t["window_end"], "2026-12-24T20:00:00-05:00")
                self.assertEqual(t["exclusion"]["start"], "2026-12-18T00:00:00-05:00")
                self.assertIn("America/New_York", research_query("livestream", p))
        self.assertEqual(plan_query("明日の配信", now=NOW, user_timezone="")["temporal"]["timezone_basis"], "event_default_user_unknown")
        self.assertEqual(plan_query("日本時間の明日の配信", now=NOW, user_timezone="America/New_York")["window_start"], "2026-12-19T00:00:00+09:00")
        dst = plan_query("tomorrow's streams", now=datetime(2026, 3, 7, 20, tzinfo=timezone.utc), user_timezone="America/New_York")
        self.assertEqual(dst["window_start"], "2026-03-08T00:00:00-05:00")
        self.assertEqual(dst["window_end"], "2026-03-09T00:00:00-04:00")

    def make_evidence(self, query=QUESTIONS[0]):
        return {"plan": plan_query(query, now=NOW, user_timezone="America/New_York"),
                "routes": [{"task": "livestream", "social": {"items": [
                    {"id": 1, "title": "ウミガメのスープ コラボ", "url": "https://youtu.be/abcdefghijk",
                     "scheduled_at": "2026-12-18T12:00:00Z", "live_status": "upcoming"},
                    {"id": 2, "title": "桃鉄2", "url": "https://youtu.be/abcdefghijl",
                     "scheduled_at": "2026-12-19T12:30:00Z", "live_status": "upcoming"},
                ], "events": [
                    {"id": 1, "title": "海龟汤 联动", "scheduled_at": "2026-12-18T21:00:00+09:00",
                     "status": "extracted", "url": "https://x.com/fixture/status/1"}
                ]}}]}

    def test_dedup_exclusion_and_conflict(self):
        for q in QUESTIONS:
            output = resolve_events(self.make_evidence(q))
            self.assertEqual(len(output["events"]), 2)
            self.assertEqual(output["exclusion"]["status"], "resolved")
            self.assertEqual(sum(e["excluded"] for e in output["events"]), 1)
            excluded = next(e for e in output["events"] if e["excluded"])
            self.assertEqual(len(excluded["sources"]), 2)
        evidence = self.make_evidence()
        evidence["routes"][0]["social"]["events"][0]["status"] = "cancelled"
        result = resolve_events(evidence)
        self.assertEqual(result["exclusion"]["status"], "ambiguous_or_unmatched")
        self.assertTrue(any(e["status_conflict"] for e in result["events"]))

    def test_ambiguous_and_prior(self):
        evidence = self.make_evidence()
        rows = evidence["routes"][0]["social"]["items"]
        rows.append({"id": 3, "title": "Different game collab", "url": "https://youtu.be/abcdefghijm",
                     "scheduled_at": rows[0]["scheduled_at"], "live_status": "upcoming"})
        result = resolve_events(evidence)
        self.assertEqual(len(result["events"]), 3)
        self.assertEqual(result["exclusion"]["status"], "ambiguous_or_unmatched")
        cache = SessionEvidence()
        cache.remember("test", evidence, NOW)
        blank = {"plan": evidence["plan"], "routes": []}
        blank["prior_evidence"] = cache.relevant("test", QUESTIONS[0], blank, NOW)
        self.assertTrue(all(e["previous_only"] for e in resolve_events(blank)["events"]))

    def test_sqlite_and_prompt(self):
        with TemporaryDirectory() as temp:
            db = Path(temp) / "social.sqlite"
            with patch.object(database, "SOCIAL_DB_PATH", db):
                database.initialize_database()
            stamp = NOW.isoformat()
            with closing(sqlite3.connect(db)) as conn, conn:
                for source in ("miyako_youtube", "nonoka_x"):
                    conn.execute("INSERT INTO sources(id,platform,name,handle,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                                 (source, source.split("_")[1], source, source, stamp, stamp))
                    conn.execute("INSERT INTO monitor_state(source_id,last_success_at) VALUES (?,?)", (source, stamp))
                for i, source, title, status, scheduled, url in (
                    (1, "miyako_youtube", "ウミガメのスープ コラボ", "upcoming", "2026-12-18T12:00:00Z", "https://youtu.be/abcdefghijk"),
                    (2, "nonoka_x", "藤都子 ウミガメのスープ コラボ 配信予定", "none", None, "https://x.com/fixture/status/1"),
                    (3, "miyako_youtube", "桃鉄2 配信", "upcoming", "2026-12-19T12:30:00Z", "https://youtu.be/abcdefghijl"),
                ):
                    conn.execute("""INSERT INTO social_items(id,source_id,platform,external_id,author,title,url,
                        first_seen_at,last_seen_at,updated_at,published_at,live_status,scheduled_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (i, source, source.split("_")[1], str(i), source, title,
                        url, stamp, stamp, stamp, stamp, status, scheduled))
                conn.execute("""INSERT INTO social_events VALUES (1,'event','livestream','Fixture announcement','2026-12-18T21:00:00+09:00',
                              'JST','extracted','rule',0.75,'藤都子 ウミガメのスープ コラボ https://youtu.be/abcdefghijk',?,?)""", (stamp, stamp))
                conn.execute("INSERT INTO social_event_sources VALUES (1,2)")
            output = hybrid_retrieve(QUESTIONS[0], now=NOW, user_timezone="America/New_York",
                                     social_db=db, embedding_model="", web_enabled=False)
            self.assertEqual(len(output["event_resolution"]["events"]), 2)
            self.assertEqual(output["event_resolution"]["exclusion"]["status"], "resolved")
            self.assertEqual(output["routes"][0]["social"]["window_start"], output["plan"]["window_start"])
            self.assertLess(len(build_persona_prompt("zh-CN", output)), MAX_PROMPT_CHARS)

    def test_dynamic_bounded_retry(self):
        calls = []
        def search(q, model):
            calls.append(q)
            return {"status": "no_cited_evidence", "observations": []}
        with TemporaryDirectory() as temp:
            output = hybrid_retrieve("SECRET123 今週の配信予定は？", now=NOW,
                                     social_db=Path(temp)/"absent.sqlite", embedding_model="",
                                     web_enabled=True, web_model="fixture", search_fn=search)
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        self.assertNotIn("SECRET123", " ".join(calls))
        self.assertEqual([r["status"] for r in output["web"]], ["no_cited_evidence"] * 2)

    def test_structured_validation_and_scene_match(self):
        rows, errors = load_records(PROJECT_ROOT, ENTITY_REGISTRY)
        self.assertEqual(len(rows), 2)
        self.assertFalse(errors)
        p = plan_query("What happened to Miyako and Viola in anime episode 12?", now=NOW)
        with TemporaryDirectory() as temp:
            folder = Path(temp) / "knowledge" / "structured"
            folder.mkdir(parents=True)
            scene = dict(rows[0], id="fixture_scene", kind="scene", episode=12,
                         entities=["miyako", "viola"], observation="Synthetic fixture only.")
            (folder / "fixture.json").write_text(json.dumps([scene, dict(scene, id="bad", sources=[])]))
            hits, report = search_records(temp, ENTITY_REGISTRY, p)
            self.assertEqual([r["id"] for r in hits], ["fixture_scene"])
            self.assertEqual(report["invalid_records"], 1)


if __name__ == "__main__":
    unittest.main()
