"""Local import and resumable audio transcription. No media downloader."""
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from .store import source, document, add_segments, file_hash, now, iso


def timestamp(value):
    parts=value.replace(",",".").split(":")
    if len(parts) not in (2,3):
        raise ValueError("Invalid subtitle timestamp")
    sec=float(parts[-1])+int(parts[-2])*60+(int(parts[0])*3600 if len(parts)==3 else 0)
    if sec<0:
        raise ValueError("Negative subtitle timestamp")
    return round(sec*1000)


def parse_subtitles(text):
    out=[]
    for block in re.split(r"\n\s*\n",text.replace("\r\n","\n").strip()):
        lines=block.splitlines()
        if not lines or lines[0].startswith(("NOTE","STYLE","REGION")):
            continue
        indices=[i for i,l in enumerate(lines) if " --> " in l]
        if not indices:
            continue
        i=indices[0]
        a,b=lines[i].split(" --> ",1)
        start,end=timestamp(a.strip()),timestamp(b.split()[0])
        if end<=start:
            raise ValueError("Invalid subtitle interval")
        body="\n".join(lines[i+1:]).strip()
        if body:
            out.append((start,end,body))
    if not out:
        raise ValueError("No subtitle cues found")
    return out


def _speaker(s, speaker):
    # Explicit attribution only; unknown defaults to excluded from alignment export.
    if speaker=="subject":
        if s["subject"]=="unverified":
            raise ValueError("Unverified source cannot be attributed to Miyako")
        return s["subject"]
    if speaker=="unknown":
        return "unknown"
    raise ValueError("speaker must be subject or unknown")


def import_file(db,sid,eid,path,url,published,title,speaker):
    s=source(db,sid,require_rights=True)
    path=Path(path)
    if path.stat().st_size>32*1024*1024:
        raise ValueError("Text import exceeds 32 MiB")
    raw=path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in {".srt",".vtt"}:
        cues=parse_subtitles(raw)
        quality="caption_unreviewed"
    elif path.suffix.lower() in {".txt",".md"}:
        cues=[(None,None,part) for part in re.split(r"\n\s*\n",raw) if part.strip()]
        quality="text_unreviewed"
    else:
        raise ValueError("Use UTF-8 SRT/VTT/TXT/MD")
    if not cues:
        raise ValueError("Empty transcript")
    who=_speaker(s,speaker)
    kind="video" if s["platform"]=="youtube" else "article"
    published=iso(published)
    if published and s["start"] and published<s["start"]:
        raise ValueError("Outside source scope")
    doc=document(db,s,eid,url,published,title,kind,s["subject"])
    if doc is None:
        raise ValueError("Document suppressed; restore explicitly before importing")
    if db.execute("SELECT 1 FROM jobs WHERE document_id=?",(doc,)).fetchone():
        raise ValueError("Audio job exists; remove document before replacing")
    add_segments(db,doc,[(i,a,b,who,text,quality,None) for i,(a,b,text) in enumerate(cues)],replace=True)
    db.execute("UPDATE documents SET status='TRANSCRIBED' WHERE id=?",(doc,))
    return doc


def probe_duration(path):
    try:
        output=subprocess.run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-show_entries","format=duration","-of","json",str(path)],
                              capture_output=True,check=True,timeout=60).stdout
        duration=round(float(json.loads(output)["format"]["duration"])*1000)
    except (OSError,subprocess.SubprocessError,ValueError,KeyError):
        raise RuntimeError("ffprobe failed; install FFmpeg and verify local media") from None
    if duration<=0:
        raise ValueError("No media duration")
    return duration


def enqueue(db,sid,eid,path,url,published,title,speaker,model,device,compute,chunk_seconds,probe=probe_duration):
    s=source(db,sid,"youtube",True)
    path=Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Media must be a local file")
    who=_speaker(s,speaker)
    published=iso(published)
    if published and s["start"] and published<s["start"]:
        raise ValueError("Outside source scope")
    doc=document(db,s,eid,url,published,title,"video",s["subject"])
    if doc is None:
        raise ValueError("Document suppressed; restore explicitly before importing")
    sha=file_hash(path)
    existing=db.execute("SELECT * FROM jobs WHERE document_id=?",(doc,)).fetchone()
    if existing:
        if (existing["file_hash"],existing["model"],existing["device"],existing["compute_type"],existing["speaker"],existing["chunk_ms"]) != (sha,model,device,compute,who,chunk_seconds*1000):
            raise ValueError("Existing job differs; remove document before replacing")
        return existing["id"]
    if db.execute("SELECT 1 FROM segments WHERE document_id=?",(doc,)).fetchone():
        raise ValueError("Transcript already exists; remove document before replacing")
    duration=probe(path)
    job=db.execute("""INSERT INTO jobs(document_id,path,file_hash,model,device,compute_type,speaker,duration_ms,chunk_ms,updated_at)
       VALUES(?,?,?,?,?,?,?,?,?,?)""",(doc,str(path),sha,model,device,compute,who,duration,chunk_seconds*1000,now())).lastrowid
    db.execute("UPDATE documents SET status='PENDING' WHERE id=?",(doc,))
    return job


