
"""
CyberMiyako - Social Watch Database

Independent SQLite storage for public
social media content and notifications.
"""

import json
import sqlite3

from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Optional

from .config import (
    SOCIAL_DB_PATH,
    SOCIAL_SOURCES_PATH,
)

from .models import (
    SocialItem,
    SUPPORTED_PLATFORMS,
)


from .migrations import LATEST_SCHEMA_VERSION, run_migrations

SCHEMA_VERSION = LATEST_SCHEMA_VERSION


# ========================================
# Time utilities
# ========================================

def utc_now() -> str:
    """
    Return the current UTC time in ISO format.
    """

    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    )


# ========================================
# Database connection
# ========================================

def get_connection() -> sqlite3.Connection:

    SOCIAL_DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    conn = sqlite3.connect(
        str(SOCIAL_DB_PATH),
        timeout=10.0,
    )

    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA foreign_keys = ON")

    conn.execute("PRAGMA busy_timeout = 10000")

    return conn


@contextmanager
def database_connection():

    conn = get_connection()

    try:

        yield conn

        conn.commit()

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# ========================================
# Database initialization
# ========================================

def initialize_database():

    with database_connection() as conn:

        version = conn.execute(
            "PRAGMA user_version"
        ).fetchone()[0]

        if version > SCHEMA_VERSION:

            raise RuntimeError(
                "Database schema is newer than "
                "the supported version."
            )

        conn.execute("PRAGMA journal_mode = WAL")

        if version == 0:
            conn.executescript(
                """
                BEGIN IMMEDIATE;

                CREATE TABLE IF NOT EXISTS sources (

                    id TEXT PRIMARY KEY,

                    platform TEXT NOT NULL,

                    name TEXT NOT NULL,

                    handle TEXT NOT NULL,

                    platform_account_id TEXT,

                    category TEXT NOT NULL
                        DEFAULT 'primary',

                    enabled INTEGER NOT NULL
                        DEFAULT 1
                        CHECK(enabled IN (0, 1)),

                    poll_interval_minutes INTEGER NOT NULL
                        DEFAULT 15
                        CHECK(poll_interval_minutes > 0),

                    event_types_json TEXT NOT NULL
                        DEFAULT '[]',

                    created_at TEXT NOT NULL,

                    updated_at TEXT NOT NULL,

                    UNIQUE(platform, handle)
                );


                CREATE TABLE IF NOT EXISTS social_items (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    source_id TEXT NOT NULL,

                    platform TEXT NOT NULL,

                    external_id TEXT NOT NULL,

                    author TEXT NOT NULL,

                    title TEXT NOT NULL DEFAULT '',

                    content TEXT NOT NULL DEFAULT '',

                    url TEXT NOT NULL,

                    thumbnail_url TEXT DEFAULT '',

                    published_at TEXT,

                    first_seen_at TEXT NOT NULL,

                    last_seen_at TEXT NOT NULL,

                    updated_at TEXT NOT NULL,

                    live_status TEXT NOT NULL
                        DEFAULT 'none'
                        CHECK(
                            live_status IN (
                                'none',
                                'upcoming',
                                'live',
                                'ended',
                                'unknown'
                            )
                        ),

                    scheduled_at TEXT,

                    started_at TEXT,

                    ended_at TEXT,

                    language TEXT,

                    revision INTEGER NOT NULL DEFAULT 1,

                    raw_json TEXT,

                    UNIQUE(platform, external_id),

                    FOREIGN KEY(source_id)
                        REFERENCES sources(id)
                        ON DELETE RESTRICT
                );


                CREATE TABLE IF NOT EXISTS notifications (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    item_id INTEGER NOT NULL,

                    event_type TEXT NOT NULL,

                    revision INTEGER NOT NULL,

                    message TEXT NOT NULL,

                    details_json TEXT,

                    created_at TEXT NOT NULL,

                    is_read INTEGER NOT NULL
                        DEFAULT 0
                        CHECK(is_read IN (0, 1)),

                    read_at TEXT,

                    UNIQUE(item_id, event_type, revision),

                    FOREIGN KEY(item_id)
                        REFERENCES social_items(id)
                        ON DELETE CASCADE
                );


                CREATE TABLE IF NOT EXISTS monitor_state (

                    source_id TEXT PRIMARY KEY,

                    initialized INTEGER NOT NULL
                        DEFAULT 0
                        CHECK(initialized IN (0, 1)),

                    last_attempt_at TEXT,

                    last_success_at TEXT,

                    last_cursor TEXT,

                    consecutive_failures INTEGER NOT NULL
                        DEFAULT 0,

                    last_error TEXT,

                    FOREIGN KEY(source_id)
                        REFERENCES sources(id)
                        ON DELETE CASCADE
                );


                CREATE TABLE IF NOT EXISTS knowledge_candidates (

                    id INTEGER PRIMARY KEY AUTOINCREMENT,

                    item_id INTEGER NOT NULL,

                    subject TEXT NOT NULL,

                    category TEXT NOT NULL,

                    fact TEXT NOT NULL,

                    evidence_type TEXT,

                    source_url TEXT NOT NULL,

                    source_published_at TEXT,

                    review_status TEXT NOT NULL
                        DEFAULT 'pending'
                        CHECK(
                            review_status IN (
                                'pending',
                                'approved',
                                'rejected'
                            )
                        ),

                    valid_until TEXT,

                    tags_json TEXT DEFAULT '[]',

                    created_at TEXT NOT NULL,

                    reviewed_at TEXT,

                    FOREIGN KEY(item_id)
                        REFERENCES social_items(id)
                        ON DELETE CASCADE
                );


                CREATE INDEX IF NOT EXISTS
                    idx_items_source_time
                ON social_items(
                    source_id,
                    published_at DESC
                );


                CREATE INDEX IF NOT EXISTS
                    idx_items_first_seen
                ON social_items(first_seen_at DESC);


                CREATE INDEX IF NOT EXISTS
                    idx_items_live_status
                ON social_items(live_status);


                CREATE INDEX IF NOT EXISTS
                    idx_notifications_unread
                ON notifications(
                    is_read,
                    created_at DESC
                );


                CREATE INDEX IF NOT EXISTS
                    idx_knowledge_review
                ON knowledge_candidates(review_status);


                PRAGMA user_version = 1;

                COMMIT;
                """
            )

        run_migrations(conn)


