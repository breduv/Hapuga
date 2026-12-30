from pydantic.dataclasses import dataclass


@dataclass(frozen=True)
class TrackInfo:
    title: str
    artists: tuple[str, ...]
    cover_url: str | None
    track_id: str
    album: str | None = None
    duration_seconds: int | None = None

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)

    def as_audio(self, source: str) -> dict[str, str]:
        result = {"audio": source, "title": self.title, "artist": self.artist}
        if self.cover_url:
            result["cover_url"] = self.cover_url
        if self.album:
            result["album"] = self.album
        return result


@dataclass(frozen=True)
class AvailableVideoFormat:
    video_id: str
    format_id: str
    height: int
