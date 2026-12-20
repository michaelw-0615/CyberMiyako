"""Conservative, deterministic event identity over retrieved public records.

Never promotes generated conversation or unstructured web prose to event facts.
"""
import re
from urllib.parse import urlsplit, parse_qs
from entity_resolution import norm, resolve
from knowledge_retrieval import ENTITY_REGISTRY, PUBLIC_ENTITIES
from temporal_resolution import parse_instant, JST

# Topic aliases are search keys, never proof of event existence.
TOPICS = {
    "sea_turtle_soup": ("海龟汤", "海亀のスープ", "ウミガメのスープ", "sea turtle soup", "turtle soup"),
    "momotetsu2": ("桃铁2", "桃鉄2", "momotetsu 2", "momotaro dentetsu 2"),
}
COLLAB = ("联动", "聯動", "コラボ", "collab", "collaboration")
STATUS = {"upcoming", "scheduled", "announced", "extracted", "live", "ended", "completed", "cancelled", "canceled", "postponed", "rescheduled"}


def topic(title):
    q = norm(title)
    for key, aliases in TOPICS.items():
        if any(norm(a) in q for a in aliases):
            return key
    return re.sub(r"[^\w]", "", q)


def youtube_id(url):
    try:
        p = urlsplit(url or "")
        host = p.hostname or ""
        value = (p.path.strip("/").split("/")[0] if host == "youtu.be" else
                 parse_qs(p.query).get("v", [""])[0] or
                 (p.path.split("/")[2] if p.path.startswith(("/live/", "/shorts/")) else "")
                 if host in {"youtube.com", "www.youtube.com", "m.youtube.com"} else "")
        return value if re.fullmatch(r"[A-Za-z0-9_-]{11}", value) else None
    except (ValueError, IndexError):
        return None


def records(evidence):
    for freshness, snapshot in [("current", evidence)] + [
            ("previous", p) for p in evidence.get("prior_evidence", [])]:
        for route in snapshot.get("routes", []):
            kind = route.get("task")
            if kind not in ("livestream", "concert"):
                continue
            social = route.get("social", {})
            for origin, rows in (("native", social.get("items", [])), ("extracted", social.get("events", []))):
                for row in rows:
                    start = parse_instant(row.get("scheduled_at"))
                    state = row.get("live_status" if origin == "native" else "status")
                    if not start or (origin == "native" and (kind != "livestream" or state not in STATUS)):
                        continue
                    title = row.get("title") or ""
                    url = row.get("url")
                    # An extracted announcement may contain a direct reservation
                    # link; use it only when exactly one video ID is present.
                    body = row.get("evidence_text") or row.get("content") or ""
                    links = {v for link in re.findall(r"https?://[^\s<>\"「」]+", body)
                             if (v := youtube_id(link.rstrip(".,!?)]。、")))}
                    vid = youtube_id(url) if origin == "native" else (next(iter(links)) if len(links) == 1 else None)
                    key = topic(title)
                    if origin == "extracted" and key not in TOPICS:
                        matches = {k for k, aliases in TOPICS.items() if any(norm(a) in norm(body) for a in aliases)}
                        if len(matches) == 1:
                            key = next(iter(matches))
                    participants = {e["entity_id"] for e in resolve(title + " " + body, ENTITY_REGISTRY)[0]
                                    if e["entity_id"] in PUBLIC_ENTITIES - {"yumemita"}}
                    # Source account is not proof of participation for a post.
                    owner = (row.get("source_id") or "").split("_")[0]
                    if origin == "native" and owner in PUBLIC_ENTITIES - {"yumemita"}:
                        participants.add(owner)
                    yield {"kind": kind, "participants_hint": sorted(participants), "origin": origin, "title": title, "topic": key,
                           "scheduled_utc": start.isoformat(), "scheduled_jst": start.astimezone(JST).isoformat(),
                           "status": state, "freshness": freshness, "source_id": row.get("source_id"),
                           "url": url, "video_id": vid, "collaboration_hint": any(w in norm(title + " " + body) for w in COLLAB),
                           "record_id": row.get("id"), "revision": row.get("revision"),
                           "processed_revision": row.get("processed_revision"),
                           "confidence": row.get("confidence"), "checked_at": social.get("checked_at"),
                           "updated_at": row.get("updated_at"),
                           "source_health": next((h for h in social.get("source_health", [])
                                                  if h.get("id") == row.get("source_id")), None),
                           "additional_sources": row.get("additional_sources", [])}


