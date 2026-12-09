"""
CyberMiyako - Social Watch Worker

Usage:
    python -m social_watch.worker
    python -m social_watch.worker --once
"""

import argparse
import logging
import time

from datetime import datetime, timezone

from .config import SOCIAL_WATCH_ENABLED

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


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

logger = logging.getLogger("social_watch")

CHECK_INTERVAL_SECONDS = 30

DISCOVERY_INTERVAL_SECONDS = 7200


def parse_time(value):

    if not value:
        return None

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def is_poll_due(source: dict) -> bool:

    state = get_monitor_state(
        source["id"]
    )

    if not state:
        return True

    last_attempt = parse_time(
        state.get("last_attempt_at")
    )

    if last_attempt is None:
        return True

    interval = (
        source["poll_interval_minutes"] * 60
    )

    failures = state.get(
        "consecutive_failures",
        0,
    )

    # Increase waiting time following failures.
    retry_interval = min(
        3600,
        60 * (2 ** min(failures, 6)),
    )

    if failures:
        interval = max(
            interval,
            retry_interval,
        )

    elapsed = (
        datetime.now(timezone.utc)
        - last_attempt
    ).total_seconds()

    return elapsed >= interval


def poll_source(
    source: dict,
    force: bool = False,
):

    source_id = source["id"]

    if source["platform"] != "youtube":
        return

    state = get_monitor_state(source_id) or {}

    # In Phase 2B, the YouTube cursor is used
    # to persist the last upcoming-stream search.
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

    mark_poll_attempt(source_id)

    try:

        items = poll_youtube(
            source,
            discover_upcoming=discover_upcoming,
        )

        cursor = None

        if discover_upcoming:
            cursor = datetime.now(
                timezone.utc
            ).isoformat()

        summary = save_poll_result(
            source_id,
            items,
            cursor=cursor,
        )

        logger.info(
            "%s | inserted=%s | updated=%s "
            "| unchanged=%s | notifications=%s",
            source_id,
            summary["inserted"],
            summary["updated"],
            summary["unchanged"],
            summary["notifications"],
        )

    except Exception as exc:

        # Avoid logging credentials in exception URLs.
        error_name = type(exc).__name__

        mark_poll_failure(
            source_id,
            error_name,
        )

        logger.error(
            "%s | Monitoring failed: %s",
            source_id,
            error_name,
        )

        if force:
            raise


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--once",
        action="store_true",
        help="Perform a single monitoring cycle.",
    )

    args = parser.parse_args()

    if not SOCIAL_WATCH_ENABLED:

        logger.info("Social Watch is disabled.")

        return

    initialize_database()

    sync_sources_from_json()

    logger.info("Social Watch Worker started.")

    while True:

        sources = get_sources(
            enabled_only=True
        )

        for source in sources:

            if args.once or is_poll_due(source):

                poll_source(
                    source,
                    force=args.once,
                )

        if args.once:
            break

        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:

        logger.info(
            "Social Watch Worker stopped."
        )