import asyncio
import json
import re

import requests

from app.core.config import Settings
from app.errors.base import (
    ProviderTimeoutError,
    TrackFetchError,
    UnexpectedResponseError,
)
from app.models.media import TrackInfo
from app.providers.track_metadata import parse_track

_EMBED_DATA = re.compile(
    r"""<script\b[^>]*\bid=["']__NEXT_DATA__["'][^>]*>(.*?)</script>""", re.DOTALL
)


class SpotifyProvider:
    """Resolve shared track links and old buttons using public embed metadata."""

    def __init__(self, settings: Settings) -> None:
        proxy = (
            settings.media_proxy.get_secret_value() if settings.media_proxy else None
        )
        self.proxies = {"http": proxy, "https": proxy} if proxy else None

    async def get_track(self, track_id: str) -> TrackInfo:
        try:
            response = await asyncio.to_thread(
                requests.get,
                f"https://open.spotify.com/embed/track/{track_id}",
                proxies=self.proxies,
                timeout=(5, 10),
                allow_redirects=False,
            )
            response.raise_for_status()
        except requests.Timeout as exc:
            raise ProviderTimeoutError(
                "Spotify embed request timed out",
                component="spotify",
                operation_name="get_track",
                public_message="Spotify не ответил вовремя. Попробуй позже",
            ) from exc
        except requests.RequestException as exc:
            raise TrackFetchError(
                "Spotify embed request failed",
                component="spotify",
                operation_name="get_track",
                details=type(exc).__name__,
                public_message="Не удалось открыть трек Spotify. Пришли название трека",
            ) from exc

        match = _EMBED_DATA.search(response.text)
        try:
            data = json.loads(match[1]) if match else {}
            entity = data["props"]["pageProps"]["state"]["data"]["entity"]
            if entity["type"] != "track" or entity["id"] != track_id:
                raise ValueError("Unexpected Spotify track")
            visual = entity.get("visualIdentity")
            images = visual.get("image") if isinstance(visual, dict) else None
            track = parse_track(track_id, entity, images)
            if track is None:
                raise ValueError("Missing Spotify track metadata")
            return track
        except (KeyError, TypeError, ValueError) as exc:
            raise UnexpectedResponseError(
                "Invalid Spotify embed metadata",
                component="spotify",
                operation_name="get_track",
                public_message="Не удалось прочитать данные Spotify. Пришли название трека",
            ) from exc