def same_event(a, b):
    if a["kind"] != b["kind"]:
        return False
    if a["video_id"] and b["video_id"]:
        if a["video_id"] == b["video_id"]:
            return True
        # Separate waiting rooms can represent the same joint activity. Only
        # merge when the specific topic, time and explicit member set agree.
        return bool(a["topic"] in TOPICS and a["topic"] == b["topic"]
                    and a["scheduled_utc"] == b["scheduled_utc"]
                    and a["collaboration_hint"] and b["collaboration_hint"]
                    and len(a["participants_hint"]) >= 2
                    and a["participants_hint"] == b["participants_hint"])
    if a["origin"] == b["origin"] and a["record_id"] is not None and a["record_id"] == b["record_id"]:
        return True
    # Require specific title/topic AND exact instant. Never merge by date alone.
    specific = a["topic"] in TOPICS or (
        len(a["topic"]) >= 10 and a["source_id"] == b["source_id"]
        and not a["topic"].endswith(("livestream", "concert")))
    return bool(specific and a["topic"] == b["topic"]
                and a["scheduled_utc"] == b["scheduled_utc"])


def resolve_events(evidence):
    plan = evidence.get("plan", {})
    temporal = plan.get("temporal", {})
    if not temporal or not set(plan.get("tasks", [])) & {"livestream", "concert"}:
        return {}
    groups = []
    for row in records(evidence):
        matches = [g for g in groups if all(same_event(row, old) for old in g)]
        if len(matches) == 1:
            if row not in matches[0]:
                matches[0].append(row)
        else:
            groups.append([row])
    start, end = (parse_instant(temporal.get(k)) for k in ("window_start", "window_end"))
    now = parse_instant(temporal.get("as_of_utc"))
    events = []
    for g in groups:
        current = [r for r in g if r["freshness"] == "current"]
        # Current evidence first; do not erase a dated cancellation or revision
        # merely because a second source still lists an upcoming reservation.
        primary = max(current or g, key=lambda r: (r["origin"] == "native", r["updated_at"] or ""))
        statuses = sorted({r["status"] for r in g if r["status"]})
        times = {r["scheduled_utc"] for r in g}
        conflict = len(times) > 1 or (bool(set(statuses) & {"cancelled","canceled","postponed","rescheduled","ended","completed"})
                                      and bool(set(statuses) & {"upcoming","scheduled","announced","extracted","live"}))
        instant = parse_instant(primary["scheduled_utc"])
        events.append({"id": "event-" + str(len(events)+1), "title": primary["title"],
                       "scheduled_utc": primary["scheduled_utc"], "scheduled_jst": primary["scheduled_jst"],
                       "in_requested_window": bool(start and end and start <= instant < end),
                       "past_at_query": bool(now and instant < now), "status": primary["status"],
                       "status_conflict": conflict, "candidate_only": True,
                       "previous_only": not current, "observed_statuses": statuses, "sources": g})
    # Distinct reservations with incomplete participant evidence may be parallel
    # activities or the same collaboration. Surface uncertainty instead of
    # silently counting them as two confirmed events.
    possible = []
    for i, a in enumerate(events):
        for b in events[i+1:]:
            if (a["scheduled_utc"] == b["scheduled_utc"]
                    and topic(a["title"]) in TOPICS and topic(a["title"]) == topic(b["title"])):
                possible.append([a["id"], b["id"]])
    exclusion = temporal.get("exclusion")
    outcome = {"status": "not_requested", "event_ids": []}
    if exclusion:
        ref = norm(exclusion["reference"])
        a, b = parse_instant(exclusion["start"]), parse_instant(exclusion["end"])
        labels = [key for key, aliases in TOPICS.items() if any(norm(x) in ref for x in aliases)]
        candidates = []
        for event in events:
            t = parse_instant(event["scheduled_utc"])
            title = next((r["topic"] for r in event["sources"] if r["topic"] in TOPICS), topic(event["title"]))
            title_match = bool(labels and title in labels) or (len(title) >= 5 and title in topic(ref))
            date_match = bool(a and b and a <= t < b)
            collab = any(word in ref for word in COLLAB)
            collab_match = any(r["collaboration_hint"] for r in event["sources"])
            if (title_match and (not a or date_match)) or (date_match and collab and collab_match):
                candidates.append(event)
        if len(candidates) == 1 and not candidates[0]["status_conflict"]:
            outcome = {"status": "resolved", "event_ids": [candidates[0]["id"]]}
        else:
            outcome = {"status": "ambiguous_or_unmatched", "event_ids": [],
                       "candidate_ids": [e["id"] for e in candidates]}
    for e in events:
        e["excluded"] = e["id"] in outcome["event_ids"]
    # Preserve source records as a bounded reference; do not invent coverage.
    import json
    bounded = []
    # Prioritize excluded group so its identity is not lost to truncation.
    for e in sorted(events, key=lambda e: (not e["excluded"], not e["in_requested_window"], e["previous_only"])):
        if len(bounded) < 20 and len(json.dumps(bounded + [e], ensure_ascii=False)) <= 14000:
            bounded.append(e)
    return {"events": bounded, "truncated": len(events) > len(bounded), "exclusion": outcome,
            "possible_duplicate_groups": possible[:20], "web_summaries_are_unstructured": True}
