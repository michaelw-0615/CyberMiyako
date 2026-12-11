
"""
CyberMiyako - Social Watch Worker

Usage:

    python -m social_watch.worker

    python -m social_watch.worker --once

    python -m social_watch.worker --once --platform x

    python -m social_watch.worker --once --platform youtube
"""

import argparse
import logging
import time

from datetime import (
    datetime,
    timezone, timedelta,
)

from .config import (
    SOCIAL_WATCH_ENABLED,
)

from .database import (
    initialize_database,
    sync_sources_from_json,
    get_sources,
    get_monitor_state,
    mark_poll_attempt,
    mark_poll_failure,
    save_poll_result,
)

from .youtube import poll_youtube

from .x import (
    poll_x,
    XAPIError,
    XRateLimitError,
    XAuthenticationError,
    XPermissionError, XCreditsError,
)


# ========================================
# Logging
# ========================================

logging.basicConfig(

    level=logging.INFO,

    format=(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(message)s"
    ),

)

logger = logging.getLogger(
    "social_watch"
)


# ========================================
# Worker configuration
# ========================================

CHECK_INTERVAL_SECONDS = 30

DISCOVERY_INTERVAL_SECONDS = 7200

X_RATE_LIMIT_RETRY_SECONDS = 3600

X_AUTH_ERROR_RETRY_SECONDS = 3600

SUPPORTED_WORKER_PLATFORMS = {
    "youtube",
    "x",
}


# ========================================
# Time utilities
# ========================================

def parse_time(value):

    if not value:

        return None

    parsed = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if parsed.tzinfo is None:

        parsed = parsed.replace(
            tzinfo=timezone.utc
        )

    return parsed


# ========================================
# Poll scheduling
# ========================================

def is_poll_due(source):
    state = get_monitor_state(source["id"]) or {}
    last = parse_time(state.get("last_attempt_at"))
    if last is None:
        return True
    failures = state.get("consecutive_failures", 0)
    interval = source["poll_interval_minutes"] * 60
    if failures:
        interval = min(3600, 300 * 2 ** min(failures - 1, 4))
        if state.get("last_error") == "XPaginationError":
            interval = 3600
    return (datetime.now(timezone.utc) - last).total_seconds() >= interval

def retry_blocked(state):
    deadline = parse_time(state.get("retry_not_before"))
    if not deadline and state.get("last_error") in SHARED_ERRORS | {"XPermissionError"}:
        last = parse_time(state.get("last_attempt_at"))
        if last:
            deadline = last + timedelta(hours=1)
    return bool(deadline and datetime.now(timezone.utc) < deadline)

SHARED_ERRORS = {"XRateLimitError", "XAuthenticationError", "XCreditsError"}

# ========================================
# YouTube polling
# ========================================

def collect_youtube(
    source: dict,
    state: dict,
    force: bool = False,
):

    # YouTube uses its cursor to store
    # the last upcoming-stream search time.

    last_discovery = parse_time(
        state.get("last_cursor")
    )

    discover_upcoming = (

        force

        or last_discovery is None

        or (

            datetime.now(timezone.utc)

            - last_discovery

        ).total_seconds()

        >= DISCOVERY_INTERVAL_SECONDS

    )

    items = poll_youtube(

        source,

        discover_upcoming=discover_upcoming,

    )

    cursor = None

    if discover_upcoming:

        cursor = datetime.now(
            timezone.utc
        ).isoformat()

    return items, cursor


# ========================================
# X polling
# ========================================

def collect_x(
    source: dict,
    state: dict,
):

    # X uses its cursor to store
    # the last successfully imported Post ID.

    previous_cursor = state.get(
        "last_cursor"
    )

    items, cursor = poll_x(

        source,

        cursor=previous_cursor,

    )

    return items, cursor


# ========================================
# Unified source polling
# ========================================

