"""Bounded, process-local reference continuity; never derived from generated chat."""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

from knowledge_retrieval import norm, has
from hybrid_retrieval import event_kinds, entity_ids, TIME_QUESTION, PAST, FUTURE

MAX_SESSIONS = 64
MAX_TURNS = 6
MAX_CHARS = 14000
TTL = timedelta(hours=6)


class SessionEvidence:
    def __init__(self):
        self._sessions = OrderedDict()

    def clear(self, sid):
        self._sessions.pop(sid, None)

    def remember(self, sid, evidence, now=None):
        now = now or datetime.now(timezone.utc)
        plan = evidence.get("plan", {})
        # Only retain original retrieved records, not model answers, user claims
        # or previously carried snapshots. Keep their original dates and status.
        routes = []
        for route in evidence.get("routes", []):
            social = route.get("social", {})
            if social.get("items") or social.get("events"):
                routes.append({"task": route["task"], "social": deepcopy(social)})
        web = [deepcopy(w) for w in evidence.get("web", [])
               if w.get("observations") and w.get("status") == "cited_search_summary"]
        if not routes and not web:
            return
        record = {"captured_at": now.isoformat(), "plan": deepcopy(plan),
                  "routes": routes, "web": web}
        # Whole-record truncation; do not detach citations from observations.
        if len(json.dumps(record, ensure_ascii=False)) > MAX_CHARS:
            for route in routes:
                social = route["social"]
                while social["items"] and len(json.dumps(record, ensure_ascii=False)) > MAX_CHARS:
                    social["items"].pop()
                while social["events"] and len(json.dumps(record, ensure_ascii=False)) > MAX_CHARS:
                    social["events"].pop()
            while web and len(json.dumps(record, ensure_ascii=False)) > MAX_CHARS:
                web.pop()
        if len(json.dumps(record, ensure_ascii=False)) > MAX_CHARS:
            return
        if not any(r["social"]["items"] or r["social"]["events"] for r in routes) and not web:
            return
        records = self._sessions.setdefault(sid, [])
        records[:] = [r for r in records if now-datetime.fromisoformat(r["captured_at"]) <= TTL]
        records.append(record)
        records[:] = records[-MAX_TURNS:]
        self._sessions.move_to_end(sid)
        while len(self._sessions) > MAX_SESSIONS:
            self._sessions.popitem(last=False)

    def relevant(self, sid, query, current, now=None):
        now = now or datetime.now(timezone.utc)
        q = norm(query)
        current_plan = current.get("plan", {})
        tasks = set(current_plan.get("tasks", ())) - {"local"}
        ids = set(entity_ids(q))
        kinds = set(event_kinds(q))
        # Keep an immediately relevant historical stream/schedule reference even
        # if the user is joking, not asking for another search. Never equate a
        # previous schedule with proof that the stream actually took place.
        temporal = any(has(q, t) for t in TIME_QUESTION + PAST + FUTURE)
        reference = any(has(q, t) for t in (
            "streaming", "morning stream", "that stream", "that schedule",
            "直播", "日程", "配信", "スケジュール", "告知"))
        matches = []
        limit = 2 if current_plan.get("temporal", {}).get("exclusion") else 1
        for record in reversed(self._sessions.get(sid, [])):
            if now - datetime.fromisoformat(record["captured_at"]) > TTL:
                continue
            plan = record["plan"]
            prior_tasks = set(plan.get("tasks", ()))
            prior_ids = set(plan.get("entities", ())) | set(plan.get("targets", ()))
            if ids and not ids & prior_ids:
                continue
            same_task = bool(tasks & prior_tasks)
            event_ref = bool(prior_tasks & {"livestream", "concert"} and
                             (kinds & prior_tasks or (temporal and reference)))
            if same_task or event_ref:
                matches.append(deepcopy(record))
                if len(matches) >= limit:
                    break
        return matches
