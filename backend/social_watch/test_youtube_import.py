
"""
CyberMiyako - YouTube Database Import Test

Import recent public video metadata into
the Social Watch database.

Run from backend/:

    python -m social_watch.test_youtube_import
"""

from datetime import datetime, timezone

from youtube_test import (
    get_channel_info,
    get_recent_videos,
    get_upcoming_streams,
    get_video_details,
)

from .models import SocialItem

from .database import (
    initialize_database,
    sync_sources_from_json,
    set_platform_account_id,
    save_poll_result,
    get_database_stats,
    mark_poll_attempt,
    mark_poll_failure,
)


SOURCE_ID = "miyako_youtube"

CHANNEL_HANDLE = "@miyako_yumemita"


def normalize_timestamp(value):

    if not value:
        return None

    timestamp = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    return timestamp.astimezone(
        timezone.utc
    ).isoformat(
        timespec="seconds"
    )


def normalize_video(video):

    snippet = video.get("snippet", {})

    live = video.get(
        "liveStreamingDetails",
        {},
    )

    status = snippet.get(
        "liveBroadcastContent",
        "unknown",
    )

    if live.get("actualEndTime"):

        live_status = "ended"

    elif live.get("actualStartTime"):

        live_status = "live"

    elif status == "upcoming":

        live_status = "upcoming"

    elif status == "live":

        live_status = "live"

    elif live.get("scheduledStartTime"):

        live_status = "unknown"

    elif status == "none":

        live_status = "none"

    else:

        live_status = "unknown"

    thumbnails = snippet.get(
        "thumbnails",
        {},
    )

    thumbnail = (

        thumbnails.get("high")

        or thumbnails.get("medium")

        or thumbnails.get("default")

        or {}
    )

    return SocialItem(

        source_id=SOURCE_ID,

        platform="youtube",

        external_id=video["id"],

        author=snippet.get(
            "channelTitle",
            "Miyako",
        ),

        title=snippet.get(
            "title",
            "",
        ),

        content=snippet.get(
            "description",
            "",
        ),

        url=(
            "https://www.youtube.com/watch?v="
            + video["id"]
        ),

        thumbnail_url=thumbnail.get(
            "url",
            "",
        ),

        published_at=normalize_timestamp(
            snippet.get("publishedAt")
        ),

        live_status=live_status,

        scheduled_at=normalize_timestamp(
            live.get("scheduledStartTime")
        ),

        started_at=normalize_timestamp(
            live.get("actualStartTime")
        ),

        ended_at=normalize_timestamp(
            live.get("actualEndTime")
        ),

        language=snippet.get(

            "defaultLanguage",

            snippet.get("defaultAudioLanguage"),
        ),
    )


def main():

    initialize_database()

    sync_sources_from_json()

    mark_poll_attempt(SOURCE_ID)

    try:

        channel = get_channel_info(
            CHANNEL_HANDLE
        )

        print("Channel:", channel["title"])

        print("Channel ID:", channel["id"])

        set_platform_account_id(
            SOURCE_ID,
            channel["id"],
        )

        recent_ids = get_recent_videos(
            channel["uploads_playlist"]
        )

        upcoming_ids = get_upcoming_streams(
            channel["id"]
        )

        video_ids = list(
            dict.fromkeys(
                recent_ids + upcoming_ids
            )
        )

        videos = get_video_details(
            video_ids
        )

        returned_ids = {
            video["id"]
            for video in videos
        }

        if set(video_ids) - returned_ids:

            raise RuntimeError(
                "Some requested videos could not "
                "be retrieved. Import aborted."
            )

        items = [

            normalize_video(video)

            for video in videos
        ]

        summary = save_poll_result(
            SOURCE_ID,
            items,
        )

        print("\nImport summary:")

        for key, value in summary.items():

            print(f"{key}: {value}")

        print("\nDatabase statistics:")

        for table, count in (
            get_database_stats().items()
        ):

            print(f"{table}: {count}")

    except Exception as exc:

        # Store a safe error category rather than
        # exception text that might contain API keys.

        error_name = type(exc).__name__

        mark_poll_failure(
            SOURCE_ID,
            error_name,
        )

        print(
            "YouTube import failed:",
            error_name,
        )

        raise SystemExit(1)


if __name__ == "__main__":

    main()
