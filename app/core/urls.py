"""Pure rules for supported hosts and links to individual media items."""

import re
from urllib.parse import parse_qs, urlparse

from app.models.search import (
    INSTAGRAM_HOSTS,
    PINTEREST_HOSTS,
    SPOTIFY_HOSTS,
    TIKTOK_HOSTS,
    TIKTOK_SHORT_HOSTS,
    VK_HOSTS,
    YOUTUBE_HOSTS,
    YOUTUBE_MUSIC_HOSTS,
    InputKind,
)

_SPOTIFY_TRACK_PATH = re.compile(r"/(?:intl-[A-Za-z]{2}/)?track/([A-Za-z0-9]+)/?")
YOUTUBE_MUSIC_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{11}")


def normalize_host(host: str) -> str:
    return host.lower().rstrip(".")


def is_tiktok_short_link(host: str, path: str) -> bool:
    host = normalize_host(host)
    return host in TIKTOK_SHORT_HOSTS or (
        host in TIKTOK_HOSTS and path.startswith("/t/")
    )


def spotify_track_id(url: str) -> str | None:
    parsed = urlparse(url)
    if normalize_host(parsed.hostname or "") != "open.spotify.com":
        return None
    match = _SPOTIFY_TRACK_PATH.fullmatch(parsed.path)
    return match[1] if match else None


def youtube_music_id(url: str) -> str | None:
    parsed = urlparse(url)
    if normalize_host(parsed.hostname or "") not in YOUTUBE_MUSIC_HOSTS:
        return None
    if parsed.path == "/watch":
        ids = parse_qs(parsed.query).get("v", [])
        video_id = ids[0] if len(ids) == 1 else ""
    else:
        video_id = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    return video_id if YOUTUBE_MUSIC_ID_PATTERN.fullmatch(video_id) else None


def classify_url(host: str, path: str, query: str = "") -> InputKind | None:
    """Return the media kind, or None for an unsupported host or page."""
    host = normalize_host(host)
    params = parse_qs(query)

    if host in YOUTUBE_HOSTS or host in YOUTUBE_MUSIC_HOSTS:
        if host == "youtu.be":
            is_media = re.fullmatch(r"/[A-Za-z0-9_-]+/?", path) is not None
        else:
            is_media = (
                path == "/watch"
                and any(
                    re.fullmatch(r"[A-Za-z0-9_-]+", value)
                    for value in params.get("v", [])
                )
            ) or re.fullmatch(
                r"/(?:shorts|live|embed|v)/[A-Za-z0-9_-]+/?", path
            ) is not None
        if not is_media:
            return None
        if host in YOUTUBE_MUSIC_HOSTS:
            return InputKind.AUDIO
        return InputKind.VIDEO if path.startswith("/shorts/") else InputKind.YOUTUBE

    if host in SPOTIFY_HOSTS:
        if host == "open.spotify.com" and _SPOTIFY_TRACK_PATH.fullmatch(path):
            return InputKind.SPOTIFY
        return None

    if host in TIKTOK_HOSTS:
        match = re.fullmatch(r"/@[^/]*/(photo|video)/[0-9]+/?", path)
        if match:
            return InputKind.PHOTO if match[1] == "photo" else InputKind.VIDEO
        return None

    if host in INSTAGRAM_HOSTS:
        if re.fullmatch(r"/(?:[^/]+/)?(?:p|reels?|tv)/[A-Za-z0-9_-]+/?", path):
            return InputKind.VIDEO
        return None

    if host in PINTEREST_HOSTS:
        if (host == "pin.it" and re.fullmatch(r"/[A-Za-z0-9]+/?", path)) or re.fullmatch(
            r"/pin/(?:[\w-]+--)?[0-9]+/?", path
        ):
            return InputKind.VIDEO
        return None

    if host in VK_HOSTS:
        if re.fullmatch(r"/(?:clip|video)-?[0-9]+_[0-9]+/?", path):
            return InputKind.VIDEO
        if any(
            re.fullmatch(r"(?:clip|video)-?[0-9]+_[0-9]+(?:/[^\s]*)?", value)
            for value in params.get("z", [])
        ):
            return InputKind.VIDEO
        if path == "/video_ext.php" and (
            any(re.fullmatch(r"-?[0-9]+", value) for value in params.get("oid", []))
            and any(re.fullmatch(r"[0-9]+", value) for value in params.get("id", []))
        ):
            return InputKind.VIDEO
    return None
