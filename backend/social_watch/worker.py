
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
    timezone,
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
    XPermissionError,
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

def is_poll_due(
    source: dict,
) -> bool:

    state = get_monitor_state(
        source["id"]
    )

    if not state:

        return True

    last_attempt = parse_time(
        state.get(
            "last_attempt_at"
        )
    )

    if last_attempt is None:

        return True

    interval = (

        source["poll_interval_minutes"]
        * 60

    )

    failures = state.get(
        "consecutive_failures",
        0,
    )

    retry_interval = min(

        3600,

        60 * (
            2 ** min(
                failures,
                6,
            )
        ),

    )

    if failures:

        interval = max(

            interval,

            retry_interval,

        )

    # Use longer retry intervals for
    # X authentication and rate-limit errors.

    if source["platform"] == "x":

        last_error = state.get(
            "last_error",
            "",
        )

        if last_error == "XRateLimitError":

            interval = max(

                interval,

                X_RATE_LIMIT_RETRY_SECONDS,

            )

        elif last_error in {

            "XAuthenticationError",

            "XPermissionError",

        }:

            interval = max(

                interval,

                X_AUTH_ERROR_RETRY_SECONDS,

            )

    elapsed = (

        datetime.now(timezone.utc)

        - last_attempt

    ).total_seconds()

    return elapsed >= interval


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

        mark_poll_failure(

            source_id,

            error_name,

        )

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

    parser = argparse.ArgumentParser(

        description=(
            "CyberMiyako Social Watch Worker"
        ),

    )

    parser.add_argument(

        "--once",

        action="store_true",

        help=(
            "Perform a single monitoring cycle."
        ),

    )

    parser.add_argument(

        "--platform",

        choices=[

            "all",

            "youtube",

            "x",

        ],

        default="all",

        help=(
            "Select the platform to monitor."
        ),

    )

    args = parser.parse_args()

    if not SOCIAL_WATCH_ENABLED:

        logger.info(
            "Social Watch is disabled."
        )

        return 0

    initialize_database()

    source_count = sync_sources_from_json()

    logger.info(

        "Social Watch Worker started | "
        "configured_sources=%s | platform=%s",

        source_count,

        args.platform,

    )

    while True:

        sources = get_sources(
            enabled_only=True
        )

        active_sources = [

            source

            for source in sources

            if source["platform"]
            in SUPPORTED_WORKER_PLATFORMS

            and (

                args.platform == "all"

                or source["platform"]
                == args.platform

            )

        ]

        if not active_sources:

            logger.warning(
                "No enabled sources available."
            )

            if args.once:

                return 0

            time.sleep(
                CHECK_INTERVAL_SECONDS
            )

            continue

        failures = 0

        x_platform_limited = False

        for source in active_sources:

            # Avoid sending additional X requests
            # in the same cycle after rate limiting.

            if source["platform"] == "x":

                if x_platform_limited:

                    continue

                if not args.once:

                    # All X sources share one token.
                    # Respect recent platform rate limits.

                    limited = False

                    now = datetime.now(timezone.utc)

                    for x_source in active_sources:

                        if x_source["platform"] != "x":

                            continue

                        x_state = get_monitor_state(
                            x_source["id"]
                        ) or {}

                        if x_state.get(
                            "last_error"
                        ) != "XRateLimitError":

                            continue

                        attempted_at = parse_time(
                            x_state.get(
                                "last_attempt_at"
                            )
                        )

                        if attempted_at is None:

                            continue

                        elapsed = (
                            now - attempted_at
                        ).total_seconds()

                        if elapsed < X_RATE_LIMIT_RETRY_SECONDS:

                            limited = True

                            break

                    if limited:

                        continue

            if not (

                args.once

                or is_poll_due(source)

            ):

                continue

            try:

                summary = poll_source(

                    source,

                    force=args.once,

                )

                if summary is None:

                    failures += 1

                    state = get_monitor_state(
                        source["id"]
                    ) or {}

                    if (

                        source["platform"] == "x"

                        and state.get("last_error")
                        == "XRateLimitError"

                    ):

                        x_platform_limited = True

            except XRateLimitError:

                failures += 1

                x_platform_limited = True

            except Exception:

                failures += 1

        if args.once:

            logger.info(

                "Monitoring cycle completed | "
                "failures=%s",

                failures,

            )

            return 1 if failures else 0

        time.sleep(
            CHECK_INTERVAL_SECONDS
        )


# ========================================
# Entry point
# ========================================

if __name__ == "__main__":

    try:

        raise SystemExit(
            main()
        )

    except KeyboardInterrupt:

        logger.info(
            "Social Watch Worker stopped."
        )
