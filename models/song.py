"""楽曲情報を表現するモデルモジュール。"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Song:
    """楽曲の基本データおよびメタデータを保持するクラス。"""

    id: str
    title: str
    artist: str
    album: str | None = None
    year: int | None = None
    play_count: int = 0
    starred: bool = False
    duration: int = 0
    last_played: datetime | None = None
    play_count_known: bool = True
    similarity_hint: bool = False
    artist_id: str | None = None
    album_id: str | None = None
    album_artist: str | None = None
    album_artist_id: str | None = None
    artist_names: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    moods: list[str] = field(default_factory=list)
    bpm: int | None = None
    musicbrainz_id: str | None = None
    musicbrainz_artist_id: str | None = None
    musicbrainz_album_id: str | None = None
    musicbrainz_track_id: str | None = None

    @staticmethod
    def _name_list(value: Any) -> list[str]:
        if value is None:
            return []
        items = value if isinstance(value, list) else [value]
        names = []
        for item in items:
            name = item.get("name") if isinstance(item, dict) else item
            if name:
                names.append(str(name))
        return names

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Song":
        """APIレスポンスの辞書データからSongインスタンスを生成します。"""
        starred_raw = data.get("starred") or data.get("isStarred")
        starred = bool(starred_raw)

        # 再生日時のパース ＆ タイムゾーン情報の除去 (tzinfo=None)
        last_played_raw = data.get("played") or data.get("lastPlayed")
        last_played = None
        if last_played_raw:
            try:
                dt = datetime.fromisoformat(str(last_played_raw))
                # Convert aware timestamps to local time before dropping tzinfo,
                # matching HistoryService's local-naive comparison convention.
                if dt.tzinfo is not None:
                    dt = dt.astimezone().replace(tzinfo=None)
                last_played = dt
            except (ValueError, TypeError, OverflowError):
                last_played = None

        raw_play_count = data.get("playCount")
        play_count = 0
        play_count_known = False
        if raw_play_count is not None and not isinstance(raw_play_count, bool):
            try:
                parsed_play_count = int(raw_play_count)
                if isinstance(raw_play_count, float) and not raw_play_count.is_integer():
                    raise ValueError("playCount must be an integer")
                if parsed_play_count < 0:
                    raise ValueError("playCount cannot be negative")
                play_count = parsed_play_count
                play_count_known = True
            except (TypeError, ValueError, OverflowError):
                pass

        try:
            bpm = int(data["bpm"]) if data.get("bpm") is not None else None
        except (TypeError, ValueError):
            bpm = None

        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "Unknown Title")),
            artist=str(data.get("artist", "Unknown Artist")),
            album=data.get("album"),
            year=data.get("year"),
            play_count=play_count,
            starred=starred,
            duration=int(data.get("duration", 0) or 0),
            last_played=last_played,
            play_count_known=play_count_known,
            artist_id=str(data["artistId"]) if data.get("artistId") is not None else None,
            album_id=str(data["albumId"]) if data.get("albumId") is not None else None,
            album_artist=data.get("albumArtist"),
            album_artist_id=(
                str(data["albumArtistId"])
                if data.get("albumArtistId") is not None else None
            ),
            artist_names=cls._name_list(data.get("artists") or data.get("artist")),
            genres=cls._name_list(data.get("genres") or data.get("genre")),
            moods=cls._name_list(data.get("moods") or data.get("mood")),
            bpm=bpm,
            musicbrainz_id=data.get("musicBrainzId"),
            musicbrainz_artist_id=data.get("musicBrainzArtistId"),
            musicbrainz_album_id=data.get("musicBrainzAlbumId"),
            musicbrainz_track_id=data.get("musicBrainzTrackId"),
        )