def gpu_info():
    import ctranslate2
    count=ctranslate2.get_cuda_device_count()
    return {"cuda_devices":count,"compute_types":sorted(ctranslate2.get_supported_compute_types("cuda")) if count else []}


def model_loader(model,device,compute):
    from faster_whisper import WhisperModel
    return WhisperModel(model,device=device,compute_type=compute)


def recognize(model,path,start,end):
    with tempfile.TemporaryDirectory(prefix="cyber-corpus-") as temp:
        audio=Path(temp)/"chunk.wav"
        try:
            subprocess.run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe","-ss",f"{start/1000:.3f}","-i",str(path),
                            "-t",f"{(end-start)/1000:.3f}","-vn","-ac","1","-ar","16000","-y",str(audio)],
                           capture_output=True,check=True,timeout=180)
        except (OSError,subprocess.SubprocessError):
            raise RuntimeError("FFmpeg could not extract local audio chunk") from None
        segments,_=model.transcribe(str(audio),language="ja",beam_size=5,vad_filter=True,
                                    condition_on_previous_text=False)
        return [(max(start,start+round(s.start*1000)),min(end,start+round(s.end*1000)),s.text,
                 getattr(s,"avg_logprob",None)) for s in segments]


def run(db,job_id,max_chunks,loader=model_loader,recognizer=recognize):
    job=db.execute("SELECT j.*,d.source_id FROM jobs j JOIN documents d ON j.document_id=d.id WHERE j.id=?",(job_id,)).fetchone()
    if not job:
        raise ValueError("Job not found")
    source(db,job["source_id"],require_rights=True)
    if job["status"]=="TRANSCRIBED":
        return {"job":job_id,"chunks":0,"status":"TRANSCRIBED"}
    if file_hash(job["path"])!=job["file_hash"]:
        raise ValueError("Media changed; original file required")
    start=job["next_ms"]
    chunks=0
    began=time.monotonic()
    try:
        db.execute("UPDATE jobs SET status='PROCESSING',error='',updated_at=? WHERE id=?",(now(),job_id))
        db.execute("UPDATE documents SET status='PROCESSING' WHERE id=?",(job["document_id"],))
        db.commit()
        model=loader(job["model"],job["device"],job["compute_type"])
        while start<job["duration_ms"] and chunks<max_chunks:
            end=min(start+job["chunk_ms"],job["duration_ms"])
            results=recognizer(model,job["path"],start,end)
            base=(start//job["chunk_ms"])*1000000
            # Confidence is ASR average log probability (not a probability).
            add_segments(db,job["document_id"],[(base+i,a,b,job["speaker"],t,"asr_unreviewed",c)
                  for i,(a,b,t,c) in enumerate(results) if b>a])
            start=end
            chunks+=1
            db.execute("UPDATE jobs SET next_ms=?,updated_at=? WHERE id=?",(start,now(),job_id))
            db.commit()
        status="TRANSCRIBED" if start==job["duration_ms"] else "PENDING"
        db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=?",(status,now(),job_id))
        db.execute("UPDATE documents SET status=? WHERE id=?",(status,job["document_id"]))
        db.commit()
    except (Exception,KeyboardInterrupt) as exc:
        db.rollback()
        status="PENDING" if isinstance(exc,KeyboardInterrupt) else "FAILED"
        db.execute("UPDATE jobs SET status=?,error=?,updated_at=? WHERE id=?",(status,type(exc).__name__,now(),job_id))
        db.execute("UPDATE documents SET status=? WHERE id=?",(status,job["document_id"]))
        db.commit()
        raise
    seconds=round(time.monotonic()-began,2)
    return {"job":job_id,"chunks":chunks,"status":status,"elapsed_seconds":seconds,"next_ms":start,
            "media_seconds_processed":(start-job["next_ms"])/1000}
