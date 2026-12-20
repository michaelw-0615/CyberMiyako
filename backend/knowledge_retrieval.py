"""Phase 3c.A: bounded local evidence retrieval, without live web access."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3

from persona_engine import PROJECT_ROOT, KNOWLEDGE_FILES
from entity_resolution import load_registry, resolve, norm, has
from temporal_resolution import temporal_context

LOG = logging.getLogger(__name__)
JST = timezone(timedelta(hours=9))
MAX_STATIC = 32000
MAX_SOCIAL = 18000

# Search aliases, NOT evidence of actual usage or relationships.
ENTITY_REGISTRY, ALIAS_DIAGNOSTICS = load_registry(PROJECT_ROOT)
ENTITIES = {key: tuple(dict.fromkeys([item["canonical"], *item["aliases"]]))
            for key, item in ENTITY_REGISTRY.items()}
PUBLIC_ENTITIES = {key for key, item in ENTITY_REGISTRY.items() if item["kind"] == "public_entity"}

CONCEPTS = [
    ("concert", "concerts", "live tour", "tour", "tours", "performance", "performances", "演出", "音乐会", "演唱会", "巡演", "ライブ", "公演", "ツアー"),
    ("livestream", "livestreams", "live stream", "live streaming", "stream", "streams", "streaming", "配信", "直播", "生放送"),
    ("manga", "comic", "illustration", "drawing", "漫画", "まんが", "插画", "绘画", "イラスト", "絵"),
    ("keyboard", "piano", "键盘", "钢琴", "キーボード", "ピアノ"),
    ("anniversary", "周年", "anniversary essay", "記念"),
    ("relationship", "bandmate", "nickname", "称呼", "外号", "队友", "呼び方", "メンバー", "あだ名"),
    ("anime", "episode", "fictional canon", "动画", "剧情", "アニメ", "第12話", "第１２話", "第12话"),
    ("career", "professional", "debut", "职业", "经历", "出道", "活動", "デビュー"),
    ("schedule", "schedules", "announcement", "announcements", "plan", "plans", "安排", "计划", "日程", "告知", "予定", "スケジュール"),
]
RECENCY = ("recent", "latest", "today", "tomorrow", "this week", "next week", "next year",
           "upcoming", "recently", "最近", "近期", "今天", "明天", "本周", "下周", "下週", "下星期", "明年",
           "今週", "来週", "来年", "今日", "明日", "今後", "直近", "近況")
SCHEDULE = CONCEPTS[0] + CONCEPTS[1] + CONCEPTS[-1]
STOP = set("a an the is are of to in and for i you your me my do does did what how why any about can it that this with have has was were on from next really".split())
EID = re.compile(r"\bE\d{3}\b")


def tokens(text):
    text = norm(text)
    out = set(re.findall(r"[a-z0-9]+", text)) - STOP
    for run in re.findall(r"[\u3400-\u9fff\u3040-\u30ff]+", text):
        out.update(run[i:i+2] for i in range(len(run)-1))
    return out


def expanded(query):
    q = norm(query)
    terms = tokens(q)
    for group in [ENTITIES[e["entity_id"]] for e in resolve(query, ENTITY_REGISTRY)[0]] + CONCEPTS:
        if any(has(q, alias) for alias in group):
            for alias in group:
                terms.update(tokens(alias))
    return terms


def chunks(root=PROJECT_ROOT):
    rows = []
    for source in KNOWLEDGE_FILES:
        raw = (root / source).read_text(encoding="utf-8-sig")
        if source.endswith("evidence_log.md"):
            # Preserve evidence records (including all subheadings and provenance).
            sections = re.split(r"(?m)(?=^## E\d{3}\s*$|^# Confidence Definitions\s*$)", raw)
        else:
            sections = re.split(r"(?m)(?=^#{1,2} )", raw)
        for chunk in sections:
            chunk = chunk.strip()
            if not chunk or chunk.startswith("---\n") and not re.search(r"(?m)^#", chunk):
                continue
            first = chunk.splitlines()[0]
            rows.append({"source": source, "heading": first.lstrip("# ").strip(),
                         "content": chunk})
    return rows


def lexical_rank(rows, terms):
    if not terms:
        return []
    # Pre-tokenize CJK into bigrams before FTS5's unicode61 tokenizer.
    docs = [" ".join(sorted(tokens(r["heading"] + " " + r["content"]))) for r in rows]
    query = " OR ".join('"' + t + '"' for t in sorted(terms)[:240])
    try:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.execute("CREATE VIRTUAL TABLE idx USING fts5(terms)")
            conn.executemany("INSERT INTO idx(rowid,terms) VALUES (?,?)", enumerate(docs, 1))
            return [(i-1, -score) for i, score in conn.execute(
                "SELECT rowid,bm25(idx) FROM idx WHERE idx MATCH ? ORDER BY bm25(idx),rowid", (query,))]
    except sqlite3.OperationalError:
        # Python distributions without FTS5 still support offline retrieval.
        scores = [(i, len(terms & set(doc.split()))) for i, doc in enumerate(docs)]
        return sorted((pair for pair in scores if pair[1]), key=lambda p: (-p[1], p[0]))


# Optional process-local embedding cache, keyed by model and source content.
_VECTOR_CACHE = {}


def semantic_rank(rows, query, model):
    from openai import OpenAI
    texts = [r["content"] for r in rows]
    key = (model, hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).hexdigest())
    with OpenAI(timeout=12, max_retries=0) as client:
        vectors = _VECTOR_CACHE.get(key)
        if vectors is None:
            vectors = [x.embedding for x in sorted(
                client.embeddings.create(model=model, input=texts).data, key=lambda x: x.index)]
            _VECTOR_CACHE.clear()
            _VECTOR_CACHE[key] = vectors
        q = client.embeddings.create(model=model, input=query[:1500]).data[0].embedding
    def cosine(v):
        return sum(a*b for a, b in zip(q, v)) / (math.sqrt(sum(x*x for x in q)*sum(x*x for x in v)) or 1)
    return sorted(((i, cosine(v)) for i, v in enumerate(vectors)), key=lambda p: -p[1])


def static_search(query, root=PROJECT_ROOT, embedding_model="", focus=None):
    rows = chunks(root)
    terms = expanded(query)
    lexical = lexical_rank(rows, terms)
    scores = {i: 1/(60+rank) for rank, (i, _) in enumerate(lexical, 1)}
    semantic_status = "disabled"
    if embedding_model and terms:
        try:
            for rank, (i, similarity) in enumerate(semantic_rank(rows, query, embedding_model), 1):
                if similarity > 0:
                    scores[i] = scores.get(i, 0) + 1/(60+rank)
            semantic_status = "used"
        except Exception:
            LOG.warning("Retrieval embeddings unavailable; falling back to local lexical search")
            semantic_status = "fallback"
    if focus:
        # Exact entity/domain hits receive a modest ranking boost; do not treat
        # an alias or a heading match as proof of a requested detail.
        entities = [e["entity_id"] for e in resolve(query, ENTITY_REGISTRY)[0]]
        for i, row in enumerate(rows):
            body = norm(row["content"])
            matched = sum(any(has(body, a) for a in ENTITIES[key]
                              if len(a) > 1) for key in entities)
            if matched:
                scores[i] = scores.get(i, 0) + min(matched, 2) * .012
            if focus == "fictional" and ("fictional canon" in body or "fictional/game canon" in body):
                scores[i] = scores.get(i, 0) + .025
    ranked = sorted(scores, key=lambda i: -scores[i])
    # Always preserve identity, education limitations, and source/domain rules.
    mandatory = [i for i, r in enumerate(rows) if any(
        key in r["heading"].lower() for key in
        ("public identity", "education", "privacy and uncertainty", "temporal consistency", "confidence definitions", "1. scope"))]
    selected = list(dict.fromkeys(mandatory + ranked[:8]))
    # Follow linked evidence IDs; include ranges E015–E018 as separate records.
    evidence = {r["heading"]: i for i, r in enumerate(rows) if EID.fullmatch(r["heading"])}
    refs = []
    for i in selected:
        text = rows[i]["content"]
        refs.extend(EID.findall(text))
        for a, b in re.findall(r"E(\d{3})\s*[–—-]\s*E(\d{3})", text):
            if 0 <= int(b)-int(a) <= 30:
                refs.extend(f"E{n:03d}" for n in range(int(a), int(b)+1))
    selected += [evidence[e] for e in dict.fromkeys(refs) if e in evidence and evidence[e] not in selected]
    result, size = [], 0
    for i in selected:
        cost = len(json.dumps(rows[i], ensure_ascii=False))
        if size + cost <= MAX_STATIC:
            result.append(rows[i])
            size += cost
    return result, semantic_status


def window(query, now, zone=JST):
    """Calendar windows in the resolved timezone."""
    q = norm(query)
    local = now.astimezone(zone)
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    def any_of(*terms):
        return any(has(q, t) for t in terms)
    iso = re.search(r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)", q)
    if iso:
        try:
            start = datetime(*(int(v) for v in iso.groups()), tzinfo=zone)
            return start, start + timedelta(days=1)
        except ValueError:
            pass
    # Month/day references without a year are interpreted in the current JST year.
    md = re.search(r"(?<!\d)(\d{1,2})月\s*(\d{1,2})[日号]", q)
    if md is None:
        month_names = "jan feb mar apr may jun jul aug sep oct nov dec".split()
        en = re.search(r"\b(" + "|".join(month_names) + r")[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b", q)
        if en:
            md_values = (month_names.index(en.group(1))+1, int(en.group(2)))
        else:
            md_values = None
    else:
        md_values = tuple(int(v) for v in md.groups())
    if md_values:
        try:
            start = datetime(day.year, *md_values, tzinfo=zone)
            return start, start + timedelta(days=1)
        except ValueError:
            pass
    if any_of("next month", "下个月", "下月", "来月"):
        start = datetime(day.year + (day.month == 12), day.month % 12 + 1, 1, tzinfo=zone)
        return start, datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=zone)
    if any_of("this month", "本月", "今月"):
        start = day.replace(day=1)
        return start, datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=zone)
    if any_of("next year", "明年", "来年"):
        return datetime(day.year+1, 1, 1, tzinfo=zone), datetime(day.year+2, 1, 1, tzinfo=zone)
    if any_of("next week", "下周", "下週", "下星期", "来週"):
        start = day + timedelta(days=7-day.weekday())
        return start, start+timedelta(days=7)
    if any_of("this week", "本周", "这周", "今週"):
        start = day-timedelta(days=day.weekday())
        return start, start+timedelta(days=7)
    if any_of("yesterday", "昨天", "昨日"):
        return day-timedelta(days=1), day
    if any_of("last week", "上周", "上週", "先週"):
        start = day-timedelta(days=day.weekday()+7)
        return start, start+timedelta(days=7)
    if any_of("tomorrow", "明天", "明日"):
        return day+timedelta(days=1), day+timedelta(days=2)
    if any_of("today", "今天", "今日"):
        return day, day+timedelta(days=1)
    return now, now+timedelta(days=366)


def social_search(query, db_path, now=None, *, event_kind=None, target_override=None, limits=None, cross_member=False, all_members=False, temporal=None):
    now = now or datetime.now(timezone.utc)
    q = norm(query)
    schedule = any(has(q, t) for t in SCHEDULE) and not any(
        has(q, t) for t in ("last year", "years ago", "去年", "前年", "三年前", "昨年"))
    recent = any(has(q, t) for t in RECENCY)
    if event_kind in {"concert", "livestream"}:
        schedule = True
    if not (schedule or recent or event_kind == "posts"):
        return {"status": "not_requested", "items": [], "events": []}
    if not Path(db_path).is_file():
        return {"status": "database_missing", "items": [], "events": []}
    entities = {key for key, aliases in ENTITIES.items() if key in PUBLIC_ENTITIES and any(has(q, a) for a in aliases)}
    # Source IDs follow the checked-in sources.json convention. Unknown entities
    # do not become a claim that a primary account is the requested person.
    target = set(target_override) if target_override is not None else (entities or {"miyako", "yumemita"})
    temporal = temporal or temporal_context(query, now, window)
    start, end = (datetime.fromisoformat(temporal[k]) for k in ("window_start", "window_end"))
    search_scope = (PUBLIC_ENTITIES | target) if cross_member else target
    # Match participants, not just the announcing account. A group scope may
    # include all members only for an explicitly team-wide question.
    def participant_match(source_id, body):
        source_entity = source_id.split("_")[0]
        if source_entity in target and not (
                cross_member and event_kind == "livestream" and source_entity == "yumemita"
                and not all_members and target - {"yumemita"}):
            return True
        if all_members:
            return True
        return any(has(norm(body), a) for k in target - {"yumemita"} for a in ENTITIES.get(k, ())
                   if len(a) > 1)
    item_limit, event_limit = limits or (12, 16)
    result = {"status": "ok", "checked_at": now.isoformat(), "calendar_timezone": temporal["calendar_timezone"],
              "window_start": start.isoformat(), "window_end": end.isoformat(),
              "source_scope": sorted(search_scope), "requested_targets": sorted(target), "items": [], "events": [], "source_health": []}
    try:
        with closing(sqlite3.connect(Path(db_path).resolve().as_uri()+"?mode=ro", uri=True, timeout=2)) as conn:
            conn.row_factory = sqlite3.Row
            sources = [dict(r) for r in conn.execute("""
                SELECT s.id,s.name,s.platform,s.enabled,s.poll_interval_minutes,m.last_success_at,m.consecutive_failures
                FROM sources s LEFT JOIN monitor_state m ON m.source_id=s.id
            """) if r["id"].split("_")[0] in search_scope]
            for source in sources:
                try:
                    last = datetime.fromisoformat(source["last_success_at"].replace("Z", "+00:00"))
                    source["stale"] = (now - last).total_seconds() > 2 * source["poll_interval_minutes"] * 60
                except (AttributeError, TypeError, ValueError):
                    source["stale"] = True
                if not source["enabled"] or source["consecutive_failures"]:
                    source["stale"] = True
            result["source_health"] = sources
            if not sources:
                result["status"] = "no_matching_sources"
                return result
            ids = [s["id"] for s in sources]
            placeholders = ",".join("?" for _ in ids)
            # Upcoming native schedules and recent posts (including corrections);
            # do not use an old published_at as a scheduled event time.
            rows = conn.execute(f"""
                WITH candidates AS (
                    SELECT id,source_id,platform,author,title,content,url,published_at,last_seen_at,
                           updated_at,live_status,scheduled_at,revision,
                           ROW_NUMBER() OVER (PARTITION BY source_id ORDER BY
                              CASE WHEN live_status='upcoming' AND julianday(scheduled_at)>=julianday(?)
                                AND julianday(scheduled_at)<julianday(?) THEN 0 ELSE 1 END,
                              julianday(published_at) DESC,id DESC) AS source_rank
                    FROM social_items WHERE source_id IN ({placeholders}) AND
                        ((julianday(scheduled_at)>=julianday(?) AND julianday(scheduled_at)<julianday(?))
                         OR julianday(published_at)>=julianday(?))
                        AND (published_at IS NULL OR julianday(published_at)<=julianday(?))
                )
                SELECT * FROM candidates WHERE source_rank<=60
                ORDER BY source_rank,source_id
            """, (start.isoformat(), end.isoformat(), *ids, start.isoformat(), end.isoformat(),
                  (now-timedelta(days=30)).isoformat(), now.isoformat())).fetchall()
            terms = expanded(query)
            def in_window(r):
                try:
                    return start <= datetime.fromisoformat(r["scheduled_at"].replace("Z", "+00:00")) < end
                except (AttributeError, TypeError, ValueError):
                    return False
            def score(r):
                text = norm(r["title"]+" "+r["content"])
                return (r["live_status"] == "upcoming" and schedule and in_window(r),
                        any(has(text, t) for t in SCHEDULE) if schedule else False,
                        len(terms & tokens(text)))
            # Keep recent schedule-change posts even when their date differs.
            ranked = sorted((r for r in rows if participant_match(r["source_id"], r["title"]+" "+r["content"])), key=score, reverse=True)
            if schedule:
                ranked = [r for r in ranked if r["scheduled_at"] or any(
                    has(norm(r["title"]+" "+r["content"]), t) for t in
                    SCHEDULE+("中止","延期","変更","取消","改期","cancel","postpone","rescheduled"))]
            if event_kind in {"concert", "livestream"}:
                # Keep announcements even without a platform reservation, but
                # avoid giving the other event type the entire result budget.
                keys = CONCEPTS[0] if event_kind == "concert" else CONCEPTS[1]
                keys = keys + (("ワンマン", "単独ライブ", "live concert") if event_kind == "concert" else ("枠", "配信予定", "待機所"))
                def relevant(row):
                    body = norm(row["title"] + " " + row["content"])
                    return (event_kind == "livestream" and row["live_status"] in {"upcoming", "live"}) or any(has(body, t) for t in keys)
                corrections = ("中止", "延期", "変更", "取消", "改期", "cancel", "postpone", "rescheduled")
                ranked = [r for r in ranked if relevant(r)
                          or any(has(norm(r["title"]+" "+r["content"]), t) for t in corrections)]
                # Prioritize in-window native streams only for livestream requests.
                ranked.sort(key=lambda r: (event_kind == "livestream" and in_window(r)
                            and r["live_status"] == "upcoming", relevant(r),
                            len(terms & tokens(norm(r["title"]+" "+r["content"])))), reverse=True)
            for r in ranked[:item_limit]:
                item = dict(r)
                item.pop("source_rank", None)
                item["in_requested_window"] = in_window(r)
                if event_kind in {"concert", "livestream"}:
                    item["event_kind_match"] = relevant(r)
                item["content"] = item["content"][:1800]
                item["title"] = item["title"][:300]
                result["items"].append(item)
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if schedule and {"social_events", "social_event_sources", "event_processing_state"} <= tables:
                grouped_events = {}
                for row in conn.execute(f"""
                    SELECT e.id,e.event_type,e.title,e.scheduled_at,e.status,e.confidence,e.extraction_method,
                           e.evidence_text,e.updated_at,i.url,i.author,i.source_id,i.published_at,
                           i.live_status,i.revision,p.processed_revision,i.title AS source_title,i.content AS source_content
                    FROM social_events e JOIN social_event_sources es ON es.event_id=e.id
                    JOIN social_items i ON i.id=es.item_id
                    LEFT JOIN event_processing_state p ON p.item_id=i.id
                    WHERE i.source_id IN ({placeholders})
                    AND ( (? IS NULL OR e.event_type=?) )
                    AND (i.published_at IS NULL OR julianday(i.published_at)<=julianday(?))
                    AND ((julianday(e.scheduled_at)>=julianday(?) AND julianday(e.scheduled_at)<julianday(?))
                         OR (? IS NOT NULL AND e.scheduled_at IS NULL AND julianday(i.published_at)>=julianday(?)))
                    ORDER BY e.scheduled_at IS NULL,julianday(e.scheduled_at),e.id LIMIT ?
                """, (*ids,event_kind,event_kind,now.isoformat(),start.isoformat(),end.isoformat(),
                      event_kind,(now-timedelta(days=30)).isoformat(),200)):
                    item = dict(row)
                    body = " ".join(str(item.get(k) or "") for k in ("title", "evidence_text", "source_title", "source_content"))
                    if not participant_match(item["source_id"], body):
                        continue
                    item.pop("source_title", None)
                    item.pop("source_content", None)
                    if item["id"] in grouped_events:
                        previous = grouped_events[item["id"]]
                        previous["additional_sources"].append({k: item[k] for k in
                            ("url", "source_id", "published_at", "revision", "processed_revision")})
                        continue
                    if len(grouped_events) >= event_limit:
                        continue
                    item["additional_sources"] = []
                    grouped_events[item["id"]] = item
                    item["evidence_text"] = item["evidence_text"][:1000]
                    item["title"] = item["title"][:300]
                    result["events"].append(item)
            # Bound the evidence block without producing malformed JSON.
            while len(json.dumps(result, ensure_ascii=False)) > MAX_SOCIAL and (result["items"] or result["events"]):
                if result["items"]:
                    result["items"].pop()
                else:
                    result["events"].pop()
            if not result["items"] and not result["events"]:
                result["status"] = "no_matching_records"
    except (sqlite3.Error, OSError):
        LOG.warning("Social Watch retrieval unavailable", exc_info=True)
        return {"status": "database_unavailable", "items": [], "events": []}
    return result


def retrieve(query, root=PROJECT_ROOT, social_db=None, embedding_model=None, now=None):
    if social_db is None:
        from social_watch.config import SOCIAL_DB_PATH
        social_db = SOCIAL_DB_PATH
    if embedding_model is None:
        embedding_model = os.getenv("RETRIEVAL_EMBEDDING_MODEL", "").strip()
    static, semantic = static_search(query, root, embedding_model)
    result = {"knowledge": static, "social": social_search(query, social_db, now),
              "embedding_status": semantic}
    LOG.info("Retrieval: static=%d social=%s items=%d events=%d embeddings=%s",
             len(static), result["social"]["status"], len(result["social"]["items"]),
             len(result["social"]["events"]), semantic)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Inspect local retrieval evidence (no web search)")
    parser.add_argument("query")
    args = parser.parse_args()
    # CLI never uses embeddings.
    print(json.dumps(retrieve(args.query, embedding_model=""), ensure_ascii=False, indent=2))
