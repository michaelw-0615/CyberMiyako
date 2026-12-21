"""Offline tests: no credentials, paid calls, GPU or downloads."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from contextlib import closing
from . import store, ingest, transcribe, cli


class D1Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.db=sqlite3.connect(self.root/"corpus.sqlite")
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(self.db.close)
        store.initialize(self.db)
        self.registry=self.root/"sources.json"
        data=json.loads(Path(__file__).with_name("sources.example.json").read_text())
        for s in data["sources"]: s["rights_ref"]="test authorization"
        self.registry.write_text(json.dumps(data))
        store.sync_sources(self.db,self.registry)
        self.db.commit()

    def test_subtitle_formats(self):
        path=self.root/"sub.vtt"
        path.write_text("WEBVTT\n\n00:00:01.100 --> 00:00:03.500 align:start\nえっ！？ 😀\n\n00:04.000 --> 00:06.000\n（笑）\n",encoding="utf-8")
        doc=transcribe.import_file(self.db,"miyako_youtube","video1",path,"https://www.youtube.com/watch?v=video1",None,"","subject")
        again=transcribe.import_file(self.db,"miyako_youtube","video1",path,"https://www.youtube.com/watch?v=video1",None,"","subject")
        self.assertEqual(doc,again)
        rows=self.db.execute("SELECT * FROM segments ORDER BY ordinal").fetchall()
        self.assertEqual(len(rows),2)
        self.assertEqual((rows[0]["start_ms"],rows[0]["end_ms"],rows[0]["text"]),(1100,3500,"えっ！？ 😀"))
        partition=self.db.execute("SELECT partition FROM documents WHERE id=?",(doc,)).fetchone()[0]
        self.assertEqual(list(cli.eligible(self.db,partition)),[])
        cli.execute(self.db,SimpleNamespace(command="review",sources=self.registry,document=doc,speaker="subject",confirm_reviewed=True,ordinal=None))
        self.assertEqual(len(list(cli.eligible(self.db,partition))),2)
        self.assertEqual(transcribe.parse_subtitles("1\n00:00:01,000 --> 00:00:02,000\nはい"),[(1000,2000,"はい")])

    def test_unknown_and_rights(self):
        file=self.root/"x.txt"; file.write_text("Test")
        with self.assertRaises(ValueError):
            transcribe.import_file(self.db,"early_website","a",file,"https://example.org",None,"","subject")
        doc=transcribe.import_file(self.db,"miyako_note","a",file,"https://note.com/a",None,"","unknown")
        partition=self.db.execute("SELECT partition FROM documents WHERE id=?",(doc,)).fetchone()[0]
        self.assertEqual(list(cli.eligible(self.db,partition)),[])
        self.db.execute("UPDATE sources SET rights_ref='' WHERE id='miyako_note'")
        with self.assertRaises(ValueError):
            transcribe.import_file(self.db,"miyako_note","b",file,"https://note.com/b",None,"","subject")

    def test_x_resume_and_dedup(self):
        calls=[]
        def req(service,endpoint,params):
            calls.append((endpoint,params))
            if endpoint.startswith("users/"):
                return {"data":{"id":"42"}}
            page=2 if params.get("next_token") else 1
            return {"data":[{"id":str(page),"author_id":"42","created_at":"2024-01-02T00:00:00Z","text":"short",
                             "note_tweet":{"text":"long！"}}],"meta":{"next_token":"p2"} if page==1 else {}}
        args=(self.db,"miyako_x","2024-01-01T00:00:00Z","2024-02-01T00:00:00Z",1)
        self.assertEqual(ingest.x_backfill(*args,request=req),1)
        self.assertEqual(ingest.x_backfill(*args,request=req),1)
        self.assertEqual(ingest.x_backfill(*args,request=req),0)
        self.assertEqual(len(calls),4)
        self.assertEqual(calls[-1][1]["next_token"],"p2")
        self.assertEqual(self.db.execute("SELECT count(*) FROM segments WHERE text='long！'").fetchone()[0],2)

    def test_youtube_catalog(self):
        def req(service,endpoint,params):
            if endpoint=="channels":
                return {"items":[{"id":"UC1","contentDetails":{"relatedPlaylists":{"uploads":"UU1"}}}]}
            return {"items":[{"snippet":{"videoOwnerChannelId":"UC1","title":"talk"},"contentDetails":{"videoId":"abc","videoPublishedAt":"2024-01-02T00:00:00Z"}}]}
        self.assertEqual(ingest.youtube_catalog(self.db,"miyako_youtube",1,req),1)
        self.assertEqual(ingest.youtube_catalog(self.db,"miyako_youtube",1,req),0)
        self.assertEqual(ingest.youtube_catalog(self.db,"miyako_youtube",1,req,refresh=True),1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM documents").fetchone()[0],1)

    def test_social_read_only(self):
        path=self.root/"social.sqlite"
        with closing(sqlite3.connect(path)) as sw, sw:
            sw.executescript("CREATE TABLE sources(id,platform,handle); CREATE TABLE social_items(source_id,platform,external_id,published_at,raw_json,url,title);")
            sw.execute("INSERT INTO sources VALUES('s','x','miyako_yumemita')")
            for eid,ref in [("1",[]),("2",[{"type":"retweeted","id":"5"}])]:
                raw={"id":eid,"created_at":"2024-02-02T00:00:00Z","text":"あ！","referenced_tweets":ref}
                sw.execute("INSERT INTO social_items VALUES(?,?,?,?,?,?,?)",("s","x",eid,raw["created_at"],json.dumps(raw),"",""))
        before=store.file_hash(path)
        self.assertEqual(ingest.social_import(self.db,path,"miyako_x"),1)
        self.assertEqual(ingest.social_import(self.db,path,"miyako_x"),0)
        self.assertEqual(store.file_hash(path),before)

    def test_audio_checkpoint_failure_resume(self):
        file=self.root/"audio.wav";file.write_bytes(b"fixture")
        args=(self.db,"miyako_youtube","a",file,"https://www.youtube.com/watch?v=a",None,"","unknown","large-v3","cuda","int8_float16",30)
        job=transcribe.enqueue(*args,probe=lambda p:65000)
        self.assertEqual(transcribe.enqueue(*args,probe=lambda p:65000),job)
        def asr(model,path,a,b):
            if a==30000: raise RuntimeError("simulated crash")
            return [(a,b,"あ",-.1)]
        with self.assertRaises(RuntimeError):
            transcribe.run(self.db,job,3,loader=lambda *a:None,recognizer=asr)
        self.assertEqual(self.db.execute("SELECT next_ms FROM jobs").fetchone()[0],30000)
        result=transcribe.run(self.db,job,3,loader=lambda *a:None,recognizer=lambda m,p,a,b:[(a,b,"う",-.2)])
        self.assertEqual(result["status"],"TRANSCRIBED")
        self.assertEqual(self.db.execute("SELECT count(*) FROM segments").fetchone()[0],3)
        self.assertEqual(self.db.execute("SELECT max(end_ms) FROM segments").fetchone()[0],65000)

    def test_suppress(self):
        s=store.source(self.db,"miyako_x")
        p={"id":"1","created_at":"2024-01-01T00:00:00Z","text":"hi"}
        self.assertTrue(ingest._post(self.db,s,p))
        self.db.execute("INSERT INTO suppressed SELECT source_id,external_id,kind FROM documents")
        self.db.execute("DELETE FROM documents")
        self.assertFalse(ingest._post(self.db,s,p))
        self.assertEqual(self.db.execute("SELECT count(*) FROM segments").fetchone()[0],0)

    def test_lock(self):
        path=self.root/"lock"
        with store.exclusive_lock(path):
            with self.assertRaises(RuntimeError):
                with store.exclusive_lock(path): pass
        with store.exclusive_lock(path): pass


if __name__=="__main__":
    unittest.main()
