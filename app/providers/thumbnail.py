import asyncio
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from aiohttp_socks import (
    ProxyConnectionError,
    ProxyConnector,
    ProxyError,
    ProxyTimeoutError,
)
from loguru import logger
from mutagen._util import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3
from mutagen.id3._frames import APIC
from mutagen.id3._util import ID3NoHeaderError

from app.core.config import Settings
from app.errors.base import (
    DownloadError,
    ProviderTimeoutError,
    UnexpectedResponseError,
)


class CoverProvider:
    MAX_COVER_BYTES = 8 * 1024 * 1024
    TELEGRAM_THUMBNAIL_MAX_SIDE = 320
    TELEGRAM_THUMBNAIL_MAX_BYTES = 200_000

    def __init__(self, settings: Settings) -> None:
        self.proxy = (
            settings.media_proxy.get_secret_value()
            if settings.media_proxy is not None
            else None
        )

    async def download_cover(
        self, url: str, output_dir: Path, filename: str = "cover.jpg"
    ) -> Path:
        timeout = aiohttp.ClientTimeout(total=10)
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

        logger.debug(
            "Cover download started filename={} proxy={}",
            filename,
            self.proxy is not None,
        )

        try:
            async with (
                aiohttp.ClientSession(timeout=timeout, connector=connector) as session,
                session.get(url, proxy=request_proxy) as response,
            ):
                if response.status != 200:
                    raise DownloadError(
                        f"cover request returned status {response.status}",
                        component="cover",
                        operation_name="download_cover",
                        public_message="Не удалось скачать обложку трека. Попробуй позже",
                    )

                content = bytearray()
                async for chunk in response.content.iter_chunked(64 * 1024):
                    if len(content) + len(chunk) > self.MAX_COVER_BYTES:
                        raise DownloadError(
                            "cover response is too large",
                            component="cover",
                            operation_name="download_cover",
                        )
                    content.extend(chunk)

            if not content:
                raise DownloadError(
                    "cover response is empty",
                    component="cover",
                    operation_name="download_cover",
                    public_message="Не удалось скачать обложку трека. Попробуй позже",
                )

            if content.startswith(b"\xff\xd8\xff"):
                suffix = ".jpg"
            elif content.startswith(b"\x89PNG\r\n\x1a\n"):
                suffix = ".png"
            elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
                suffix = ".webp"
            else:
                raise DownloadError(
                    "cover response is not a supported image",
                    component="cover",
                    operation_name="download_cover",
                )

            cover_path = output_dir / f"{Path(filename).stem}{suffix}"
            cover_path.write_bytes(content)

        except DownloadError:
            raise

        except (TimeoutError, ProxyTimeoutError) as exc:
            raise ProviderTimeoutError(
                "cover download timed out",
                component="cover",
                operation_name="download_cover",
                public_message="Сервис обложек не ответил вовремя. Попробуй позже",
            ) from exc

        except (aiohttp.ClientError, ProxyConnectionError, ProxyError) as exc:
            raise DownloadError(
                "cover download request failed",
                component="cover",
                operation_name="download_cover",
                details=str(exc),
                public_message="Не удалось скачать обложку трека. Попробуй позже",
            ) from exc

        except OSError as exc:
            raise DownloadError(
                "failed to save cover",
                component="cover",
                operation_name="download_cover",
                details=str(exc),
                public_message="Не удалось скачать обложку трека. Попробуй позже",
            ) from exc

        logger.info("Cover downloaded size_bytes={}", len(content))
        return cover_path

    def _create_telegram_thumbnail(self, cover_path: Path) -> Path:
        thumbnail_path = cover_path.with_name(f"{cover_path.stem}.telegram-thumbnail.jpg")
        scale = f"min(1,{self.TELEGRAM_THUMBNAIL_MAX_SIDE}/max(iw,ih))"
        resize = f"scale='max(1,iw*{scale})':'max(1,ih*{scale})',setsar=1"

        try:
            for quality in ("3", "10"):
                result = subprocess.run(
                    [
                        "ffmpeg",
                        "-v", "error",
                        "-xerror",
                        "-f", "image2",
                        "-pattern_type", "none",
                        "-i", str(cover_path),
                        "-vf", resize,
                        "-frames:v", "1",
                        "-c:v", "mjpeg",
                        "-pix_fmt", "yuvj420p",
                        "-q:v", quality,
                        "-f", "image2pipe",
                        "pipe:1",
                    ],
                    capture_output=True,
                    check=True,
                    timeout=10,
                )
                if 0 < len(result.stdout) < self.TELEGRAM_THUMBNAIL_MAX_BYTES:
                    thumbnail_path.write_bytes(result.stdout)
                    return thumbnail_path

        except (OSError, subprocess.SubprocessError) as exc:
            details = (
                exc.stderr.decode(errors="replace").strip()
                if isinstance(exc, subprocess.CalledProcessError) and exc.stderr
                else str(exc)
            )
            raise DownloadError(
                "failed to create Telegram thumbnail",
                component="cover",
                operation_name="create_telegram_thumbnail",
                details=details,
            ) from exc

        raise DownloadError(
            "FFmpeg produced no thumbnail within Telegram's size limit",
            component="cover",
            operation_name="create_telegram_thumbnail",
        )

    async def create_telegram_thumbnail(self, cover_path: Path) -> Path:
        return await asyncio.to_thread(self._create_telegram_thumbnail, cover_path)

    def _set_mp3_cover(self, mp3_path: Path, cover_path: Path) -> None:
        try:
            try:
                tags = ID3(mp3_path)
            except ID3NoHeaderError:
                tags = ID3()

            tags.delall("APIC")

            tags.add(
                APIC(
                    encoding=3,
                    mime=self._detect_mime(cover_path),
                    type=3,
                    desc="Cover",
                    data=cover_path.read_bytes(),
                )
            )

            tags.save(mp3_path, v2_version=3)

        except (MutagenError, OSError) as exc:
            raise DownloadError(
                "failed to embed cover into mp3",
                component="cover",
                operation_name="set_mp3_cover",
                details=str(exc),
                public_message="Не удалось добавить обложку к аудиофайлу",
            ) from exc

    def _detect_mime(self, path: Path) -> str:
        mime_by_suffix = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
        }

        mime = mime_by_suffix.get(path.suffix.lower())
        if mime is not None:
            return mime

        raise UnexpectedResponseError(
            f"unsupported cover image extension: {path.suffix}",
            component="cover",
            operation_name="set_mp3_cover",
            public_message="Формат обложки не поддерживается",
        )

    async def set_mp3_cover(self, mp3_path: Path, cover_path: Path) -> None:
        await asyncio.to_thread(
            self._set_mp3_cover,
            mp3_path,
            cover_path,
        )
        logger.debug("MP3 cover embedded")

    def _set_mp3_metadata(
        self, mp3_path: Path, *, title: str, artist: str, album: str | None = None
    ) -> None:
        try:
            try:
                tags = EasyID3(mp3_path)
            except ID3NoHeaderError:
                tags = EasyID3()
                tags.save(mp3_path)

            tags["title"] = title
            tags["artist"] = artist
            if album:
                tags["album"] = album

            tags.save(mp3_path)
        except (MutagenError, OSError) as exc:
            raise DownloadError(
                "failed to set mp3 metadata",
                component="cover",
                operation_name="set_mp3_metadata",
                details=str(exc),
                public_message="Не удалось добавить данные о треке в аудиофайл",
            ) from exc

    async def set_mp3_metadata(
        self, mp3_path: Path, *, title: str, artist: str, album: str | None = None
    ) -> None:
        await asyncio.to_thread(
            self._set_mp3_metadata, mp3_path, title=title, artist=artist, album=album
        )
        logger.debug("MP3 metadata written")
