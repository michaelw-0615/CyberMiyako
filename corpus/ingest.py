"""Read-only Social Watch import and official API catalog/backfill."""
import json
import os
import re
import sqlite3
from pathlib import Path
from contextlib import closing
from .store import ROOT, source, document, add_segments, now, iso, digest, usage, checkpoint

def _request(service, endpoint, params):
    from urllib import request, parse, error
    from dotenv import load_dotenv
    from contextlib import closing

    load_dotenv(ROOT / "backend" / ".env")
    load_dotenv(ROOT / "corpus" / ".env")

    headers = {}

    if service == "x":
        token = os.getenv("X_BEARER_TOKEN", "")

        if not token:
            raise ValueError("X_BEARER_TOKEN not configured")

        headers["Authorization"] = "Bearer " + token
        base = "https://api.x.com/2/"

    else:
        key = os.getenv("YOUTUBE_API_KEY", "")

        if not key:
            raise ValueError("YOUTUBE_API_KEY not configured")

        params = {**params, "key": key}
        base = "https://www.googleapis.com/youtube/v3/"

    class NoRedirect(request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    try:
        req = request.Request(
            base + endpoint + "?" + parse.urlencode(params),
            headers=headers
        )

        with closing(
            request.build_opener(NoRedirect).open(req, timeout=30)
        ) as response:
            result = json.load(response)

    except error.HTTPError as exc:
        with closing(exc):
            raise RuntimeError(
                f"{service} {endpoint} HTTP {exc.code}; "
                "check service status, credentials, quota or permissions"
            ) from None

    except (error.URLError, TimeoutError, OSError):
        raise RuntimeError(
            f"{service} {endpoint}: network error; retry later"
        ) from None

    except ValueError:
        raise RuntimeError(
            f"{service} {endpoint}: returned invalid JSON"
        ) from None

    # Validate response structure.
    if not isinstance(result, dict):
        raise RuntimeError(
            f"{service} {endpoint}: unexpected response format"
        )

    # Diagnose incomplete or partially successful responses.
    if result.get("errors") or result.get("error"):
        errors = result.get("errors") or result.get("error")

        if not isinstance(errors, list):
            errors = [errors]

        diagnostics = [
            {
                "type": str(e.get("type", "")).rsplit("/", 1)[-1],
                "title": str(e.get("title", ""))[:120],
                "status": e.get("status"),
                "resource_type": e.get("resource_type"),
            }
            for e in errors
            if isinstance(e, dict)
        ]

        raise RuntimeError(
            f"{service} {endpoint}: API response contains errors; "
            f"has_data={bool(result.get('data'))}; "
            f"has_meta={isinstance(result.get('meta'), dict)}; "
            f"errors={json.dumps(diagnostics, ensure_ascii=False)}"
        )

    return result


def _post(db,s,p):
    refs = p.get("referenced_tweets", p.get("_references", []))
    if any(r.get("type") == "retweeted" for r in refs):
        return False
    eid = str(p["id"])
    if not eid.isdigit():
        raise ValueError("Invalid post ID")
    text = (p.get("note_tweet") or {}).get("text") or p.get("text","")
    if not text.strip():
        return False
    published = iso(p.get("created_at"))
    if not published or (s["start"] and published<s["start"]):
        return False
    doc = document(db,s,eid,f"https://x.com/{s['handle'].lstrip('@')}/status/{eid}",published,"","post",s["subject"],
                   {"lang":p.get("lang"),"references":refs})
    if doc is None:
        return False
    add_segments(db,doc,[(0,None,None,s["subject"],text,"source_text",None)],replace=True)
    db.execute("UPDATE documents SET status='READY' WHERE id=?",(doc,))
    return True


def social_import(db,path,sid):
    s = source(db,sid,require_rights=True)
    if s["platform"] not in {"x","youtube"}:
        raise ValueError("Social Watch import supports X and YouTube")
    path = Path(path).resolve(strict=True)
    count = 0
    # SQLite URI read-only; no schema migrations or writes in Social Watch.
    with closing(
        sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    ) as sw:
        sw.row_factory = sqlite3.Row
        rows = sw.execute("""SELECT i.* FROM social_items i JOIN sources s ON i.source_id=s.id
          WHERE i.platform=? AND s.platform=? AND lower(ltrim(s.handle,'@'))=lower(ltrim(?,'@'))""",
          (s["platform"],s["platform"],s["handle"]))
        for r in rows:
            published=iso(r["published_at"])
            if not published or (s["start"] and published<s["start"]):
                continue
            if s["platform"]=="x":
                if db.execute("SELECT 1 FROM documents WHERE source_id=? AND external_id=? AND kind='post'", (sid,r["external_id"])).fetchone():
                    continue
                raw=json.loads(r["raw_json"] or "{}")
                # Require original API text; never treat expanded quoted content as author text.
                if raw.get("id")==r["external_id"] and ("text" in raw or "note_tweet" in raw):
                    count+=_post(db,s,raw)
            else:
                count+=document(db,s,r["external_id"],r["url"],published,r["title"],"video",s["subject"]) is not None
    return count


def x_backfill(db,sid,start,end,pages,request=_request):
    s=source(db,sid,"x",True)
    start,end=iso(start),iso(end)
    if start>=end or (s["start"] and start<s["start"]):
        raise ValueError("Invalid historical window")
    handle=s["handle"].lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,15}",handle):
        raise ValueError("Invalid X handle")
    key="x:"+sid+":"+digest(start+end+handle)[:20]
    state=db.execute("SELECT * FROM checkpoints WHERE key=?",(key,)).fetchone()
    if state and state["complete"]:
        return 0
    profile=request("x","users/by/username/"+handle,{})
    usage(db,"x","user_lookup",1)
    uid=profile["data"]["id"]
    db.commit()
    cursor=state["cursor"] if state else None
    count=0
    for _ in range(pages):
        params={"query":"from:"+handle+" -is:retweet","start_time":start.replace("+00:00","Z"),
                "end_time":end.replace("+00:00","Z"),"max_results":100,
                "tweet.fields":"author_id,created_at,lang,referenced_tweets,note_tweet"}
        if cursor:
            params["next_token"]=cursor
        data=request("x","tweets/search/all",params)
        if not isinstance(data.get("meta"),dict):
            raise RuntimeError("X response has no pagination metadata")
        rows=data.get("data",[])
        next_cursor=data["meta"].get("next_token")
        usage(db,"x","full_archive",len(rows))
        db.commit() # record paid responses even if validation later fails
        if next_cursor and next_cursor==cursor:
            raise RuntimeError("X pagination did not advance")
        for p in rows:
            if p.get("author_id")!=uid:
                raise RuntimeError("X author mismatch")
            count+=_post(db,s,p)
        checkpoint(db,key,next_cursor,not next_cursor,len(rows))
        db.commit()
        cursor=next_cursor
        if not cursor:
            break
    return count


