import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from . import database as db
from . import x, worker
from .event_extractor import extract_schedule, process_pending_events
from .models import SocialItem

class Phase2DTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name)
        self.enterContext(patch.object(db, "SOCIAL_DB_PATH", path / "test.sqlite"))
        self.enterContext(patch.object(db, "SOCIAL_SOURCES_PATH", path / "sources.json"))
        db.SOCIAL_SOURCES_PATH.write_text(json.dumps({"sources":[{"id":"test_x","platform":"x","name":"Test","handle":"test","poll_interval_minutes":240}]}))
        db.initialize_database()
        db.sync_sources_from_json()

    def test_migration_and_preservation(self):
        item = SocialItem("test_x","x","100","Test","https://x.com/test/status/100")
        db.save_poll_result("test_x",[item],"100")
        db.initialize_database()
        db.sync_sources_from_json()
        self.assertEqual(db.get_monitor_state("test_x")["last_cursor"],"100")
        with db.database_connection() as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],5)
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")

    def test_media_and_incremental(self):
        with patch.object(x,"x_api_get",return_value={"data":[{"id":"101","text":"short","note_tweet":{"text":"long"},"attachments":{"media_keys":["a"]}}],"includes":{"media":[{"media_key":"a","type":"photo","url":"https://example.com/a.jpg"}]}}) as mock:
            items,cursor = x.poll_x({**db.get_sources()[0],"platform_account_id":"123"},"100")
            self.assertEqual(mock.call_args.kwargs["params"]["since_id"],"100")
        self.assertEqual(cursor,"101")
        db.save_poll_result("test_x",items,cursor)
        feed=db.get_social_feed()[0]
        self.assertEqual(feed["content"],"long")
        self.assertEqual(feed["media"][0]["media_key"],"a")

    def test_page_cap(self):
        with patch.object(x,"MAX_PAGES_PER_POLL",1), patch.object(x,"x_api_get",return_value={"data":[{"id":"101"}],"meta":{"next_token":"next"}}):
            with self.assertRaises(x.XPaginationError):
                x.get_recent_posts("123","100")

    def test_event(self):
        item=SocialItem("test_x","x","100","Test","https://x.com/test/status/100",content="12/10 25:30 配信のお知らせ",published_at="2026-12-09T12:00:00+00:00")
        db.save_poll_result("test_x",[item],"100")
        self.assertEqual(process_pending_events(),{"processed":1,"extracted":1})
        self.assertEqual(process_pending_events(),{"processed":0,"extracted":0})
        with db.database_connection() as conn:
            self.assertEqual(conn.execute("SELECT scheduled_at FROM social_events").fetchone()[0],"2026-12-10T16:30:00+00:00")
        self.assertIsNone(extract_schedule("12/10 20:00 and 12/11 21:00",item.published_at,"Asia/Tokyo"))

    def test_retry_window(self):
        db.mark_poll_attempt("test_x")
        db.mark_poll_failure("test_x","XRateLimitError","2099-01-01T00:00:00+00:00")
        self.assertTrue(worker.retry_blocked(db.get_monitor_state("test_x")))
        self.assertFalse(worker.is_poll_due(db.get_sources()[0]))

if __name__ == "__main__":
    unittest.main()
