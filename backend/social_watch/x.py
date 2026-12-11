
"""
CyberMiyako - X API Adapter

Retrieves public posts from configured X accounts
and normalizes them into SocialItem objects.
"""

import re
import json
import time
from email.utils import parsedate_to_datetime

import requests

from .config import (
    X_BEARER_TOKEN,
    X_INITIAL_FETCH_LIMIT, X_INCREMENTAL_FETCH_LIMIT, X_MAX_PAGES_PER_POLL,
    SOCIAL_HTTP_TIMEOUT_SECONDS,
)

from .database import (
    set_platform_account_id,
)

from .models import SocialItem


# ========================================
# API configuration
# ========================================

X_API_BASE_URL = "https://api.x.com/2"

INITIAL_FETCH_LIMIT = X_INITIAL_FETCH_LIMIT

INCREMENTAL_FETCH_LIMIT = X_INCREMENTAL_FETCH_LIMIT

MAX_PAGES_PER_POLL = X_MAX_PAGES_PER_POLL


# ========================================
# API exceptions
# ========================================

class XAPIError(RuntimeError):
    pass


class XAuthenticationError(XAPIError):
    pass


class XPermissionError(XAPIError):
    pass


class XRateLimitError(XAPIError):
    def __init__(self, message, retry_after=3600):
        super().__init__(message)
        self.retry_after = retry_after

class XCreditsError(XAPIError):
    pass

def get_retry_delay(headers):
    delays = []
    for key in ("Retry-After", "x-rate-limit-reset"):
        value = headers.get(key)
        if not value:
            continue
        try:
            number = int(value)
            delays.append(number if key == "Retry-After" else number - time.time())
        except ValueError:
            try:
                delays.append(parsedate_to_datetime(value).timestamp() - time.time())
            except (ValueError, TypeError, OverflowError):
                pass
    return max(60, int(max(delays, default=3600)) + 5)



class XPaginationError(XAPIError):
    pass


# ========================================
# HTTP requests
# ========================================

def x_api_get(
    endpoint: str,
    params: dict | None = None,
) -> dict:

    if not X_BEARER_TOKEN.strip():

        raise XAuthenticationError(
            "X_BEARER_TOKEN is not configured."
        )

    headers = {
        "Authorization":
            f"Bearer {X_BEARER_TOKEN}",

        "Accept":
            "application/json",

        "User-Agent":
            "CyberMiyako-SocialWatch/1.0",
    }

    try:

        response = requests.get(

            X_API_BASE_URL + endpoint,

            headers=headers,

            params=params,

            timeout=(
                5,
                SOCIAL_HTTP_TIMEOUT_SECONDS,
            ),

        )

    except requests.RequestException as exc:

        raise XAPIError(
            "X API network request failed."
        ) from None

    if response.status_code == 401:

        raise XAuthenticationError(
            "X API authentication failed."
        )

    if response.status_code == 403:

        raise XPermissionError(
            "X API access is forbidden."
        )

    if response.status_code == 402:
        raise XCreditsError("X API billing access unavailable.")

    if response.status_code == 429:

        raise XRateLimitError(
            "X API rate limit reached.", retry_after=get_retry_delay(response.headers)
        )

    if response.status_code != 200:

        raise XAPIError(

            f"X API request failed: "
            f"HTTP {response.status_code}"

        )

    try:

        result = response.json()

    except ValueError:

        raise XAPIError(
            "X API returned invalid JSON."
        ) from None

    if not isinstance(result, dict):

        raise XAPIError(
            "Unexpected X API response format."
        )

    if result.get("errors"):

        raise XAPIError(
            "X API returned a partial or failed response."
        )

    return result


# ========================================
# Username validation
# ========================================

def normalize_handle(handle: str) -> str:

    username = handle.strip().lstrip("@")

    if not re.fullmatch(
        r"[A-Za-z0-9_]{1,15}",
        username,
    ):

        raise ValueError(
            "Invalid X account handle."
        )

    return username


# ========================================
# Account lookup
# ========================================

def get_user_info(handle: str) -> dict:

    username = normalize_handle(handle)

    result = x_api_get(

        f"/users/by/username/{username}",

        params={

            "user.fields":
                "id,name,username,protected",

        },

    )

    user = result.get("data")

    if not user:

        raise XAPIError(
            "X account was not found."
        )

    if user.get("protected"):

        raise XPermissionError(
            "Protected X accounts are not supported."
        )

    return user


# ========================================
# Platform account ID
# ========================================

