"""Offline regression tests for batch, scope and aggregate-only runtime."""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import batch, cli, ingest, store, transcribe, x_alignment


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        db = sqlite3.connect(self.root/"corpus.sqlite")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        self.db = db
        store.initialize(db)
        registry = json.loads((Path(__file__).with_name("sources.example.json")).read_text())
        for item in registry["sources"]:
            item["rights_ref"] = "test authorization"
        self.registry = self.root/"sources.json"
        self.registry.write_text(json.dumps(registry))
        store.sync_sources(db,self.registry)
        db.commit()

    def catalog(self, eid):
        s=store.source(self.db,"miyako_youtube")
        return store.document(self.db,s,eid,"https://www.youtube.com/watch?v="+eid,
                              "2024-01-01T00:00:00Z","Catalog","video","Miyako")

    def test_batch_selection_priority_review_and_resume(self):
        a,b,c="abcdefghijk","lmnopqrstuv","01234567890"
        d=self.catalog(a)
        self.catalog(b)
        self.catalog(c)
        (self.root/(a+".vtt")).write_text("WEBVTT\n\n00:01.000 --> 00:02.000\nTest",encoding="utf-8")
        (self.root/(a+".wav")).write_bytes(b"fake")
        (self.root/(b+".wav")).write_bytes(b"fake")
        ids=self.root/"ids.txt";ids.write_text(a+"\n"+b+"\n")
        result=batch.batch(self.db,"miyako_youtube",self.root,ids,limit=1)
        self.assertEqual(result["actions"][0]["kind"],"subtitle")
        self.assertEqual(result["deferred"],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM segments").fetchone()[0],0)
        enqueue=transcribe.enqueue
        with patch.object(transcribe,"enqueue",side_effect=lambda *args:enqueue(*args,probe=lambda _:60000)):
            result=batch.batch(self.db,"miyako_youtube",self.root,ids,apply=True)
        self.assertEqual(result["failed"],0)
        self.assertEqual(result["actions"][0]["document"],d)
        self.assertIn("job",result["actions"][1])
        r=self.db.execute("SELECT speaker,quality FROM segments").fetchone()
        self.assertEqual(tuple(r),("unknown","caption_unreviewed"))
        repeat=batch.batch(self.db,"miyako_youtube",self.root,ids,apply=True)
        self.assertEqual(repeat["existing"],2)
        self.assertEqual(repeat["actions"],[])
        with patch.object(transcribe,"run",return_value={"status":"PENDING"}) as run:
            batch.run_queue(self.db,"miyako_youtube",max_jobs=1,max_chunks=2)
            run.assert_called_once_with(self.db,result["actions"][1]["job"],2)
        ids.write_text("notincatalog")
        with self.assertRaises(ValueError):
            batch.batch(self.db,"miyako_youtube",self.root,ids)

    def test_bad_file_does_not_prevent_later_item(self):
        a,b="abcdefghijk","lmnopqrstuv"
        self.catalog(a); self.catalog(b)
        (self.root/(a+".srt")).write_text("not a subtitle")
        (self.root/(b+".txt")).write_text("valid")
        ids=self.root/"ids.txt";ids.write_text(a+"\n"+b)
        result=batch.batch(self.db,"miyako_youtube",self.root,ids,apply=True)
        self.assertEqual(result["failed"],1)
        self.assertIn("document",result["actions"][1])

    def add_post(self, eid, partition, text, refs=None):
        s=store.source(self.db,"miyako_x")
        ingest._post(self.db,s,{"id":str(eid),"text":text,"created_at":"2024-01-01T00:00:00Z",
                               "referenced_tweets":refs or []})
        self.db.execute("UPDATE documents SET partition=? WHERE external_id=?",(partition,str(eid)))

    def test_aggregate_scope_and_no_holdout_leak(self):
        self.add_post(1,"development","嬉しい！", [{"type":"replied_to","id":"5"}])
        self.add_post(2,"development","嬉しい！")
        self.add_post(3,"development","HOLDOUT SECRET")
        self.add_post(4,"holdout","HOLDOUT SECRET")
        self.add_post(5,"holdout","another private fixture")
        file=self.root/"article.txt";file.write_text("NOT X")
        document=transcribe.import_file(self.db,"miyako_note","note",file,"https://example.test",
                                      None,"","subject")
        self.db.execute("UPDATE documents SET partition='development' WHERE id=?",(document,))
        self.db.execute("UPDATE segments SET quality='reviewed' WHERE document_id=?",(document,))
        report,profile=x_alignment.analyze(self.db,cli.eligible(self.db),cli.eligible(self.db,"holdout"),"miyako_x")
        self.assertEqual(report["development_input"],3)
        self.assertEqual(report["excluded"],2)
        self.assertEqual(profile["features"]["posts"],1)
        self.assertEqual(profile["features"]["rates"]["exclamation"],1)
        self.assertIn("reply",report["contexts"])
        self.assertNotIn("HOLDOUT SECRET",json.dumps(report))
        self.assertNotIn("嬉しい",json.dumps(profile,ensure_ascii=False))
        self.assertEqual(len(list(cli.scoped_eligible(self.db,"development","miyako_x"))),3)

    def test_atomic_profile_and_non_overwrite(self):
        path=self.root/"profile.json"
        x_alignment.write_json(path,{"a":1})
        with self.assertRaises(FileExistsError):
            x_alignment.write_json(path,{"a":2})
        x_alignment.write_json(path,{"a":3},replace=True)
        self.assertEqual(json.loads(path.read_text()),{"a":3})
