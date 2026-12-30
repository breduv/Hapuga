import re

from app.models.media import TrackInfo


def _cover_url(images: object) -> str | None:
    if not isinstance(images, list):
        return None

    best_url = None
    best_width = -1
    for image in images:
        if not isinstance(image, dict):
            continue
        url = image.get("url")
        width = image.get("width", image.get("maxWidth", 0))
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        if isinstance(width, int) and width > best_width:
            best_url, best_width = url, width

    # YouTube Music search normally returns only 60 and 120 px previews.
    if (
        best_url
        and best_width < 640
        and best_url.startswith(
            ("https://yt3.googleusercontent.com/", "https://lh3.googleusercontent.com/")
        )
    ):
        return re.sub(r"=w\d+-h\d+(?=-|$)", "=w640-h640", best_url)
    return best_url


def parse_track(track_id: str, item: dict, images: object) -> TrackInfo | None:
    title = item.get("title")
    artists = item.get("artists")
    if not isinstance(title, str) or not title.strip() or not isinstance(artists, list):
        return None

    names = [
        name.strip()
        for artist in artists
        if isinstance(artist, dict)
        and isinstance(name := artist.get("name"), str)
        and name.strip()
    ]
    if not names:
        return None

    album = item.get("album")
    if isinstance(album, dict):
        album = album.get("name")
    duration = item.get("duration_seconds")
    if item.get("type") == "track" and isinstance(item.get("duration"), int):
        # Spotify Embed reports milliseconds, YouTube Music search reports seconds.
        duration = round(item["duration"] / 1000)

    return TrackInfo(
        track_id=track_id,
        title=title.strip(),
        artists=tuple(names),
        cover_url=_cover_url(images),
        album=album.strip() if isinstance(album, str) and album.strip() else None,
        duration_seconds=duration
        if isinstance(duration, int) and duration > 0
        else None,
    )
