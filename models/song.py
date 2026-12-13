"""楽曲情報を表現するモデルモジュール。"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class Song:
    """楽曲の基本データおよびメタデータを保持するクラス。"""

    id: str
    title: str
    artist: str
    album: Optional[str] = None
    year: Optional[int] = None
    play_count: int = 0
    starred: bool = False
    duration: int = 0
    last_played: Optional[datetime] = None
    play_count_known: bool = True
    similarity_hint: bool = False
    artist_id: Optional[str] = None
    album_id: Optional[str] = None
    album_artist: Optional[str] = None
    album_artist_id: Optional[str] = None
    artist_names: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    moods: list[str] = field(default_factory=list)
    bpm: Optional[int] = None
    musicbrainz_id: Optional[str] = None
    musicbrainz_artist_id: Optional[str] = None
    musicbrainz_album_id: Optional[str] = None
    musicbrainz_track_id: Optional[str] = None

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
    def from_dict(cls, data: Dict[str, Any]) -> "Song":
        """APIレスポンスの辞書データからSongインスタンスを生成します。"""
        starred_raw = data.get("starred") or data.get("isStarred")
        starred = bool(starred_raw)

        # 再生日時のパース ＆ タイムゾーン情報の除去 (tzinfo=None)
        last_played_raw = data.get("played") or data.get("lastPlayed")
        last_played = None
        if last_played_raw:
            try:
                dt = datetime.fromisoformat(str(last_played_raw).replace("Z", "+00:00"))
                # Convert aware timestamps to local time before dropping tzinfo,
                # matching HistoryService's local-naive comparison convention.
                if dt.tzinfo is not None:
                    dt = dt.astimezone().replace(tzinfo=None)
                last_played = dt
            except Exception:
                last_played = None

        raw_play_count = data.get("playCount")
        try:
            play_count = int(raw_play_count or 0)
        except (TypeError, ValueError):
            play_count = 0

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
            play_count_known="playCount" in data and raw_play_count is not None,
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