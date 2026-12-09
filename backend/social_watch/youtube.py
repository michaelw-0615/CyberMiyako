"""
CyberMiyako - YouTube Adapter
"""

from dataclasses import replace

from youtube_test import (
    get_channel_info,
    get_recent_videos,
    get_upcoming_streams,
    get_video_details,
)

from .test_youtube_import import normalize_video

from .database import (
    database_connection,
    set_platform_account_id,
)


def get_tracked_stream_ids(source_id: str) -> list[str]:
    """
    Return previously discovered upcoming
    and active livestream video IDs.
    """

    with database_connection() as conn:
        rows = conn.execute(
            """
            SELECT external_id
            FROM social_items
            WHERE source_id = ?
              AND live_status IN ('upcoming', 'live')
            """,
            (source_id,),
        ).fetchall()

        return [row["external_id"] for row in rows]


def poll_youtube(
    source: dict,
    discover_upcoming: bool = True,
) -> list:

    source_id = source["id"]
    handle = source["handle"]

    channel = get_channel_info(handle)

    known_channel_id = source.get("platform_account_id")

    if (
        known_channel_id
        and known_channel_id != channel["id"]
    ):
        raise RuntimeError("Channel identity changed.")

    set_platform_account_id(
        source_id,
        channel["id"],
    )

    recent_ids = get_recent_videos(
        channel["uploads_playlist"]
    )

    tracked_ids = get_tracked_stream_ids(
        source_id
    )

    upcoming_ids = []

    if discover_upcoming:
        upcoming_ids = get_upcoming_streams(
            channel["id"]
        )

    video_ids = list(
        dict.fromkeys(
            recent_ids
            + tracked_ids
            + upcoming_ids
        )
    )

    videos = []

    # Query no more than 50 video IDs per request.
    for index in range(0, len(video_ids), 50):
        batch_ids = video_ids[index:index + 50]

        videos.extend(
            get_video_details(batch_ids)
        )

    items = []

    for video in videos:

        snippet = video.get("snippet", {})

        if snippet.get("channelId") != channel["id"]:
            continue

        item = normalize_video(video)

        item = replace(
            item,
            source_id=source_id,
        )

        items.append(item)

    return items