def youtube_catalog(db,sid,pages,request=_request,refresh=False):
    s=source(db,sid,"youtube")
    key="youtube:"+sid
    state=db.execute("SELECT * FROM checkpoints WHERE key=?",(key,)).fetchone()
    if state and state["complete"] and not refresh:
        return 0
    data=request("youtube","channels",{"part":"contentDetails","forHandle":s["handle"]})
    usage(db,"youtube","channels",len(data.get("items",[])))
    channel=data["items"][0]
    playlist=channel["contentDetails"]["relatedPlaylists"]["uploads"]
    db.commit()
    cursor=None if refresh else state["cursor"] if state else None
    count=0
    for _ in range(pages):
        params={"part":"snippet,contentDetails","playlistId":playlist,"maxResults":50}
        if cursor:
            params["pageToken"]=cursor
        data=request("youtube","playlistItems",params)
        if not isinstance(data.get("items"),list):
            raise RuntimeError("YouTube response has no playlist items")
        rows=data["items"]
        token=data.get("nextPageToken")
        usage(db,"youtube","playlistItems",len(rows))
        db.commit()
        if token and token==cursor:
            raise RuntimeError("YouTube pagination did not advance")
        for row in rows:
            detail=row["contentDetails"]
            sn=row["snippet"]
            if sn.get("videoOwnerChannelId")!=channel["id"]:
                continue
            published=iso(detail.get("videoPublishedAt"))
            if not published or (s["start"] and published<s["start"]):
                continue
            eid=detail["videoId"]
            count+=document(db,s,eid,"https://www.youtube.com/watch?v="+eid,published,sn["title"],"video",s["subject"]) is not None
        checkpoint(db,key,token,not token,len(rows))
        db.commit()
        cursor=token
        if not cursor:
            break
    return count
