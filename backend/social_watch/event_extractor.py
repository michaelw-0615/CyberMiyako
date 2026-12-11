"""Extract candidate public announcements, without external API calls."""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from .config import PROJECT_ROOT
from .database import database_connection, utc_now

RULES_PATH = PROJECT_ROOT / "data/social/event_rules.json"
DATE = re.compile(r"(?<![\d/])(?:(?P<year>\d{4})[年/-])?(?P<month>\d{1,2})[月/-](?P<day>\d{1,2})日?(?![\d/])")
TIME = re.compile(r"(?<!\d)(?P<hour>\d{1,2})(?::(?P<minute>\d{2})|時(?P<jpminute>\d{1,2})?分?)(?!\d)")

def load_rules():
    return json.loads(RULES_PATH.read_text(encoding="utf-8-sig"))

def extract_schedule(text, published_at, timezone_name):
    text = unicodedata.normalize("NFKC", text)
    dates, times = list(DATE.finditer(text)), list(TIME.finditer(text))
    if len(dates) != 1 or len(times) != 1:
        return None
    d, t = dates[0], times[0]
    if not 0 <= t.start() - d.end() <= 32:
        return None
    try:
        tz = ZoneInfo(timezone_name)
        published = datetime.fromisoformat(published_at.replace("Z", "+00:00")).astimezone(tz) if published_at else None
        if not d["year"] and not published:
            return None
        year = int(d["year"]) if d["year"] else published.year
        month, day, hour = int(d["month"]), int(d["day"]), int(t["hour"])
        minute = int(t["minute"] or t["jpminute"] or 0)
        if hour > 29 or minute > 59:
            return None
        if not d["year"] and published.month == 12 and month == 1:
            year += 1
        date = datetime(year, month, day, hour % 24, minute, tzinfo=tz) + timedelta(days=hour // 24)
        if published and date < published - timedelta(days=1):
            return None
        return date.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError):
        return None

def extract_event(item, rules):
    text = unicodedata.normalize("NFKC", (item.get("title") or "") + "\n" + (item.get("content") or ""))
    # Remove URLs before date matching (keep original evidence).
    clean = re.sub(r"https?://\S+", "", text).lower()
    if any(k in clean for k in ("中止", "延期", "変更", "cancel", "postpone", "reschedul")):
        return None
    if not any(k.lower() in clean for k in rules["announcement_keywords"]):
        return None
    types = [kind for kind, keys in rules["event_types"].items() if any(k.lower() in clean for k in keys)]
    if len(types) != 1:
        return None
    scheduled = extract_schedule(clean, item.get("published_at"), rules["timezone"])
    if not scheduled:
        return None
    kind = types[0]
    return {"event_key": f"item:{item['id']}:event", "event_type": kind,
            "title": item.get("title") or f"{item['author']} - {kind.title()}",
            "scheduled_at": scheduled, "timezone": rules["timezone"], "status": "extracted",
            "extraction_method": "rule", "confidence": .75, "evidence_text": text}

def process_pending_events(limit=100):
    rules = load_rules()
    version = f"1:{rules['version']}"
    count = 0
    with database_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute("""SELECT s.* FROM social_items s LEFT JOIN event_processing_state p ON p.item_id=s.id
            WHERE s.platform='x' AND (p.item_id IS NULL OR p.processed_revision!=s.revision OR p.extractor_version!=?)
            ORDER BY s.id LIMIT ?""", (version, limit)).fetchall()
        for row in rows:
            item = dict(row)
            event = extract_event(item, rules)
            if event:
                conn.execute("""INSERT INTO social_events(event_key,event_type,title,scheduled_at,timezone,status,extraction_method,confidence,evidence_text,created_at,updated_at)
                    VALUES (:event_key,:event_type,:title,:scheduled_at,:timezone,:status,:extraction_method,:confidence,:evidence_text,:now,:now)
                    ON CONFLICT(event_key) DO UPDATE SET event_type=excluded.event_type,title=excluded.title,scheduled_at=excluded.scheduled_at,timezone=excluded.timezone,status=excluded.status,confidence=excluded.confidence,evidence_text=excluded.evidence_text,updated_at=excluded.updated_at""", {**event,"now":utc_now()})
                conn.execute("INSERT OR IGNORE INTO social_event_sources SELECT id, ? FROM social_events WHERE event_key=?", (item["id"],event["event_key"]))
                count += 1
            else:
                conn.execute("UPDATE social_events SET status='needs_review',updated_at=? WHERE event_key=?", (utc_now(), f"item:{item['id']}:event"))
            conn.execute("""INSERT INTO event_processing_state VALUES (?,?,?) ON CONFLICT(item_id) DO UPDATE SET processed_revision=excluded.processed_revision,extractor_version=excluded.extractor_version""", (item["id"],item["revision"],version))
    return {"processed":len(rows),"extracted":count}

if __name__ == "__main__":
    from .database import initialize_database
    initialize_database()
    print(json.dumps(process_pending_events()))
