"""Calendar interpretation independent of conversation language and host TZ."""
from datetime import datetime, timedelta, timezone
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from entity_resolution import norm, has

JST = timezone(timedelta(hours=9))
ROLLING = ("next seven days", "next 7 days", "coming seven days", "coming week",
           "接下来七天", "接下来7天", "未来七天", "未来7天", "未来一周",
           "これから一週間", "これから1週間", "今後一週間", "今後7日間", "直近一週間")
EXCLUSION = (
    re.compile(r"除了(.{1,100}?)(?:之外|以外)"),
    re.compile(r"([^。！？、,，]{1,100}?)以外"),
    re.compile(r"\b(?:except(?: for)?|apart from|besides|other than)\s+([^,;.!?]{1,100})", re.I),
)


def split_exclusion(query):
    q = norm(query)
    for pattern in EXCLUSION:
        match = pattern.search(q)
        if match:
            return (q[:match.start()] + " " + q[match.end():]).strip(), match[1].strip()
    return q, ""


def parse_instant(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (AttributeError, ValueError, TypeError):
        return None


def calendar_zone(query, user_timezone=None):
    q = norm(query)
    if any(has(q, s) for s in ("jst", "日本時間", "日本时间", "japan time")):
        return JST, "Asia/Tokyo", "explicit"
    if any(has(q, s) for s in ("new york time", "纽约时间", "ニューヨーク時間", "america/new_york")):
        return ZoneInfo("America/New_York"), "America/New_York", "explicit"
    configured = user_timezone if user_timezone is not None else os.getenv("USER_TIMEZONE", "")
    if configured:
        try:
            return ZoneInfo(configured), configured, "configured"
        except (ZoneInfoNotFoundError, ValueError):
            return JST, "Asia/Tokyo", "invalid_configuration"
    return JST, "Asia/Tokyo", "event_default_user_unknown"


def temporal_context(query, now, calendar_window, user_timezone=None):
    if now.tzinfo is None:
        raise ValueError("as-of must include a timezone")
    main, excluded = split_exclusion(query)
    zone, label, basis = calendar_zone(main, user_timezone)
    local = now.astimezone(zone)
    if any(has(main, term) for term in ROLLING):
        start, end = local, local + timedelta(days=7)
        mode = "rolling_seven_local_days"
    else:
        start, end = calendar_window(main, now, zone)
        mode = "calendar_or_default"
    exclusion = None
    if excluded:
        # Resolve relative days in the same calendar unless exclusion explicitly
        # names a different time zone. Never use the exclusion as the main window.
        ez, elabel, ebasis = calendar_zone(excluded, user_timezone)
        if ebasis == "event_default_user_unknown":
            ez, elabel = zone, label
        a, b = calendar_window(excluded, now, ez)
        dated = (b - a) <= timedelta(days=1)
        exclusion = {"reference": excluded, "timezone": elabel,
                     "start": a.isoformat() if dated else None,
                     "end": b.isoformat() if dated else None}
    return {"as_of_utc": now.astimezone(timezone.utc).isoformat(),
            "calendar_timezone": label, "timezone_basis": basis,
            "calendar_today": local.date().isoformat(),
            "event_timezone": "Asia/Tokyo", "window_mode": mode,
            "window_start": start.isoformat(), "window_end": end.isoformat(),
            "exclusion": exclusion}
