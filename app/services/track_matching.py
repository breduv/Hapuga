import re
import unicodedata
from difflib import SequenceMatcher

from app.models.media import TrackInfo

_VERSION = re.compile(
    r"\b(?:live|remix|acoustic|unplugged|slowed|sped up|instrumental|karaoke|cover|"
    r"demo|radio edit|extended|nightcore|лайв|ремикс|акустика|кавер|караоке)\b"
)
_CREDITS = re.compile(
    r"[\[(](?:feat\.?|ft\.?|featuring|with)\s+[^\])]*[\])]", re.IGNORECASE
)


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", value)) or value.strip()


def _title(track: TrackInfo) -> str:
    return _normalize(_CREDITS.sub("", track.title))


def _artists(track: TrackInfo) -> list[str]:
    return [_normalize(name) for name in track.artists]


def match_track(source: TrackInfo, candidates: list[TrackInfo]) -> TrackInfo | None:
    """Keep catalogue order for ties; never substitute a conflicting version."""
    title = _title(source)
    versions = set(_VERSION.findall(title))
    artists = _artists(source)
    best = None
    best_score = 0.0
    for candidate in candidates:
        other_title = _title(candidate)
        if set(_VERSION.findall(other_title)) != versions:
            continue
        other_artists = _artists(candidate)
        same_artists = set(artists) == set(other_artists)
        if not artists or not other_artists:
            continue
        if not same_artists and artists[0] != other_artists[0]:
            continue

        similarity = SequenceMatcher(None, title, other_title).ratio()
        if similarity < 0.8:
            continue
        # A few seconds of silence are common across releases. Cap the tolerance
        # for long recordings so a different arrangement cannot win on title alone.
        score = similarity + (0.1 if same_artists else 0)
        if source.duration_seconds and candidate.duration_seconds:
            delta = abs(source.duration_seconds - candidate.duration_seconds)
            tolerance = max(6, min(15, source.duration_seconds * 0.04))
            if delta > tolerance:
                continue
            score += 0.2 * (1 - delta / tolerance)
        if score > best_score:
            best, best_score = candidate, score
    return best
