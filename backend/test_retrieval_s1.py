"""Fixed-clock regression tests for aliases, event scope, and evidence continuity."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from entity_resolution import load_registry, resolve
from hybrid_retrieval import hybrid_retrieve, plan_query, web_evidence_kind
from knowledge_retrieval import PROJECT_ROOT, social_search, window
from persona_engine import build_persona_prompt, MAX_PROMPT_CHARS
from session_evidence import SessionEvidence
from social_watch import database

NOW = datetime(2026, 12, 15, 0, tzinfo=timezone.utc)


class AliasTests(unittest.TestCase):
    def test_defaults_and_local_override(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "knowledge"
            folder.mkdir()
            shutil.copyfile(PROJECT_ROOT / "knowledge/entity_aliases.defaults.json",
                            folder / "entity_aliases.defaults.json")
            local = folder / "alias.json"
            local.write_text(json.dumps({"magical_kururu": {"aliases": ["Kururu comic"]}}), encoding="utf-8")
            (folder / "entity_aliases.json").write_text("not json", encoding="utf-8")
            registry, status = load_registry(root)
            self.assertEqual(status[-1]["status"], "invalid")
            for name in ("《魔法露露》", "マジるる", "Kururu comic"):
                self.assertEqual(resolve(name, registry)[0][0]["entity_id"], "magical_kururu")
            self.assertIn("Kururu comic", local.read_text(encoding="utf-8"))

    def test_ambiguous_alias(self):
        entry = {"canonical": "one", "kind": "work", "aliases": ["shared"]}
        other = {"canonical": "two", "kind": "work", "aliases": ["shared"]}
        resolved, ambiguous = resolve("shared", {"a": entry, "b": other})
        self.assertFalse(resolved)
        self.assertEqual(ambiguous[0]["candidates"], ["a", "b"])

    def test_bilingual_prompt_mapping(self):
        result = hybrid_retrieve("《魔法露露》对阿拉蕾有什么影响？", now=NOW,
                                 social_db="missing.sqlite", embedding_model="")
        self.assertIn("magical_kururu", result["plan"]["entities"])
        mapping = next(e for e in result["plan"]["resolved_entities"] if e["entity_id"] == "magical_kururu")
        self.assertIn("魔法露露", mapping["matched_aliases"])
        prompt = build_persona_prompt("zh-CN", retrieved=result)
        self.assertIn("configured name mapping", prompt)
        self.assertIn("マジカルフィジカル☆くるる", prompt)
        self.assertIn("local_hits", result["diagnostics"])

    @patch.dict("os.environ", {"USER_TIMEZONE": ""})
    def test_topic_switch_and_calendar(self):
        p = plan_query("あられさんと律さんの配信を見た。そう言えば、都子さんの今週の配信予定は？", now=NOW)
        self.assertEqual(p["targets"], ["miyako"])
        self.assertEqual(p["window_start"], "2026-12-14T00:00:00+09:00")
        for q in ("December 14", "12月14日", "2026-12-14", "yesterday"):
            self.assertEqual(window(q, NOW)[0].isoformat(), "2026-12-14T00:00:00+09:00")


class EventTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "social.sqlite"
        with patch.object(database, "SOCIAL_DB_PATH", self.db):
            database.initialize_database()
        stamp = NOW.isoformat()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            for source in ("miyako_youtube", "nonoka_x", "yuno_youtube", "yumemita_x"):
                conn.execute("INSERT INTO sources(id,platform,name,handle,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                             (source, source.split("_")[1], source, source, stamp, stamp))
                conn.execute("INSERT INTO monitor_state(source_id,last_success_at) VALUES (?,?)", (source, stamp))
            for n, (source, title, status, scheduled) in enumerate((
                ("nonoka_x", "12月18日 21時 藤都子とあられとの配信予定", "none", None),
                ("yuno_youtube", "Unrelated Yuno stream", "upcoming", "2026-12-18T12:00:00Z"),
                ("miyako_youtube", "Miyako stream", "upcoming", "2026-12-19T12:00:00Z"),
                ("yumemita_x", "Yuno 配信予定", "none", None),
            )):
                conn.execute("""INSERT INTO social_items(source_id,platform,external_id,author,title,url,
                    first_seen_at,last_seen_at,updated_at,published_at,live_status,scheduled_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (source, source.split("_")[1], str(n), source, title,
                    "https://example.invalid/"+str(n), stamp, stamp, stamp, stamp, status, scheduled))

    def lookup(self, query, **kw):
        return hybrid_retrieve(query, now=NOW, social_db=self.db, embedding_model="", **kw)

    def test_cross_member_fixed_clock(self):
        questions = ("Any livestream plans for Miyako this week?", "都子本周有直播计划吗？",
                     "都子さんの今週の配信予定は？")
        item_sets = []
        for q in questions:
            result = self.lookup(q)
            route = result["routes"][0]
            self.assertEqual(route["event_evidence"]["native_upcoming_in_window"], 1)
            ids = {r["source_id"] for r in route["social"]["items"]}
            self.assertIn("nonoka_x", ids)
            self.assertNotIn("yuno_youtube", ids)
            self.assertNotIn("yumemita_x", ids)
            item_sets.append(ids)
        self.assertTrue(all(ids == item_sets[0] for ids in item_sets))
        default = self.lookup("Any livestream plans this week?")
        self.assertNotIn("yumemita_x", {r["source_id"] for r in default["routes"][0]["social"]["items"]})
        self.assertIn("nonoka_x", {r["source_id"] for r in default["routes"][0]["social"]["items"]})
        team = self.lookup("Any stream plans for the rest of the team this week?")
        self.assertIn("yuno_youtube", {r["source_id"] for r in team["routes"][0]["social"]["items"]})

    def test_source_only_not_event(self):
        for url, expected in (
            ("https://www.youtube.com/@miyako_yumemita", "source_only_or_unclassified"),
            ("https://www.youtube.com/watch?v=abc", "specific_source_candidate"),
            ("https://x.com/nonoka_yumemita/status/123", "specific_source_candidate"),
        ):
            self.assertEqual(web_evidence_kind({"observations": [{"sources": [{"url": url}]}]}), expected)

    def test_evidence_continuity(self):
        store = SessionEvidence()
        evidence = self.lookup("Any livestream plans?")
        store.remember("one", evidence, now=NOW)
        followup = "Perhaps you're too tired after yesterday's morning streaming"
        prior = store.relevant("one", followup, {"plan": {"tasks": ["local"]}}, NOW)
        self.assertTrue(prior)
        current = hybrid_retrieve(followup, now=NOW, social_db="missing.sqlite", embedding_model="")
        current["prior_evidence"] = prior
        prompt = build_persona_prompt("en-US", retrieved=current)
        self.assertIn("Miyako stream", prompt)
        self.assertIn("failed refresh", prompt)
        self.assertLess(len(prompt), MAX_PROMPT_CHARS)
        self.assertFalse(store.relevant("two", followup, current, NOW))
        self.assertFalse(store.relevant("one", "How do you feel about art?", {}, NOW))
        self.assertFalse(store.relevant("one", followup, current, NOW+timedelta(hours=7)))
        store.clear("one")
        self.assertFalse(store.relevant("one", followup, current, NOW))


if __name__ == "__main__":
    unittest.main()
