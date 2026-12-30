import asyncio
from collections import OrderedDict
from dataclasses import replace
from urllib.parse import urljoin, urlparse, urlsplit, urlunsplit

import aiohttp
from aiohttp_socks import (
    ProxyConnectionError,
    ProxyConnector,
    ProxyError,
    ProxyTimeoutError,
)
from loguru import logger

from app.core.config import Settings
from app.core.urls import (
    classify_url,
    is_tiktok_short_link,
    normalize_host,
    spotify_track_id,
    youtube_music_id,
)
from app.errors.base import (
    EmptyQueryError,
    EmptyResponseError,
    InvalidInputKindError,
    TrackFetchError,
    UnsupportedUrlError,
    UrlResolutionError,
)
from app.models.media import TrackInfo
from app.models.search import (
    SPOTIFY_HOSTS,
    TIKTOK_HOSTS,
    InputKind,
    ParsedInput,
)
from app.providers.spotify import SpotifyProvider
from app.providers.youtube_music import YouTubeMusicProvider
from app.providers.ytdlp import YtdlpProvider
from app.services.track_matching import match_track

_RESOLUTION_TIMEOUT = 10
_MAX_REDIRECTS = 5
_MAX_CACHED_TRACKS = 1024


class SearchService:
    def __init__(
        self,
        spotify_provider: SpotifyProvider,
        music_provider: YouTubeMusicProvider,
        ytdlp_provider: YtdlpProvider,
        settings: Settings,
    ) -> None:
        self.spotify_provider = spotify_provider
        self.music_provider = music_provider
        self._tracks: OrderedDict[str, TrackInfo] = OrderedDict()
        self.ytdlp_provider = ytdlp_provider
        self.proxy = (
            settings.media_proxy.get_secret_value() if settings.media_proxy else None
        )

    async def _parse_input(self, text: str) -> ParsedInput:
        value = text.strip()

        if not value:
            raise EmptyQueryError(
                "search query is empty",
                component="search",
                operation_name="parse_input",
            )

        try:
            parsed = urlparse(value)
        except ValueError as exc:
            raise UnsupportedUrlError(
                "invalid URL", component="search", operation_name="parse_input"
            ) from exc

        if parsed.scheme not in ("http", "https") and not parsed.netloc:
            return ParsedInput(InputKind.QUERY, value)

        host = normalize_host(parsed.hostname or "")

        if not host or parsed.scheme not in ("http", "https"):
            raise UnsupportedUrlError(
                "URL must have an HTTP(S) scheme and a host",
                component="search",
                operation_name="parse_input",
            )

        if host == "spotify.link" or is_tiktok_short_link(host, parsed.path):
            platform = "Spotify" if host == "spotify.link" else "TikTok"
            allowed_hosts = SPOTIFY_HOSTS if platform == "Spotify" else TIKTOK_HOSTS
            value = await self._resolve_short_url(
                value, platform=platform, allowed_hosts=allowed_hosts
            )
            parsed = urlparse(value)
            host = normalize_host(parsed.hostname or "")

        kind = classify_url(host, parsed.path, parsed.query)
        reference = spotify_track_id(value) if kind == InputKind.SPOTIFY else None
        if kind is None or (kind == InputKind.SPOTIFY and reference is None):
            raise UnsupportedUrlError(
                f"unsupported URL host={host} path={parsed.path}",
                component="search",
                operation_name="parse_input",
                public_message=(
                    "Пришли ссылку на отдельный трек Spotify. "
                    "Альбомы и плейлисты пока не поддерживаются"
                    if host in SPOTIFY_HOSTS
                    else "Эта ссылка не похожа на отдельную поддерживаемую публикацию. "
                    "Пришли ссылку на трек, видео или фотопост"
                ),
            )

        if reference is not None:
            value = reference
        elif kind == InputKind.PHOTO and host == "m.tiktok.com":
            value = parsed._replace(netloc="www.tiktok.com").geturl()

        return ParsedInput(kind, value)

    def _remember(self, track: TrackInfo) -> None:
        self._tracks[track.track_id] = track
        self._tracks.move_to_end(track.track_id)
        if len(self._tracks) > _MAX_CACHED_TRACKS:
            self._tracks.popitem(last=False)

    async def youtube_music_audio(
        self, video_id: str, url: str | None = None
    ) -> dict[str, str]:
        url = url or f"https://music.youtube.com/watch?v={video_id}"
        track = self._tracks.get(video_id)
        if track is None:
            track = await self.music_provider.get_track(video_id)
            if track:
                self._remember(track)
        return track.as_audio(url) if track else {"audio": url}

    async def spotify_audio(self, track_id: str) -> dict[str, str]:
        track = await self.spotify_provider.get_track(track_id)
        # The keyboard's SEARCH_LIMIT must not restrict automatic matching.
        try:
            candidates = await self.music_provider.search_tracks(
                f"{track.artist} - {track.title}", limit=10
            )
        except EmptyResponseError:
            candidates = []
        match = match_track(track, candidates)
        if match is None:
            raise TrackFetchError(
                "No matching YouTube Music recording for Spotify track",
                component="search",
                operation_name="spotify_audio",
                public_message=(
                    "Не удалось подобрать эту версию в YouTube Music. "
                    "Пришли название трека, чтобы выбрать запись вручную"
                ),
            )
        metadata = replace(
            track,
            album=track.album or match.album,
            cover_url=track.cover_url or match.cover_url,
        )
        return metadata.as_audio(f"https://music.youtube.com/watch?v={match.track_id}")

    async def search(self, text: str) -> dict[str, str]:
        parsed_input = await self._parse_input(text)
        logger.debug("Search input parsed source={}", parsed_input.source)

        if parsed_input.source == InputKind.QUERY:
            results = await self.music_provider.search_tracks(parsed_input.query)
            logger.info("YouTube Music search completed results_count={}", len(results))
            for track in results:
                self._remember(track)
            return {
                f"ym:{track.track_id}": f"{track.artist} - {track.title}"
                for track in results
            }

        if parsed_input.source == InputKind.YOUTUBE:
            formats = await self.ytdlp_provider.get_video_formats(parsed_input.query)
            logger.info("YouTube formats loaded formats_count={}", len(formats))

            video_id = formats[0].video_id

            results = {
                f"yt:{video.video_id}:{video.format_id}": f"{video.height}p"
                for video in formats
            }
            results[f"yt:{video_id}:-1"] = "Только звук"

            return results

        if parsed_input.source == InputKind.SPOTIFY:
            return await self.spotify_audio(parsed_input.query)

        if parsed_input.source == InputKind.AUDIO:
            video_id = youtube_music_id(parsed_input.query)
            if video_id:
                return await self.youtube_music_audio(video_id, parsed_input.query)
            return {"audio": parsed_input.query}

        if parsed_input.source == InputKind.VIDEO:
            return {"video": parsed_input.query}

        if parsed_input.source == InputKind.PHOTO:
            return {"photo": parsed_input.query}

        if parsed_input.source == InputKind.UNSUPPORTED_URL:
            raise UnsupportedUrlError(
                f"unsupported url: {parsed_input.query}",
                component="search",
                operation_name="search",
            )

        raise InvalidInputKindError(
            f"invalid input kind: {parsed_input.source}",
            component="search",
            operation_name="search",
        )

    async def _resolve_short_url(
        self, url: str, *, platform: str, allowed_hosts: set[str]
    ) -> str:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            )
        }
        timeout = aiohttp.ClientTimeout(total=_RESOLUTION_TIMEOUT)
        operation = f"resolve_{platform.lower()}_url"
        public_message = (
            f"Не удалось раскрыть короткую ссылку {platform}. "
            "Пришли полную ссылку на публикацию"
        )
        connector = None
        request_proxy = self.proxy

        if self.proxy is not None:
            parsed_proxy = urlsplit(self.proxy)

            if parsed_proxy.scheme in ("socks4", "socks5", "socks5h"):
                request_proxy = None
                rdns = parsed_proxy.scheme == "socks5h"
                proxy_url = self.proxy

                if rdns:
                    proxy_url = urlunsplit(parsed_proxy._replace(scheme="socks5"))

                connector = ProxyConnector.from_url(proxy_url, rdns=rdns)

        host = urlparse(url).hostname
        logger.debug(
            "Short URL resolution started platform={} host={} proxy={}",
            platform,
            host,
            self.proxy is not None,
        )

        try:
            async with (
                asyncio.timeout(_RESOLUTION_TIMEOUT),
                aiohttp.ClientSession(
                    headers=headers, timeout=timeout, connector=connector
                ) as session,
            ):
                redirect_count = 0
                while True:
                    parsed = urlparse(url)
                    if (
                        parsed.scheme not in ("http", "https")
                        or normalize_host(parsed.hostname or "") not in allowed_hosts
                        or parsed.username is not None
                        or parsed.password is not None
                    ):
                        raise UrlResolutionError(
                            f"{platform} short URL redirects to an unsupported destination",
                            component="search",
                            operation_name=operation,
                            public_message=public_message,
                        )
                    async with session.get(
                        url, allow_redirects=False, proxy=request_proxy
                    ) as response:
                        response.raise_for_status()
                        if response.status in (301, 302, 303, 307, 308):
                            location = response.headers.get("Location")
                            if not location or redirect_count == _MAX_REDIRECTS:
                                raise UrlResolutionError(
                                    f"{platform} short URL has invalid or too many redirects",
                                    component="search",
                                    operation_name=operation,
                                    public_message=public_message,
                                )
                            url = urljoin(str(response.url), location)
                            redirect_count += 1
                            continue
                        logger.debug(
                            "Short URL resolution completed platform={} status={} resolved_host={}",
                            platform,
                            response.status,
                            response.url.host,
                        )
                        return str(response.url)
        except (TimeoutError, ProxyTimeoutError) as exc:
            logger.warning(
                "Short URL resolution timed out platform={} host={}", platform, host
            )
            raise UrlResolutionError(
                f"{platform} short URL resolution timed out",
                component="search",
                operation_name=operation,
                public_message=public_message,
            ) from exc
        except (
            aiohttp.ClientError,
            ProxyConnectionError,
            ProxyError,
            OSError,
            ValueError,
        ) as exc:
            logger.warning(
                "Short URL resolution failed platform={} host={} error={}",
                platform,
                host,
                exc.__class__.__name__,
            )
            raise UrlResolutionError(
                f"{platform} short URL resolution request failed",
                component="search",
                operation_name=operation,
                details=str(exc),
                public_message=public_message,
            ) from exc