def resolve_platform_account_id(
    source: dict,
) -> str:

    known_id = source.get(
        "platform_account_id"
    )

    if known_id:

        return str(known_id)

    user = get_user_info(
        source["handle"]
    )

    account_id = str(user["id"])

    set_platform_account_id(

        source["id"],

        account_id,

    )

    return account_id


# ========================================
# Post normalization
# ========================================

def normalize_post(
    source: dict,
    post: dict,
) -> SocialItem:

    username = normalize_handle(
        source["handle"]
    )

    external_id = str(
        post["id"]
    )

    note = post.get("note_tweet") or {}
    content = note.get("text") or post.get("text") or ""
    media = post.get("_media", [])
    refs = post.get("_references", post.get("referenced_tweets", []))

    return SocialItem(

        source_id=source["id"],

        platform="x",

        external_id=external_id,

        author=source["name"],

        title="",

        content=content,

        url=(
            f"https://x.com/{username}"
            f"/status/{external_id}"
        ),

        thumbnail_url="",

        published_at=post.get(
            "created_at"
        ),

        live_status="none",

        language=post.get(
            "lang"
        ),

        raw_json=json.dumps(post, ensure_ascii=False, sort_keys=True),
        media_json=json.dumps(media, ensure_ascii=False, sort_keys=True),
        references_json=json.dumps(refs, ensure_ascii=False, sort_keys=True),
        metadata_json=json.dumps({"entities": note.get("entities") or post.get("entities") or {}, "has_long_text": bool(note.get("text"))}, ensure_ascii=False, sort_keys=True),

    )


# ========================================
# Retrieve posts
# ========================================

def get_recent_posts(
    account_id: str,
    cursor: str | None = None,
) -> list[dict]:

    params = {

        "max_results": (
            INCREMENTAL_FETCH_LIMIT
            if cursor
            else INITIAL_FETCH_LIMIT
        ),

        "tweet.fields":
            "created_at,lang,attachments,referenced_tweets,entities,note_tweet",
        "expansions": "attachments.media_keys,referenced_tweets.id",
        "media.fields": "media_key,type,url,preview_image_url,width,height,alt_text,duration_ms",

        "exclude":
            "retweets,replies",

    }

    if cursor:

        if not str(cursor).isdigit():

            raise ValueError(
                "Invalid X pagination cursor."
            )

        params["since_id"] = str(cursor)

    posts = []

    seen_tokens = set()

    for page_index in range(
        MAX_PAGES_PER_POLL
    ):

        result = x_api_get(

            f"/users/{account_id}/tweets",

            params=params,

        )

        includes = result.get("includes") or {}
        media = {m["media_key"]: m for m in includes.get("media", [])}
        refs = {str(t["id"]): t for t in includes.get("tweets", [])}
        for raw in result.get("data") or []:
            post = dict(raw)
            keys = (post.get("attachments") or {}).get("media_keys", [])
            post["_media"] = [media[k] for k in keys if k in media]
            post["_references"] = [
                {**r, "text": (refs.get(str(r["id"])) or {}).get("text", "")}
                for r in post.get("referenced_tweets", [])
            ]
            posts.append(post)

        # First poll intentionally imports
        # only a limited recent baseline.

        if cursor is None:

            break

        next_token = result.get(
            "meta",
            {},
        ).get(
            "next_token"
        )

        if not next_token:

            break

        if next_token in seen_tokens:

            raise XPaginationError(
                "Repeated X pagination token."
            )

        seen_tokens.add(next_token)

        if page_index + 1 >= MAX_PAGES_PER_POLL:

            raise XPaginationError(

                "X pagination limit reached. "

                "The synchronization cursor "

                "was not advanced."

            )

        params["pagination_token"] = next_token

    unique_posts = {

        str(post["id"]): post

        for post in posts

    }

    return sorted(

        unique_posts.values(),

        key=lambda post: int(post["id"]),

    )


# ========================================
# Main adapter
# ========================================

def poll_x(
    source: dict,
    cursor: str | None = None,
) -> tuple[list[SocialItem], str | None]:

    if source["platform"] != "x":

        raise ValueError(
            "Invalid platform for X adapter."
        )

    account_id = resolve_platform_account_id(
        source
    )

    posts = get_recent_posts(

        account_id,

        cursor=cursor,

    )

    items = [

        normalize_post(
            source,
            post,
        )

        for post in posts

    ]

    new_cursor = cursor

    if items:

        latest_id = max(

            (
                item.external_id
                for item in items
            ),

            key=int,

        )

        if (
            new_cursor is None
            or int(latest_id) > int(new_cursor)
        ):

            new_cursor = latest_id

    return items, new_cursor