# ========================================
# Source configuration
# ========================================

def sync_sources_from_json() -> int:
    """
    Synchronize sources.json with the database.

    Removed sources are disabled, not deleted.
    """

    if not SOCIAL_SOURCES_PATH.exists():

        raise FileNotFoundError(
            f"Sources file not found: "
            f"{SOCIAL_SOURCES_PATH}"
        )

    with open(
        SOCIAL_SOURCES_PATH,
        "r",
        encoding="utf-8-sig",
    ) as file:

        config = json.load(file)

    sources = config.get("sources")

    if not isinstance(sources, list):

        raise ValueError(
            "sources.json must contain a sources list."
        )

    now = utc_now()

    active_ids = set()

    required_fields = {
        "id",
        "platform",
        "name",
        "handle",
    }

    # Validate before updating database.

    for source in sources:

        if not required_fields.issubset(source):

            raise ValueError(
                "Source is missing required fields."
            )

        if source["id"] in active_ids:

            raise ValueError(
                f"Duplicate source ID: {source['id']}"
            )

        if source["platform"] not in SUPPORTED_PLATFORMS:

            raise ValueError(
                f"Unsupported platform: "
                f"{source['platform']}"
            )

        if not isinstance(
            source.get("enabled", True),
            bool,
        ):

            raise ValueError(
                "Source enabled must be true or false."
            )

        if int(
            source.get("poll_interval_minutes", 15)
        ) <= 0:

            raise ValueError(
                "Poll interval must be positive."
            )

        active_ids.add(source["id"])

    with database_connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        for source in sources:

            existing_source = conn.execute(
                """
                SELECT platform, handle
                FROM sources
                WHERE id = ?
                """,
                (source["id"],),
            ).fetchone()

            if existing_source and (
                existing_source["platform"]
                != source["platform"]
                or existing_source["handle"]
                != source["handle"]
            ):

                raise ValueError(
                    "Do not reuse a source ID for a "
                    "different platform or account. "
                    f"Source: {source['id']}"
                )

            conn.execute(
                """
                INSERT INTO sources (

                    id,
                    platform,
                    name,
                    handle,
                    category,
                    enabled,
                    poll_interval_minutes,
                    event_types_json,
                    created_at,
                    updated_at

                )

                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT(id) DO UPDATE SET

                    name = excluded.name,

                    category = excluded.category,

                    enabled = excluded.enabled,

                    poll_interval_minutes =
                        excluded.poll_interval_minutes,

                    event_types_json =
                        excluded.event_types_json,

                    updated_at = excluded.updated_at
                """,
                (
                    source["id"],
                    source["platform"],
                    source["name"],
                    source["handle"],
                    source.get("category", "primary"),
                    int(source.get("enabled", True)),
                    int(
                        source.get(
                            "poll_interval_minutes",
                            15,
                        )
                    ),
                    json.dumps(
                        source.get("event_types", []),
                        ensure_ascii=False,
                    ),
                    now,
                    now,
                ),
            )

            conn.execute(
                """
                INSERT OR IGNORE INTO monitor_state (
                    source_id
                )
                VALUES (?)
                """,
                (source["id"],),
            )

        # Disable removed sources without deleting history.

        existing = conn.execute(
            "SELECT id FROM sources"
        ).fetchall()

        for row in existing:

            if row["id"] not in active_ids:

                conn.execute(
                    """
                    UPDATE sources

                    SET enabled = 0,
                        updated_at = ?

                    WHERE id = ?
                    """,
                    (now, row["id"]),
                )

    return len(sources)


