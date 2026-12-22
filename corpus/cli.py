"""D1 command line. All operational UI/log messages are English."""
import argparse
import json
import shutil
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from . import store, ingest, transcribe, batch, x_alignment


def bounded(lo,hi):
    def check(x):
        n=int(x)
        if not lo<=n<=hi:
            raise argparse.ArgumentTypeError(f"Expected {lo}..{hi}")
        return n
    return check


def parser():
    p=argparse.ArgumentParser(description="CyberMiyako D1 offline corpus")
    p.add_argument("--db",type=Path,default=store.DEFAULT_DB)
    p.add_argument("--sources",type=Path,default=store.DEFAULT_SOURCES)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    sub.add_parser("gpu-check")
    q=sub.add_parser("stats"); q.add_argument("--source")
    q=sub.add_parser("social-import"); q.add_argument("source"); q.add_argument("--social-db",type=Path)
    q=sub.add_parser("x-backfill"); q.add_argument("source"); q.add_argument("--start",required=True); q.add_argument("--end",required=True)
    q.add_argument("--pages",type=bounded(1,10),default=1); q.add_argument("--allow-paid",action="store_true")
    q=sub.add_parser("youtube-catalog"); q.add_argument("source"); q.add_argument("--pages",type=bounded(1,100),default=10); q.add_argument("--refresh",action="store_true")
    for name in ("import-file","enqueue"):
        q=sub.add_parser(name)
        q.add_argument("source"); q.add_argument("id"); q.add_argument("file",type=Path)
        q.add_argument("--url",required=True); q.add_argument("--published"); q.add_argument("--title",default="")
        q.add_argument("--speaker",choices=["subject","unknown"],default="unknown")
        if name=="enqueue":
            q.add_argument("--model",choices=["small","medium","large-v3","large-v3-turbo"],default="large-v3")
            q.add_argument("--device",choices=["cuda","cpu"],default="cuda")
            q.add_argument("--compute",choices=["int8","int8_float16","float16","float32"],default="int8_float16")
            q.add_argument("--chunk-seconds",type=bounded(30,600),default=300)
    q=sub.add_parser("run"); q.add_argument("job",type=int); q.add_argument("--max-chunks",type=bounded(1,1000),default=12)
    q=sub.add_parser("review"); q.add_argument("document",type=int); q.add_argument("--speaker",choices=["subject","unknown"],required=True)
    q.add_argument("--confirm-reviewed",action="store_true")
    q.add_argument("--ordinal",type=int,help="Review one segment instead of the entire document")
    q=sub.add_parser("list"); q.add_argument("--source"); q.add_argument("--limit",type=bounded(1,10000),default=100)
    q=sub.add_parser("show"); q.add_argument("document",type=int)
    q=sub.add_parser("remove"); q.add_argument("document",type=int); q.add_argument("--confirm",action="store_true")
    q=sub.add_parser("suppress"); q.add_argument("document",type=int); q.add_argument("--confirm",action="store_true")
    q=sub.add_parser("purge-source"); q.add_argument("source"); q.add_argument("--confirm",action="store_true")
    q=sub.add_parser("restore"); q.add_argument("source"); q.add_argument("id"); q.add_argument("kind",choices=["video","post","article"]); q.add_argument("--confirm",action="store_true")
    q=sub.add_parser("export"); q.add_argument("output",type=Path); q.add_argument("--partition",choices=["development","holdout"],default="development")
    q.add_argument("--source")
    q=sub.add_parser("youtube-batch"); q.add_argument("source"); q.add_argument("directory",type=Path)
    q.add_argument("--ids",type=Path); q.add_argument("--limit",type=bounded(1,10000),default=30)
    q.add_argument("--apply",action="store_true")
    q.add_argument("--model",choices=["small","medium","large-v3","large-v3-turbo"],default="large-v3-turbo")
    q.add_argument("--device",choices=["cuda","cpu"],default="cuda")
    q.add_argument("--compute",choices=["int8","int8_float16","float16","float32"],default="int8_float16")
    q.add_argument("--chunk-seconds",type=bounded(30,600),default=300)
    q=sub.add_parser("run-queue"); q.add_argument("source")
    q.add_argument("--max-jobs",type=bounded(1,1000),default=3)
    q.add_argument("--max-chunks",type=bounded(1,1000),default=12)
    q.add_argument("--retry-failed",action="store_true")
    q=sub.add_parser("x-analyze"); q.add_argument("source"); q.add_argument("output",type=Path)
    q.add_argument("--publish",action="store_true")
    return p


