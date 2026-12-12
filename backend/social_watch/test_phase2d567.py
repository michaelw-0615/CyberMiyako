import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from . import database as db
from .models import SocialItem
from .event_extractor import process_pending_events
from .event_matcher import grouped_events, youtube_id
from .router import router

class TestPhase2D567(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db,"SOCIAL_DB_PATH",Path(tmp.name)/"db.sqlite"))
        self.enterContext(patch.object(db,"SOCIAL_SOURCES_PATH",Path(tmp.name)/"sources.json"))
        db.SOCIAL_SOURCES_PATH.write_text(json.dumps({"sources":[
            {"id":key,"platform":platform,"name":key,"handle":key,"event_types":["new_post","scheduled_stream","schedule_changed"]}
            for key,platform in [("a","x"),("b","x"),("yt","youtube")]]}))
        db.initialize_database()
        db.sync_sources_from_json()
        app=FastAPI()
        app.include_router(router)
        self.client=TestClient(app)

    def post(self,source,id,text,metadata="{}"):
        db.save_social_item(SocialItem(source,"x",id,source,f"https://x.com/{source}/status/{id}",content=text,published_at="2099-01-01T00:00:00+00:00",metadata_json=metadata))

    def test_group_and_provenance(self):
        self.post("a","1","2099/01/02 20:00 配信のお知らせ https://youtu.be/abcdefghijk")
        self.post("b","2","2099/01/02 21:00 配信のお知らせ https://www.youtube.com/watch?v=abcdefghijk")
        self.post("b","3","2099/01/02 20:00 配信のお知らせ")
        db.save_social_item(SocialItem("yt","youtube","abcdefghijk","yt","https://youtu.be/abcdefghijk",live_status="upcoming",scheduled_at="2099-01-02T11:00:00+00:00"))
        process_pending_events()
        events=grouped_events()
        self.assertEqual(len(events),2)
        group=next(e for e in events if e["event_key"]=="youtube:abcdefghijk")
        self.assertEqual(len(group["sources"]),2)
        self.assertTrue(group["schedule_conflict"])
        self.assertIsNotNone(group["youtube_item_id"])
        self.assertEqual(len(db.get_social_feed()),4)
        self.assertIsNone(youtube_id("https://youtube.com.evil.example/watch?v=abcdefghijk"))

    def test_feed_search(self):
        self.post("a","1","配信 100%")
        self.post("b","2","other")
        r=self.client.get("/feed",params={"q":"100%","source_id":"a","date_from":"2099-01-01","date_to":"2099-01-01"})
        self.assertEqual(r.status_code,200)
        self.assertEqual([i["external_id"] for i in r.json()],["1"])
        self.assertEqual(self.client.get("/feed",params={"date_from":"oops"}).status_code,422)
        self.assertEqual(len(self.client.get("/feed",params={"limit":1,"offset":1}).json()),1)

    def test_desktop_cursor(self):
        self.post("a","1","ordinary")
        base=self.client.get("/desktop-alerts").json()
        self.assertEqual(base["alerts"],[])
        db.save_social_item(SocialItem("yt","youtube","abcdefghijk","yt","https://youtu.be/abcdefghijk",live_status="upcoming"))
        self.post("b","2","ordinary")
        result=self.client.get("/desktop-alerts",params={"after":base["cursor"]}).json()
        self.assertEqual([a["event_type"] for a in result["alerts"]],["scheduled_stream"])
        self.assertEqual(self.client.get("/desktop-alerts",params={"after":result["cursor"]}).json()["alerts"],[])

if __name__=="__main__":
    unittest.main()