def get_sources(
    enabled_only: bool = False,
) -> list[dict]:

    sql = """
        SELECT *
        FROM sources
    """

    if enabled_only:

        sql += " WHERE enabled = 1"

    sql += " ORDER BY platform, name"

    with database_connection() as conn:

        rows = conn.execute(sql).fetchall()

        result = []

        for row in rows:

            source = dict(row)

            source["enabled"] = bool(source["enabled"])

            source["event_types"] = json.loads(
                source.pop("event_types_json")
            )

            result.append(source)

        return result


def set_platform_account_id(
    source_id: str,
    account_id: str,
):

    with database_connection() as conn:

        conn.execute(
            """
            UPDATE sources

            SET platform_account_id = ?,
                updated_at = ?

            WHERE id = ?
            """,
            (
                account_id,
                utc_now(),
                source_id,
            ),
        )


# ========================================
# Notification helper
# ========================================

def _create_notification(
    conn: sqlite3.Connection,
    item_id: int,
    event_type: str,
    revision: int,
    message: str,
    details: Optional[dict] = None,
):

    conn.execute(
        """
        INSERT OR IGNORE INTO notifications (

            item_id,
            event_type,
            revision,
            message,
            details_json,
            created_at

        )

        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            item_id,
            event_type,
            revision,
            message,
            json.dumps(
                details or {},
                ensure_ascii=False,
            ),
            utc_now(),
        ),
    )


# ========================================
# Social item storage
# ========================================

def _save_social_item(
    conn: sqlite3.Connection,
    item: SocialItem,
    notify: bool = True,
) -> dict:

    now = utc_now()

    data = asdict(item)

    source = conn.execute(
        """
        SELECT platform, event_types_json
        FROM sources
        WHERE id = ?
        """,
        (item.source_id,),
    ).fetchone()

    if source is None:

        raise ValueError(
            f"Unknown source: {item.source_id}"
        )

    if source["platform"] != item.platform:

        raise ValueError(
            "Item platform does not match its source."
        )

    allowed_events = set(
        json.loads(source["event_types_json"])
    )

    existing = conn.execute(
        """
        SELECT *
        FROM social_items

        WHERE platform = ?
          AND external_id = ?
        """,
        (
            item.platform,
            item.external_id,
        ),
    ).fetchone()

    # ------------------------------------
    # New item
    # ------------------------------------

    if existing is None:

        cursor = conn.execute(
            """
            INSERT INTO social_items (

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
                updated_at,
                live_status,
                scheduled_at,
                started_at,
                ended_at,
                language,
                raw_json,
                media_json, references_json, metadata_json,
                revision

            )

            VALUES (

                :source_id,
                :platform,
                :external_id,
                :author,
                :title,
                :content,
                :url,
                :thumbnail_url,
                :published_at,
                :first_seen_at,
                :last_seen_at,
                :updated_at,
                :live_status,
                :scheduled_at,
                :started_at,
                :ended_at,
                :language,
                :raw_json,
                :media_json, :references_json, :metadata_json,
                1

            )
            """,
            {
                **data,
                "first_seen_at": now,
                "last_seen_at": now,
                "updated_at": now,
            },
        )

        item_id = cursor.lastrowid

        if item.live_status == "upcoming":

            event_type = "scheduled_stream"

        elif item.live_status == "live":

            event_type = "stream_started"

        elif item.platform == "youtube":

            event_type = "new_video"

        else:

            event_type = "new_post"

        events = []

        if notify and event_type in allowed_events:

            _create_notification(
                conn,
                item_id,
                event_type,
                1,
                (
                    f"{item.author}: "
                    f"{item.title or 'New public update'}"
                ),
                {
                    "live_status": item.live_status,
                    "scheduled_at": item.scheduled_at,
                },
            )

            events.append(event_type)

        return {
            "id": item_id,
            "action": "inserted",
            "revision": 1,
            "events": events,
        }

    # ------------------------------------
    # Existing item
    # ------------------------------------

    if existing["source_id"] != item.source_id:

        raise ValueError(
            "Existing item belongs to a different source."
        )

    item_id = existing["id"]

    # Do not overwrite a known livestream state
    # with an incomplete API response.

    if (
        data["live_status"] == "unknown"
        or (
            data["live_status"] == "none"
            and existing["live_status"]
            in {"upcoming", "live", "ended"}
        )
    ):

        data["live_status"] = existing["live_status"]

    # Preserve known values if a new response
    # does not contain these optional fields.

    for field in (
        "scheduled_at",
        "started_at",
        "ended_at",
        "published_at",
    ):

        if data[field] is None:

            data[field] = existing[field]

    if data["raw_json"] is None:
        data["raw_json"] = existing["raw_json"]

    compared_fields = (
        "media_json", "references_json", "metadata_json",

        "author",
        "title",
        "content",
        "url",
        "thumbnail_url",
        "published_at",
        "live_status",
        "scheduled_at",
        "started_at",
        "ended_at",
        "language",
    )

    changes = {}

    for field in compared_fields:

        if existing[field] != data[field]:

            changes[field] = {
                "old": existing[field],
                "new": data[field],
            }

    # ------------------------------------
    # No meaningful change
    # ------------------------------------

    if not changes:

        conn.execute(
            """
            UPDATE social_items

            SET last_seen_at = ?,
                raw_json = ?

            WHERE id = ?
            """,
            (
                now,
                data["raw_json"],
                item_id,
            ),
        )

        return {
            "id": item_id,
            "action": "unchanged",
            "revision": existing["revision"],
            "events": [],
        }

    # ------------------------------------
    # Update existing content
    # ------------------------------------

    revision = existing["revision"] + 1

    conn.execute(
        """
        UPDATE social_items SET

            author = :author,

            title = :title,

            content = :content,

            url = :url,

            thumbnail_url = :thumbnail_url,

            published_at = :published_at,

            last_seen_at = :last_seen_at,

            updated_at = :updated_at,

            live_status = :live_status,

            scheduled_at = :scheduled_at,

            started_at = :started_at,

            ended_at = :ended_at,

            language = :language,

            raw_json = :raw_json,
            media_json = :media_json, references_json = :references_json, metadata_json = :metadata_json,

            revision = :revision

        WHERE id = :id
        """,
        {
            **data,
            "id": item_id,
            "last_seen_at": now,
            "updated_at": now,
            "revision": revision,
        },
    )

    # ------------------------------------
    # Detect notification events
    # ------------------------------------

    detected_events = []

    if (
        "scheduled_at" in changes
        and existing["scheduled_at"] is not None
        and data["scheduled_at"] is not None
        and data["live_status"] == "upcoming"
    ):

        detected_events.append("schedule_changed")

    if "live_status" in changes:

        if data["live_status"] == "upcoming":

            detected_events.append("scheduled_stream")

        elif data["live_status"] == "live":

            detected_events.append("stream_started")

        elif data["live_status"] == "ended":

            detected_events.append("stream_ended")

    elif (
        data["live_status"] == "upcoming"
        and "scheduled_at" in changes
        and existing["scheduled_at"] is None
    ):

        detected_events.append("scheduled_stream")

    if (
        "title" in changes
        or "content" in changes
    ):

        detected_events.append("content_updated")

    events = []

    if notify:

        for event_type in detected_events:

            if event_type not in allowed_events:
                continue

            _create_notification(
                conn,
                item_id,
                event_type,
                revision,
                (
                    f"{item.author}: "
                    f"{event_type.replace('_', ' ')}"
                ),
                changes,
            )

            events.append(event_type)

    return {
        "id": item_id,
        "action": "updated",
        "revision": revision,
        "events": events,
    }


def save_social_item(
    item: SocialItem,
    notify: bool = True,
) -> dict:

    with database_connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        return _save_social_item(
            conn,
            item,
            notify=notify,
        )


# ========================================
# Monitoring state
# ========================================

def get_monitor_state(
    source_id: str,
) -> Optional[dict]:

    with database_connection() as conn:

        row = conn.execute(
            """
            SELECT *
            FROM monitor_state
            WHERE source_id = ?
            """,
            (source_id,),
        ).fetchone()

        return dict(row) if row else None


def mark_poll_attempt(source_id: str):

    with database_connection() as conn:

        conn.execute(
            """
            UPDATE monitor_state

            SET last_attempt_at = ?

            WHERE source_id = ?
            """,
            (
                utc_now(),
                source_id,
            ),
        )


def mark_poll_failure(
    source_id: str,
    error: str,
    retry_not_before: Optional[str] = None,
):

    with database_connection() as conn:

        conn.execute(
            """
            UPDATE monitor_state

            SET consecutive_failures =
                consecutive_failures + 1,

                last_error = ?, retry_not_before = ?

            WHERE source_id = ?
            """,
            (
                error[:1000],
                retry_not_before,
                source_id,
            ),
        )


def save_poll_result(
    source_id: str,
    items: list[SocialItem],
    cursor: Optional[str] = None,
) -> dict:
    """
    Save an entire successful polling batch.

    First successful poll establishes a baseline
    without generating historical notifications.
    """

    with database_connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        state = conn.execute(
            """
            SELECT initialized
            FROM monitor_state
            WHERE source_id = ?
            """,
            (source_id,),
        ).fetchone()

        if state is None:

            raise ValueError(
                f"Unknown source: {source_id}"
            )

        baseline = not bool(state["initialized"])

        summary = {
            "source_id": source_id,
            "baseline": baseline,
            "inserted": 0,
            "updated": 0,
            "unchanged": 0,
            "notifications": 0,
        }

        for item in items:

            if item.source_id != source_id:

                raise ValueError(
                    "Polling batch contains a "
                    "different source."
                )

            result = _save_social_item(
                conn,
                item,
                notify=not baseline,
            )

            summary[result["action"]] += 1

            summary["notifications"] += len(
                result["events"]
            )

        conn.execute(
            """
            UPDATE monitor_state SET

                initialized = 1,

                last_success_at = ?,

                last_cursor = COALESCE(
                    ?,
                    last_cursor
                ),

                consecutive_failures = 0,

                last_error = NULL, retry_not_before = NULL

            WHERE source_id = ?
            """,
            (
                utc_now(),
                cursor,
                source_id,
            ),
        )

        return summary


# ========================================
# Feed queries
# ========================================

def get_social_feed(
    platform: Optional[str] = None,
    source_id: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    q: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    event_type: Optional[str] = None,
) -> list[dict]:

    limit = min(max(limit, 1), 200)

    offset = max(offset, 0)

    sql = """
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
            updated_at,
            live_status,
            scheduled_at,
            started_at,
            ended_at,
            language,
            revision, media_json, references_json, metadata_json
        FROM social_items
        WHERE 1 = 1
    """

    params = []

    if platform:

        sql += " AND platform = ?"

        params.append(platform)

    if source_id:

        sql += " AND source_id = ?"

        params.append(source_id)

    if q and q.strip():
        sql += " AND (instr(lower(title),lower(?))>0 OR instr(lower(content),lower(?))>0 OR instr(lower(author),lower(?))>0)"
        params.extend([q.strip()] * 3)
    if date_from:
        sql += " AND date(COALESCE(published_at,first_seen_at)) >= date(?)"
        params.append(date_from)
    if date_to:
        sql += " AND date(COALESCE(published_at,first_seen_at)) <= date(?)"
        params.append(date_to)
    if event_type:
        sql += """ AND (EXISTS (SELECT 1 FROM notifications n WHERE n.item_id=social_items.id AND n.event_type=?)
        OR EXISTS (SELECT 1 FROM social_event_sources es JOIN social_events e ON e.id=es.event_id WHERE es.item_id=social_items.id AND e.event_type=? AND e.status='extracted'))"""
        params.extend([event_type,event_type])

    sql += """
        ORDER BY

            COALESCE(
                published_at,
                first_seen_at
            ) DESC,

            id DESC

        LIMIT ? OFFSET ?
    """

    params.extend([limit, offset])

    with database_connection() as conn:

        rows = conn.execute(
            sql,
            params,
        ).fetchall()

        result = []
        for row in rows:
            item = dict(row)
            for key in ("media", "references", "metadata"):
                item[key] = json.loads(item.pop(key + "_json"))
            result.append(item)
        return result


# ========================================
# Notification queries
# ========================================

def get_notifications(
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:

    limit = min(max(limit, 1), 200)

    sql = """
        SELECT

            n.*,

            s.platform,

            s.author,

            s.title,

            s.url,

            s.thumbnail_url

        FROM notifications n

        JOIN social_items s
            ON s.id = n.item_id
    """

    if unread_only:

        sql += " WHERE n.is_read = 0"

    sql += """
        ORDER BY n.created_at DESC, n.id DESC

        LIMIT ? OFFSET ?
    """

    with database_connection() as conn:

        rows = conn.execute(
            sql,
            (
                limit,
                max(offset, 0),
            ),
        ).fetchall()

        return [dict(row) for row in rows]


def get_unread_count() -> int:

    with database_connection() as conn:

        row = conn.execute(
            """
            SELECT COUNT(*) AS count

            FROM notifications

            WHERE is_read = 0
            """
        ).fetchone()

        return row["count"]


def mark_notification_read(
    notification_id: int,
    is_read: bool = True,
) -> bool:

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE notifications

            SET is_read = ?,

                read_at = ?

            WHERE id = ?
            """,
            (
                int(is_read),
                utc_now() if is_read else None,
                notification_id,
            ),
        )

        return cursor.rowcount > 0


def mark_all_notifications_read() -> int:

    with database_connection() as conn:

        cursor = conn.execute(
            """
            UPDATE notifications

            SET is_read = 1,

                read_at = ?

            WHERE is_read = 0
            """,
            (utc_now(),),
        )

        return cursor.rowcount


# ========================================
# Database diagnostics
# ========================================

def get_database_stats() -> dict:

    tables = [

        "sources",

        "social_items",

        "notifications",

        "monitor_state",

        "knowledge_candidates",
    ]

    result = {}

    with database_connection() as conn:

        for table in tables:

            row = conn.execute(
                f"SELECT COUNT(*) AS count FROM {table}"
            ).fetchone()

            result[table] = row["count"]

    return result