def default_social_db():
    from dotenv import load_dotenv
    import os
    load_dotenv(store.ROOT/"backend"/".env")
    path=Path(os.getenv("SOCIAL_DB_PATH","../data/social/social.sqlite")).expanduser()
    return path if path.is_absolute() else store.ROOT/"backend"/path


def eligible(db,partition="development"):
    return db.execute("""SELECT d.id,d.external_id,d.url,d.published_at,d.kind,d.partition,
       d.rights_ref,s.platform,g.ordinal,g.start_ms,g.end_ms,g.speaker,g.text,g.quality
       FROM documents d JOIN sources s ON d.source_id=s.id JOIN segments g ON d.id=g.document_id
       WHERE d.partition=? AND d.status IN ('READY','TRANSCRIBED')
       AND s.rights_ref<>'' AND d.rights_ref=s.rights_ref
       AND s.subject='Miyako' AND g.speaker=s.subject
       AND g.quality IN ('source_text','reviewed') ORDER BY d.id,g.ordinal""",(partition,))


def scoped_eligible(db, partition, source_id=None):
    if source_id is None:
        yield from eligible(db, partition)
        return
    store.source(db, source_id)
    ids = {r[0] for r in db.execute("SELECT id FROM documents WHERE source_id=?", (source_id,))}
    yield from (r for r in eligible(db, partition) if r["id"] in ids)