def poll_source(
    source: dict,
    force: bool = False,
):

    source_id = source["id"]

    platform = source["platform"]

    if platform not in SUPPORTED_WORKER_PLATFORMS:

        logger.warning(

            "%s | Unsupported worker platform: %s",

            source_id,

            platform,

        )

        return None

    state = get_monitor_state(
        source_id
    ) or {}

    mark_poll_attempt(
        source_id
    )

    logger.info(

        "%s | Poll started | platform=%s",

        source_id,

        platform,

    )

    try:

        if platform == "youtube":

            items, cursor = collect_youtube(

                source,

                state,

                force=force,

            )

        elif platform == "x":

            items, cursor = collect_x(

                source,

                state,

            )

        else:

            return None

        # Reuse the existing database transaction.
        # Items, notifications and cursor are saved
        # together after successful collection.

        summary = save_poll_result(

            source_id,

            items,

            cursor=cursor,

        )

        logger.info(

            "%s | baseline=%s | "
            "inserted=%s | updated=%s | "
            "unchanged=%s | notifications=%s",

            source_id,

            summary["baseline"],

            summary["inserted"],

            summary["updated"],

            summary["unchanged"],

            summary["notifications"],

        )

        return summary

    except Exception as exc:

        error_name = type(
            exc
        ).__name__

        delay = None
        if isinstance(exc, XRateLimitError):
            delay = exc.retry_after
        elif isinstance(exc, (XAuthenticationError, XCreditsError, XPermissionError)):
            delay = 21600
        deadline = (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat() if delay else None
        mark_poll_failure(source_id, error_name, deadline)

        # Keep authentication credentials and
        # request URLs out of logs.

        if isinstance(exc, XAPIError):

            logger.error(

                "%s | Monitoring failed: %s | %s",

                source_id,

                error_name,

                str(exc),

            )

        else:

            logger.error(

                "%s | Monitoring failed: %s",

                source_id,

                error_name,

            )

        if force:

            raise

        return None


# ========================================
# Main worker
# ========================================

def main():
    from filelock import Timeout
    from .worker_runtime import worker_lock, write_heartbeat
    from .event_extractor import process_pending_events

    parser = argparse.ArgumentParser(description="CyberMiyako Social Watch Worker")
    parser.add_argument("--once", action="store_true", help="Run one due-source cycle.")
    parser.add_argument("--force", action="store_true", help="Ignore normal polling interval.")
    parser.add_argument("--platform", choices=["all", "x", "youtube"], default="all")
    parser.add_argument("--source", action="append", help="Select a source ID (repeatable).")
    args = parser.parse_args()
    if args.force and not args.once:
        parser.error("--force requires --once.")
    if not SOCIAL_WATCH_ENABLED:
        logger.info("Social Watch is disabled.")
        return 0
    try:
        with worker_lock():
            initialize_database()
            sync_sources_from_json()
            all_sources = get_sources(enabled_only=True)
            if args.source and not set(args.source) <= {s["id"] for s in all_sources if s["platform"] in SUPPORTED_WORKER_PLATFORMS and args.platform in ("all", s["platform"])}:
                parser.error("Unknown, disabled, or incompatible source.")
            write_heartbeat("running")
            try:
                while True:
                    failures = skipped = 0
                    write_heartbeat("running")
                    sources = get_sources()
                    for source in sources:
                        if not source["enabled"] or source["platform"] not in SUPPORTED_WORKER_PLATFORMS or args.platform not in ("all", source["platform"]) or (args.source and source["id"] not in args.source):
                            continue
                        if not (args.force or is_poll_due(source)):
                            continue
                        blocked = retry_blocked(get_monitor_state(source["id"]) or {})
                        if source["platform"] == "x":
                            blocked = blocked or any(
                                state.get("last_error") in SHARED_ERRORS and retry_blocked(state)
                                for other in sources if other["platform"] == "x"
                                for state in [get_monitor_state(other["id"]) or {}]
                            )
                        if blocked:
                            skipped += 1
                            continue
                        write_heartbeat("polling")
                        try:
                            if poll_source(source, force=args.force) is None:
                                failures += 1
                        except Exception:
                            failures += 1
                        finally:
                            write_heartbeat("running")
                    try:
                        result = process_pending_events()
                        if result["processed"]:
                            logger.info("Event extraction completed | %s", result)
                    except Exception as exc:
                        failures += 1
                        logger.error("Event extraction failed: %s", type(exc).__name__)
                    if args.once:
                        logger.info("Monitoring cycle completed | failures=%s | deferred=%s", failures, skipped)
                        return 1 if failures or skipped else 0
                    time.sleep(CHECK_INTERVAL_SECONDS)
            finally:
                write_heartbeat("stopped")
    except Timeout:
        logger.error("Another Social Watch Worker is already running.")
        return 2
    except KeyboardInterrupt:
        logger.info("Social Watch Worker stopped.")
        return 0

if __name__ == "__main__":
    raise SystemExit(main())
