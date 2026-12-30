import asyncio
import threading
from typing import Any, override

import requests
from loguru import logger
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicError

from app.core.config import Settings
from app.core.urls import YOUTUBE_MUSIC_ID_PATTERN
from app.errors.base import (
    EmptyResponseError,
    ProviderTimeoutError,
    TrackFetchError,
    UnexpectedResponseError,
)
from app.models.media import TrackInfo
from app.providers.track_metadata import parse_track


class _MusicSession(requests.Session):
    @override
    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> requests.Response:
        # Session.request passes timeout=None when the caller omits it.
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = (5, 10)
        return super().send(request, **kwargs)


class YouTubeMusicProvider:
    def __init__(self, settings: Settings) -> None:
        proxy = (
            settings.media_proxy.get_secret_value() if settings.media_proxy else None
        )
        self.proxies = {"http": proxy, "https": proxy} if proxy else None
        self.search_limit = settings.search_limit
        self._local = threading.local()

    def _client(self) -> YTMusic:
        # Reuse connections and visitor headers without sharing a session across threads.
        client = getattr(self._local, "client", None)
        if client is None:
            client = YTMusic(requests_session=_MusicSession(), proxies=self.proxies)
            self._local.client = client
        return client

    def _get_track(self, video_id: str) -> TrackInfo | None:
        # The queue can contain recommendations and a separate music video.
        queue = self._client().get_watch_playlist(videoId=video_id, limit=1)
        tracks = queue.get("tracks")
        if not isinstance(tracks, list):
            return None
        for row in tracks:
            if not isinstance(row, dict):
                continue
            for item in (row, row.get("counterpart")):
                if isinstance(item, dict) and item.get("videoId") == video_id:
                    return parse_track(video_id, item, item.get("thumbnail"))
        return None

    async def get_track(self, video_id: str) -> TrackInfo | None:
        try:
            return await asyncio.to_thread(self._get_track, video_id)
        except (
            requests.RequestException,
            YTMusicError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            AttributeError,
        ) as exc:
            logger.warning(
                "YouTube Music metadata unavailable, using extractor tags error={}",
                type(exc).__name__,
            )
            return None

    def _search(self, query: str, limit: int) -> list[dict]:
        return self._client().search(query, filter="songs", limit=limit)

    async def search_tracks(
        self, query: str, *, limit: int | None = None
    ) -> list[TrackInfo]:
        limit = self.search_limit if limit is None else limit
        try:
            items = await asyncio.to_thread(self._search, query, limit)
            if not isinstance(items, list):
                raise TypeError("Expected a list of tracks")
        except requests.Timeout as exc:
            raise ProviderTimeoutError(
                "YouTube Music search timed out",
                component="youtube_music",
                operation_name="search_tracks",
                public_message="YouTube Music не ответил вовремя. Попробуй позже",
            ) from exc
        except (requests.RequestException, YTMusicError) as exc:
            raise TrackFetchError(
                "YouTube Music search failed",
                component="youtube_music",
                operation_name="search_tracks",
                details=type(exc).__name__,
                public_message="Не удалось выполнить поиск в YouTube Music. Попробуй позже",
            ) from exc
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise UnexpectedResponseError(
                "Invalid YouTube Music search response",
                component="youtube_music",
                operation_name="search_tracks",
                details=type(exc).__name__,
                public_message="Не удалось прочитать ответ YouTube Music. Попробуй позже",
            ) from exc

        tracks: dict[str, TrackInfo] = {}
        for item in items:
            if not isinstance(item, dict) or item.get("resultType") != "song":
                continue
            video_id = item.get("videoId")
            if (
                not isinstance(video_id, str)
                or not YOUTUBE_MUSIC_ID_PATTERN.fullmatch(video_id)
                or video_id in tracks
                or item.get("isAvailable") is False
            ):
                continue
            track = parse_track(video_id, item, item.get("thumbnails"))
            if track:
                tracks[video_id] = track
                # ytmusicapi can return the entire page even for a smaller limit.
                if len(tracks) == limit:
                    break

        if not tracks:
            raise EmptyResponseError(
                "YouTube Music returned no usable tracks",
                component="youtube_music",
                operation_name="search_tracks",
                public_message="В YouTube Music ничего не нашлось. Попробуй другой запрос",
            )
        return list(tracks.values())