def execute(db,a):
    c=a.command
    if c=="init":
        a.sources.parent.mkdir(parents=True,exist_ok=True)
        if not a.sources.exists():
            shutil.copyfile(Path(__file__).with_name("sources.example.json"),a.sources)
        return {"sources":store.sync_sources(db,a.sources),"database":str(a.db)}
    # Re-read permission changes and scope before each operation.
    store.sync_sources(db,a.sources)
    if c=="status": return store.report(db)
    if c=="gpu-check": return transcribe.gpu_info()
    if c=="social-import": return {"imported":ingest.social_import(db,a.social_db or default_social_db(),a.source)}
    if c=="x-backfill":
        if not a.allow_paid: raise ValueError("Paid X reads require --allow-paid")
        return {"imported":ingest.x_backfill(db,a.source,a.start,a.end,a.pages)}
    if c=="youtube-catalog": return {"cataloged":ingest.youtube_catalog(db,a.source,a.pages,refresh=a.refresh)}
    if c=="youtube-batch":
        return batch.batch(db,a.source,a.directory,a.ids,a.limit,a.apply,a.model,a.device,a.compute,a.chunk_seconds)
    if c=="run-queue":
        return batch.run_queue(db,a.source,a.max_jobs,a.max_chunks,a.retry_failed)
    if c=="x-analyze":
        store.source(db,a.source,"x",True)
        report,profile=x_alignment.analyze(db,eligible(db,"development"),eligible(db,"holdout"),a.source)
        profile_path=store.ROOT/"data"/"corpus"/"alignment"/"x_profile.json"
        if a.output.resolve()==profile_path.resolve():
            raise ValueError("Report output must differ from the runtime profile")
        if a.publish and (a.db.resolve()!=store.DEFAULT_DB.resolve() or
                          a.sources.resolve()!=store.DEFAULT_SOURCES.resolve() or a.source!="miyako_x"):
            raise ValueError("Publishing requires the default corpus and miyako_x")
        if a.publish and profile["features"]["posts"]<x_alignment.MIN_PROFILE_POSTS:
            raise ValueError("At least 50 unique development posts required to publish")
        x_alignment.write_json(a.output,report)
        if a.publish:
            x_alignment.write_json(profile_path,profile,replace=True)
        return {"report":str(a.output),"development_posts":profile["features"]["posts"],
                "published":a.publish,"profile":str(profile_path) if a.publish else None}
    if c=="import-file": return {"document":transcribe.import_file(db,a.source,a.id,a.file,a.url,a.published,a.title,a.speaker)}
    if c=="enqueue": return {"job":transcribe.enqueue(db,a.source,a.id,a.file,a.url,a.published,a.title,a.speaker,a.model,a.device,a.compute,a.chunk_seconds)}
    if c=="run": return transcribe.run(db,a.job,a.max_chunks)
    if c=="list":
        return [dict(r) for r in db.execute("SELECT id,source_id,external_id,title,status,partition,published_at FROM documents WHERE (? IS NULL OR source_id=?) ORDER BY id DESC LIMIT ?",(a.source,a.source,a.limit))]
    if c=="show":
        return {"document":dict(db.execute("SELECT * FROM documents WHERE id=?",(a.document,)).fetchone()),
                "segments":[dict(r) for r in db.execute("SELECT * FROM segments WHERE document_id=? ORDER BY ordinal",(a.document,))]}
    if c=="review":
        if not a.confirm_reviewed: raise ValueError("Manual transcript review requires --confirm-reviewed")
        doc=db.execute("SELECT * FROM documents WHERE id=?",(a.document,)).fetchone()
        if not doc or doc["status"] not in ("TRANSCRIBED","READY"): raise ValueError("Document is not ready for review")
        s=store.source(db,doc["source_id"],require_rights=True)
        who=transcribe._speaker(s,a.speaker)
        n=db.execute("UPDATE segments SET speaker=?,quality='reviewed' WHERE document_id=? AND (? IS NULL OR ordinal=?)",
                     (who,a.document,a.ordinal,a.ordinal)).rowcount
        return {"reviewed":n}
    if c in ("remove","suppress"):
        if not a.confirm: raise ValueError("Removal requires --confirm")
        if c=="suppress":
            db.execute("INSERT OR IGNORE INTO suppressed SELECT source_id,external_id,kind FROM documents WHERE id=?",(a.document,))
        return {"removed":db.execute("DELETE FROM documents WHERE id=?",(a.document,)).rowcount}
    if c=="purge-source":
        if not a.confirm: raise ValueError("Purge requires --confirm")
        row=store.source(db,a.source)
        if row["rights_ref"]: raise ValueError("Clear rights_ref in source registry before purging")
        return {"removed":db.execute("DELETE FROM documents WHERE source_id=?",(a.source,)).rowcount}
    if c=="restore":
        if not a.confirm: raise ValueError("Restore requires --confirm")
        return {"restored":db.execute("DELETE FROM suppressed WHERE source_id=? AND external_id=? AND kind=?",(a.source,a.id,a.kind)).rowcount}
    if c=="stats":
        chars=Counter(); punctuation=Counter(); n=0
        import unicodedata
        for r in scoped_eligible(db,"development",getattr(a,"source",None)):
            n+=1; chars.update(r["text"])
            punctuation.update(ch for ch in r["text"] if unicodedata.category(ch).startswith(("P","S")))
        return {"eligible_segments":n,"characters":chars.total(),"punctuation_and_symbols":punctuation.most_common(30)}
    if c=="export":
        # Explicit local export only; no model call and no automatic runtime update.
        count=0
        with a.output.open("x",encoding="utf-8") as f:
            for r in scoped_eligible(db,a.partition,getattr(a,"source",None)):
                f.write(json.dumps(dict(r),ensure_ascii=False)+"\n")
                count+=1
        return {"exported":count,"partition":a.partition,"source":getattr(a,"source",None)}


def main(argv=None):
    a=parser().parse_args(argv)
    a.db=a.db.resolve()
    a.db.parent.mkdir(parents=True,exist_ok=True)
    try:
        with store.exclusive_lock(str(a.db)+".lock"),store.connect(a.db) as db:
            store.initialize(db)
            result=execute(db,a)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except KeyboardInterrupt:
        print("Interrupted; committed chunks are preserved.",file=sys.stderr)
        return 130
    except Exception as exc:
        # Do not log secrets or response bodies from third-party libraries.
        print(f"Corpus error: {exc if isinstance(exc,(ValueError,RuntimeError)) else type(exc).__name__}",file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
