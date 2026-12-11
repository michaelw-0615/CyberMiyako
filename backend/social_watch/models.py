
"""
CyberMiyako - Social Watch Data Models
"""

from dataclasses import dataclass
from typing import Optional


SUPPORTED_PLATFORMS = {
    "youtube",
    "x",
    "instagram",
    "rss",
    "website",
}


SUPPORTED_LIVE_STATUS = {
    "none",
    "upcoming",
    "live",
    "ended",
    "unknown",
}


@dataclass
class SocialItem:
    """
    Unified public social media content.
    """

    source_id: str

    platform: str

    external_id: str

    author: str

    url: str

    # Content
    title: str = ""

    content: str = ""

    thumbnail_url: str = ""

    # Original publication time
    published_at: Optional[str] = None

    # Livestream information
    live_status: str = "none"

    scheduled_at: Optional[str] = None

    started_at: Optional[str] = None

    ended_at: Optional[str] = None

    # Additional metadata
    language: Optional[str] = None

    raw_json: Optional[str] = None
    media_json: str = "[]"
    references_json: str = "[]"
    metadata_json: str = "{}"

    def __post_init__(self):

        if self.platform not in SUPPORTED_PLATFORMS:
            raise ValueError(
                f"Unsupported platform: {self.platform}"
            )

        if self.live_status not in SUPPORTED_LIVE_STATUS:
            raise ValueError(
                f"Unsupported live status: {self.live_status}"
            )

        if not self.external_id:
            raise ValueError(
                "external_id cannot be empty."
            )

        if not self.source_id:
            raise ValueError(
                "source_id cannot be empty."
            )
