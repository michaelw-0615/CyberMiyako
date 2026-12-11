
"""
CyberMiyako - Social Watch API Router
"""

from typing import Optional

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)

from pydantic import BaseModel

from .database import (
    database_connection,
    get_sources,
    get_social_feed,
    get_notifications,
    get_unread_count,
    get_monitor_state,
    mark_notification_read,
    mark_all_notifications_read,
)


router = APIRouter()


# ========================================
# Request models
# ========================================

class ReadStatusRequest(BaseModel):

    is_read: bool = True


# ========================================
# Internal queries
# ========================================

def get_upcoming_items() -> list[dict]:

    with database_connection() as conn:

        rows = conn.execute(
            """
            SELECT

                id,
                source_id,
                platform,
                external_id,
                author,
                title,
                content,
                url,
                thumbnail_url,
                published_at,
                first_seen_at,
                last_seen_at,
                live_status,
                scheduled_at,
                started_at,
                ended_at,
                revision

            FROM social_items

            WHERE live_status IN (
                'upcoming',
                'live'
            )

            ORDER BY

                CASE
                    WHEN live_status = 'live'
                    THEN 0
                    ELSE 1
                END,

                scheduled_at IS NULL,

                scheduled_at ASC

            LIMIT 100
            """
        ).fetchall()

        return [dict(row) for row in rows]


def get_source_statuses() -> list[dict]:

    result = []

    for source in get_sources():

        state = get_monitor_state(
            source["id"]
        ) or {}

        result.append(
            {
                **source,

                "initialized": bool(
                    state.get(
                        "initialized",
                        False,
                    )
                ),

                "last_attempt_at": state.get(
                    "last_attempt_at"
                ),

                "last_success_at": state.get(
                    "last_success_at"
                ),

                "consecutive_failures": state.get(
                    "consecutive_failures",
                    0,
                ),

                "last_error": state.get(
                    "last_error"
                ),
            }
        )

    return result


# ========================================
# Dashboard
# ========================================

@router.get("/dashboard")
def social_dashboard():

    sources = get_source_statuses()

    upcoming = get_upcoming_items()

    return {

        "unread_count": get_unread_count(),

        "enabled_sources": sum(
            1 for source in sources
            if source["enabled"]
        ),

        "upcoming_count": sum(
            1 for item in upcoming
            if item["live_status"] == "upcoming"
        ),

        "live_count": sum(
            1 for item in upcoming
            if item["live_status"] == "live"
        ),

        "feed": get_social_feed(
            limit=50
        ),

        "notifications": get_notifications(
            limit=50
        ),

        "upcoming": upcoming,

        "sources": sources,
        "worker": social_worker_status(),
        "events": social_events(50),
    }


# ========================================
# Social feed
# ========================================

@router.get("/feed")
def social_feed(

    platform: Optional[str] = None,

    source_id: Optional[str] = None,

    limit: int = Query(
        default=50,
        ge=1,
        le=200,
    ),

    offset: int = Query(
        default=0,
        ge=0,
    ),

):

    return get_social_feed(

        platform=platform,

        source_id=source_id,

        limit=limit,

        offset=offset,
    )


# ========================================
# Notifications
# ========================================

@router.get("/notifications")
def social_notifications(

    unread_only: bool = False,

    limit: int = Query(
        default=50,
        ge=1,
        le=200,
    ),

    offset: int = Query(
        default=0,
        ge=0,
    ),

):

    return get_notifications(

        unread_only=unread_only,

        limit=limit,

        offset=offset,
    )


@router.get("/unread-count")
def social_unread_count():

    return {
        "count": get_unread_count()
    }


@router.patch("/notifications/{notification_id}/read")
def update_read_status(

    notification_id: int,

    request: ReadStatusRequest,

):

    updated = mark_notification_read(

        notification_id,

        is_read=request.is_read,
    )

    if not updated:

        raise HTTPException(

            status_code=404,

            detail="Notification not found.",
        )

    return {

        "success": True,

        "unread_count": get_unread_count(),
    }


@router.post("/notifications/read-all")
def read_all_notifications():

    updated_count = mark_all_notifications_read()

    return {

        "success": True,

        "updated_count": updated_count,

        "unread_count": get_unread_count(),
    }


# ========================================
# Livestreams
# ========================================

@router.get("/upcoming")
def social_upcoming():

    return get_upcoming_items()


# ========================================
# Source configuration and status
# ========================================

@router.get("/sources")
def social_sources():

    return get_sources()


@router.get("/status")
def social_status():

    return get_source_statuses()

@router.get("/worker-status")
def social_worker_status():
    from .worker_runtime import get_worker_state
    return get_worker_state()

@router.get("/events")
def social_events(limit: int = Query(default=50, ge=1, le=200)):
    from .database import utc_now
    with database_connection() as conn:
        rows = conn.execute("""SELECT e.*, (SELECT s.url FROM social_event_sources es JOIN social_items s ON s.id=es.item_id WHERE es.event_id=e.id LIMIT 1) AS source_url
            FROM social_events e WHERE e.status='extracted' AND e.scheduled_at>=? ORDER BY e.scheduled_at LIMIT ?""", (utc_now(),limit)).fetchall()
        return [dict(row) for row in rows]
