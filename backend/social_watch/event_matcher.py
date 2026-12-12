"""Read-time grouping of public event evidence; never mutate original posts."""
import json
import re
from datetime import datetime
from urllib.parse import urlparse, parse_qs
from .database import database_connection, utc_now

URL = re.compile(r'https?://[^\s<>"「」]+')
VIDEO_ID = re.compile(r'^[A-Za-z0-9_-]{11}$')

def youtube_id(url):
    try:
        parsed = urlparse(url.rstrip(".,!?)]。、"))
        host = parsed.hostname
        parts = parsed.path.strip("/").split("/")
        if host == "youtu.be":
            value = parts[0]
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            value = parse_qs(parsed.query).get("v", [""])[0] if parts[0] == "watch" else parts[1] if len(parts) > 1 and parts[0] in {"live", "shorts", "embed"} else ""
        else:
            return None
        return value if VIDEO_ID.fullmatch(value) else None
    except (ValueError, IndexError):
        return None

def event_video_id(item):
    links = URL.findall(item["evidence_text"])
    metadata = json.loads(item.get("metadata_json") or "{}")
    links += [u.get("expanded_url", "") for u in metadata.get("entities", {}).get("urls", [])]
    ids = {v for link in links if (v := youtube_id(link))}
    return next(iter(ids)) if len(ids) == 1 else None

def grouped_events(limit=50):
    with database_connection() as conn:
        rows = conn.execute("""SELECT e.*, s.url AS source_url, s.author, s.metadata_json
            FROM social_events e JOIN social_event_sources es ON es.event_id=e.id
            JOIN social_items s ON s.id=es.item_id
            WHERE e.status='extracted' AND julianday(e.scheduled_at)>=julianday(?)
            ORDER BY e.scheduled_at,e.id""", (utc_now(),)).fetchall()
        videos = {r["external_id"]:dict(r) for r in conn.execute(
            "SELECT * FROM social_items WHERE platform='youtube' AND live_status IN ('upcoming','live','ended')")}
    groups = {}
    for row in rows:
        item = dict(row)
        vid = event_video_id(item) if item["event_type"] == "livestream" else None
        key = f"youtube:{vid}" if vid else item["event_key"]
        video = videos.get(vid)
        if video and video["live_status"] == "ended":
            continue
        group = groups.setdefault(key, {k:v for k,v in item.items() if k != "metadata_json"})
        group["event_key"] = key
        group.setdefault("sources", [])
        if item["source_url"] not in {s["url"] for s in group["sources"]}:
            group["sources"].append({"url":item["source_url"],"author":item["author"]})
        group["youtube_item_id"] = video["id"] if video else None
        group["schedule_conflict"] = group.get("schedule_conflict", False) or item["scheduled_at"] != group["scheduled_at"]
        if video and video["scheduled_at"]:
            group["schedule_conflict"] |= abs((datetime.fromisoformat(video["scheduled_at"].replace("Z","+00:00"))-datetime.fromisoformat(item["scheduled_at"])).total_seconds()) > 60
    return list(groups.values())[:limit]
