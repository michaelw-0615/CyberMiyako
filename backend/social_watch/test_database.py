
"""
CyberMiyako - Social Watch Database Tests

Run from backend/:

    python -m social_watch.test_database
"""

import json

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from . import database as db

from .models import SocialItem


def run_tests():

    original_db_path = db.SOCIAL_DB_PATH

    original_sources_path = (
        db.SOCIAL_SOURCES_PATH
    )

    try:

        with TemporaryDirectory() as temp_dir:

            temp_path = Path(temp_dir)

            db.SOCIAL_DB_PATH = (
                temp_path / "test_social.sqlite"
            )

            db.SOCIAL_SOURCES_PATH = (
                temp_path / "sources.json"
            )

            test_source = {
                "version": 1,
                "sources": [
                    {
                        "id": "demo_youtube",
                        "platform": "youtube",
                        "name": "Demo Channel",
                        "handle": "@demo_channel",
                        "enabled": True,
                        "poll_interval_minutes": 15,
                        "event_types": [
                            "new_video",
                            "scheduled_stream",
                            "schedule_changed",
                            "stream_started",
                            "stream_ended",
                        ],
                    }
                ],
            }

            db.SOCIAL_SOURCES_PATH.write_text(
                json.dumps(test_source),
                encoding="utf-8",
            )

            # ================================
            # Test 1: Initialize database
            # ================================

            db.initialize_database()

            db.sync_sources_from_json()

            assert db.SOCIAL_DB_PATH.exists()

            stats = db.get_database_stats()

            assert stats["sources"] == 1

            assert stats["monitor_state"] == 1

            print("[PASS] Database initialization")

            # ================================
            # Test 2: First monitoring baseline
            # ================================

            item = SocialItem(
                source_id="demo_youtube",
                platform="youtube",
                external_id="demo_video_001",
                author="Demo Channel",
                title="Demo Upcoming Stream",
                content="Test content only.",
                url="https://example.com/demo",
                published_at=(
                    "2026-12-07T10:00:00+00:00"
                ),
                live_status="upcoming",
                scheduled_at=(
                    "2026-12-08T12:00:00+00:00"
                ),
            )

            baseline = db.save_poll_result(
                "demo_youtube",
                [item],
            )

            assert baseline["baseline"] is True

            assert baseline["inserted"] == 1

            assert baseline["notifications"] == 0

            assert db.get_unread_count() == 0

            print("[PASS] First monitoring baseline")

            # ================================
            # Test 3: Duplicate content
            # ================================

            result = db.save_poll_result(
                "demo_youtube",
                [item],
            )

            assert result["unchanged"] == 1

            assert result["inserted"] == 0

            assert result["notifications"] == 0

            assert (
                db.get_database_stats()["social_items"]
                == 1
            )

            print("[PASS] Duplicate prevention")

            # ================================
            # Test 4: Schedule change
            # ================================

            updated_item = replace(
                item,
                scheduled_at=(
                    "2026-12-08T14:00:00+00:00"
                ),
            )

            result = db.save_poll_result(
                "demo_youtube",
                [updated_item],
            )

            assert result["updated"] == 1

            assert result["notifications"] == 1

            assert db.get_unread_count() == 1

            notifications = db.get_notifications()

            assert (
                notifications[0]["event_type"]
                == "schedule_changed"
            )

            print("[PASS] Schedule change detection")

            # ================================
            # Test 5: Stream starts
            # ================================

            live_item = replace(
                updated_item,
                live_status="live",
                started_at=(
                    "2026-12-08T14:00:00+00:00"
                ),
            )

            result = db.save_poll_result(
                "demo_youtube",
                [live_item],
            )

            assert result["updated"] == 1

            assert result["notifications"] == 1

            assert db.get_unread_count() == 2

            print("[PASS] Stream state detection")

            # ================================
            # Test 6: Mark notification read
            # ================================

            notifications = db.get_notifications(
                unread_only=True
            )

            notification_id = notifications[0]["id"]

            assert db.mark_notification_read(
                notification_id
            )

            assert db.get_unread_count() == 1

            print("[PASS] Notification read status")

            # ================================
            # Test 7: Mark all as read
            # ================================

            db.mark_all_notifications_read()

            assert db.get_unread_count() == 0

            print("[PASS] Mark all notifications read")

            # ================================
            # Test 8: Monitor failure state
            # ================================

            db.mark_poll_attempt("demo_youtube")

            db.mark_poll_failure(
                "demo_youtube",
                "Simulated API connection failure",
            )

            state = db.get_monitor_state(
                "demo_youtube"
            )

            assert state["consecutive_failures"] == 1

            assert state["last_error"] is not None

            print("[PASS] Failure tracking")

            # ================================
            # Test 9: Recovery state
            # ================================

            db.save_poll_result(
                "demo_youtube",
                [live_item],
            )

            state = db.get_monitor_state(
                "demo_youtube"
            )

            assert state["consecutive_failures"] == 0

            assert state["last_error"] is None

            print("[PASS] Recovery tracking")

            # ================================
            # Test 10: Database reinitialization
            # ================================

            db.initialize_database()

            db.sync_sources_from_json()

            stats = db.get_database_stats()

            assert stats["sources"] == 1

            assert stats["social_items"] == 1

            assert stats["notifications"] == 2

            print("[PASS] Safe reinitialization")

            print("\nFinal test database statistics:")

            for table, count in stats.items():

                print(f"{table:<24} {count}")

            print("\nAll database tests passed.")

    finally:

        db.SOCIAL_DB_PATH = original_db_path

        db.SOCIAL_SOURCES_PATH = (
            original_sources_path
        )


if __name__ == "__main__":

    run_tests()
