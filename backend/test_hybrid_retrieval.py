"""Patch B regression tests; no network or real accounts."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from hybrid_retrieval import (
    plan_query, hybrid_retrieve, parse_web_response, research_query, web_research, public_url,
)
from persona_engine import build_persona_prompt, MAX_PROMPT_CHARS
from knowledge_retrieval import static_search, window
from social_watch import database

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


def cited():
    return {"status": "completed", "output": [
        {"type": "web_search_call", "status": "completed"},
        {"type": "message", "content": [{"type": "output_text", "text": "Fixture announcement, not real.",
           "annotations": [{"type": "url_citation", "url": "https://bang-dream.com/example", "title": "Fixture"}]}]}
    ]}


class RoutingTests(unittest.TestCase):
    def test_trilingual_compound(self):
        for question in ("Any upcoming concerts or livestreams?", "最近有什么演出和直播计划？",
                         "今後のライブと配信予定は？"):
            with self.subTest(question=question):
                self.assertEqual(plan_query(question, now=NOW)["tasks"], ["concert", "livestream"])
        self.assertEqual(plan_query("来週のライブ配信予定は？", now=NOW)["tasks"], ["livestream"])

    def test_japanese_recent_thought(self):
        self.assertEqual(plan_query("最近、ビオラさんのことを思っています。", now=NOW)["tasks"], ["local"])
        p = plan_query("アニメゆめみたの12話についてどう思う？最近、君とビオラさんのことを思っています。", now=NOW)
        self.assertEqual(p["tasks"], ["fictional"])
        self.assertEqual(p["episode"], 12)

    @patch.dict("os.environ", {"USER_TIMEZONE": ""})
    def test_context_and_calendar(self):
        p = plan_query("那场是什么时候？", [{"role": "user", "content": "ユノちんの来週の配信"}], NOW)
        self.assertTrue(p["context_used"])
        self.assertEqual(p["tasks"], ["livestream"])
        self.assertEqual(p["targets"], ["yuno"])
        self.assertEqual(p["window_start"], "2026-12-21T00:00:00+09:00")
        p = plan_query("那场是什么时候？", [{"role": "assistant", "content": "Yuno stream next week"}], NOW)
        self.assertEqual(p["tasks"], ["local"])
        self.assertEqual(window("next month", NOW)[0].isoformat(), "2027-01-01T00:00:00+09:00")

    def test_entity_alias_is_not_usage(self):
        for title in ("魔法露露", "マジるる", "マジカルフィジカル☆くるる"):
            p = plan_query(title)
            self.assertIn("magical_kururu", p["entities"])
            self.assertEqual(p["tasks"], ["work"])
            rows, _ = static_search(title, focus="entity")
            self.assertIn("E009", {r["heading"] for r in rows})
        self.assertEqual(plan_query("「ユノちん」「ユノち」の呼び方って誰が使ってるの？")["tasks"], ["nickname"])

    def test_url_and_privacy(self):
        self.assertIsNone(public_url("http://localhost/secret"))
        self.assertIsNone(public_url("https://x.com@evil.example/status/1"))
        self.assertEqual(public_url("https://www.youtube.com/watch?v=abc&t=23s&token=secret"),
                         "https://www.youtube.com/watch?v=abc&t=23s")
        q = "Here is a private detail SECRET123. Any upcoming concerts?"
        p = plan_query(q, now=NOW)
        self.assertNotIn("SECRET123", research_query("concert", p))
        p = plan_query("请看 https://x.com/miyako_yumemita/status/2131948473306210668")
        self.assertEqual(p["tasks"], ["public_url"])
        self.assertIn("2131948473306210668", research_query("public_url", p))


class HybridTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "social.sqlite"
        with patch.object(database, "SOCIAL_DB_PATH", self.db):
            database.initialize_database()
        stamp = NOW.isoformat()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            for source in ("miyako_youtube", "miyako_x", "yumemita_x"):
                conn.execute("INSERT INTO sources(id,platform,name,handle,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                             (source, source.split("_")[1], source, source, stamp, stamp))
                conn.execute("INSERT INTO monitor_state(source_id,last_success_at) VALUES (?,?)", (source, stamp))
            for source, title, status, scheduled in (
                ("miyako_youtube", "Upcoming stream", "upcoming", "2026-12-22T12:00:00Z"),
                ("yumemita_x", "Tour concert announcement", "none", None),
                ("miyako_x", "来週配信します！詳細は後ほど", "none", None),
            ):
                conn.execute("""INSERT INTO social_items(source_id,platform,external_id,author,title,url,
                    first_seen_at,last_seen_at,updated_at,published_at,live_status,scheduled_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (source, source.split("_")[1], title, source, title,
                        "https://example.invalid/"+str(len(title)), stamp, stamp, stamp, stamp, status, scheduled))
            conn.execute("""INSERT INTO social_events VALUES (1,'event','concert','Tour','2027-02-01T10:00:00Z',
                          'JST','needs_review','rule',0.5,'test fixture',?,?)""", (stamp, stamp))
            conn.execute("INSERT INTO social_event_sources VALUES (1,2)")
            conn.execute("""INSERT INTO social_events VALUES (2,'stream','livestream','Tentative stream',NULL,
                           'JST','extracted','rule',0.5,'test fixture',?,?)""", (stamp, stamp))
            conn.execute("INSERT INTO social_event_sources VALUES (2,3)")

    def retrieve(self, q, **kwargs):
        return hybrid_retrieve(q, now=NOW, social_db=self.db, embedding_model="", **kwargs)

    def test_independent_events_and_untimed_post(self):
        output = self.retrieve("Any upcoming concerts or livestreams?")
        concert, stream = output["routes"]
        self.assertEqual(concert["task"], "concert")
        self.assertEqual([r["event_type"] for r in concert["social"]["events"]], ["concert"])
        self.assertEqual([r["event_type"] for r in stream["social"]["events"]], ["livestream"])
        self.assertIn("来週配信します！詳細は後ほど", [r["title"] for r in stream["social"]["items"]])
        self.assertIsNone(stream["social"]["events"][0]["scheduled_at"])
        self.assertNotIn("Upcoming stream", [r["title"] for r in concert["social"]["items"]])
        self.assertTrue(all(x["status"] == "disabled" for x in output["web"]))

    def test_episode_profile_not_sufficient(self):
        result = self.retrieve("アニメゆめみたの12話についてどう思う？最近、君とビオラさんのことを思っています。")
        self.assertIn("E013", [r["heading"] for r in result["knowledge"]])
        self.assertEqual(result["routes"][0]["local_coverage"], "missing")
        self.assertNotIn("social", result["routes"][0])
        prompt = build_persona_prompt("ja-JP", retrieved=result)
        self.assertIn("Generic character profiles are not episode summaries", prompt)
        self.assertIn("Persona Fallback Policy", prompt)
        self.assertLess(len(prompt), MAX_PROMPT_CHARS)

    def test_live_refresh_and_failure(self):
        calls = []
        def search(q, m):
            calls.append(q)
            if len(calls) == 2:
                raise RuntimeError("should not leak")
            return parse_web_response(cited())
        result = self.retrieve("Any upcoming concerts or livestreams?", web_enabled=True, web_model="fake", search_fn=search)
        self.assertEqual(len(calls), 2)
        self.assertEqual([r["status"] for r in result["web"]], ["cited_search_summary", "unavailable"])
        self.assertIn("https://bang-dream.com/example", build_persona_prompt("en-US", retrieved=result))
        self.assertIn("Upcoming stream", build_persona_prompt("en-US", retrieved=result))
        # Web retrieval doesn't modify the read-only Social Watch records.
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM social_items").fetchone()[0], 3)

    def test_search_disabled_and_budget(self):
        fn = MagicMock(return_value=parse_web_response(cited()))
        self.retrieve("最近有直播计划吗？", web_enabled=False, web_model="fake", search_fn=fn)
        fn.assert_not_called()
        result = self.retrieve("Any upcoming concerts or livestreams? https://x.com/miyako_yumemita/status/2131947224179302431",
                               web_enabled=True, web_model="fake", search_fn=fn)
        self.assertEqual(fn.call_count, 2)
        self.assertEqual(result["web"][-1]["status"], "budget_exhausted")

    def test_search_response_gate(self):
        payload = cited()
        self.assertEqual(parse_web_response(payload)["status"], "cited_search_summary")
        payload["output"][1]["content"][0]["annotations"] = []
        self.assertEqual(parse_web_response(payload)["status"], "no_cited_evidence")
        payload["output"].pop(0)
        self.assertEqual(parse_web_response(payload)["status"], "no_completed_search")

    def test_sdk_request_mock(self):
        instance = MagicMock()
        instance.__enter__.return_value = instance
        instance.responses.create.return_value = SimpleNamespace(model_dump=cited)
        factory = MagicMock(return_value=instance)
        with patch.dict("sys.modules", {"openai": SimpleNamespace(OpenAI=factory)}):
            self.assertEqual(web_research("public topic", "fake")["status"], "cited_search_summary")
        kwargs = instance.responses.create.call_args.kwargs
        self.assertEqual(kwargs["tools"][0]["type"], "web_search")
        self.assertEqual(kwargs["max_tool_calls"], 2)
        self.assertFalse(kwargs["store"])


if __name__ == "__main__":
    unittest.main()
