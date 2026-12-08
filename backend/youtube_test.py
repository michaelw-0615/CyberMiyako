import os
from pathlib import Path

import httpx
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

API_KEY = os.getenv("YOUTUBE_API_KEY")

BASE_URL = "https://www.googleapis.com/youtube/v3"

CHANNEL_HANDLE = "@miyako_yumemita"


def youtube_request(endpoint, params):
    if not API_KEY:
        raise RuntimeError(
            "YOUTUBE_API_KEY is missing in backend/.env"
        )

    params = {
        **params,
        "key": API_KEY,
    }

    response = httpx.get(
        f"{BASE_URL}/{endpoint}",
        params=params,
        timeout=20.0,
    )

    if response.is_error:
        raise RuntimeError(
            f"YouTube API returned HTTP "
            f"{response.status_code}. "
            "Check API key, permissions and quota."
        )

    return response.json()


def get_channel_info(handle):
    data = youtube_request(
        "channels",
        {
            "part": "snippet,contentDetails",
            "forHandle": handle,
        },
    )

    items = data.get("items", [])

    if not items:
        raise RuntimeError(
            f"Channel not found: {handle}"
        )

    channel = items[0]

    return {
        "id": channel["id"],
        "title": channel["snippet"]["title"],
        "uploads_playlist": (
            channel["contentDetails"]
            ["relatedPlaylists"]["uploads"]
        ),
    }


def get_recent_videos(playlist_id):
    data = youtube_request(
        "playlistItems",
        {
            "part": "contentDetails",
            "playlistId": playlist_id,
            "maxResults": 10,
        },
    )

    return [
        item["contentDetails"]["videoId"]
        for item in data.get("items", [])
    ]


def get_upcoming_streams(channel_id):
    data = youtube_request(
        "search",
        {
            "part": "id",
            "channelId": channel_id,
            "type": "video",
            "eventType": "upcoming",
            "maxResults": 10,
        },
    )

    return [
        item["id"]["videoId"]
        for item in data.get("items", [])
    ]


def get_video_details(video_ids):
    if not video_ids:
        return []

    data = youtube_request(
        "videos",
        {
            "part": "snippet,liveStreamingDetails",
            "id": ",".join(video_ids),
        },
    )

    return data.get("items", [])


def main():
    channel = get_channel_info(CHANNEL_HANDLE)

    print("\n=== Channel ===")
    print("Name:", channel["title"])
    print("ID:", channel["id"])

    recent_ids = get_recent_videos(
        channel["uploads_playlist"]
    )

    upcoming_ids = get_upcoming_streams(
        channel["id"]
    )

    video_ids = list(
        dict.fromkeys(recent_ids + upcoming_ids)
    )

    videos = get_video_details(video_ids)

    for video in videos:
        snippet = video["snippet"]
        live = video.get(
            "liveStreamingDetails", {}
        )

        print("\n" + "-" * 50)

        print("Title:", snippet["title"])

        print(
            "Published:",
            snippet.get("publishedAt")
        )

        print(
            "Status:",
            snippet.get("liveBroadcastContent")
        )

        if live:
            print(
                "Scheduled:",
                live.get("scheduledStartTime")
            )

            print(
                "Started:",
                live.get("actualStartTime")
            )

            print(
                "Ended:",
                live.get("actualEndTime")
            )

        print(
            "URL:",
            "https://www.youtube.com/watch?v="
            + video["id"]
        )


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print("Error:", exc)
    except httpx.RequestError:
        print("Error: YouTube network request failed.")