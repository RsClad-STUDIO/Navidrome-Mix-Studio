"""プレイリストの生成・操作を担当するサービス。 (Phase 13.5 連携修正版)"""

import logging

from api.navidrome_client import NavidromeClient
from models.playlist import Playlist
from models.song import Song


class PlaylistService:
    """プレイリストに関する処理を管理するサービス。"""

    def __init__(
        self, client: NavidromeClient, logger: logging.Logger | None = None
    ) -> None:
        self._client = client
        self._logger = logger or logging.getLogger(__name__)

    def fetch_playlists(self, *, raise_on_error: bool = False) -> list[Playlist]:
        """全プレイリストを取得します。失敗時は必要に応じて例外を伝播します。"""
        try:
            raw = self._client.get_playlists()
            return [Playlist.from_dict(p) for p in raw]
        except (RuntimeError, ValueError, TypeError, KeyError, AttributeError) as e:
            self._logger.error(f"Failed to fetch playlists: {e}")
            if raise_on_error:
                raise
            return []

    def create_playlist(
        self, name: str, song_ids: list[str]
    ) -> Playlist | None:
        """新規プレイリストを作成します。"""
        try:
            raw_playlist = self._client.create_playlist(name, song_ids)
            if raw_playlist:
                return Playlist.from_dict(raw_playlist)
            return None
        except (RuntimeError, ValueError, TypeError, KeyError, AttributeError) as e:
            self._logger.error(f"Failed to create playlist '{name}': {e}")
            return None

    def delete_playlist(self, playlist_id: str) -> bool:
        """プレイリストを削除します。"""
        try:
            return self._client.delete_playlist(playlist_id)
        except (RuntimeError, ValueError, TypeError, AttributeError) as e:
            self._logger.error(f"Failed to delete playlist {playlist_id}: {e}")
            return False

    def get_playlist_songs(self, playlist_id: str) -> list[Song]:
        """プレイリスト内の楽曲一覧を取得します。"""
        try:
            raw = self._client.get_playlist(playlist_id)
            # 'entry' キーの中に曲リストが入っています
            entries = raw.get("entry", [])
            if isinstance(entries, dict):
                entries = [entries]
            return [Song.from_dict(s) for s in entries]
        except (RuntimeError, ValueError, TypeError, KeyError, AttributeError) as e:
            self._logger.error(f"Failed to fetch songs for playlist {playlist_id}: {e}")
            return []

    def create_mix_playlist(
        self,
        mix_name: str,
        songs: list[Song],
        auto_overwrite: bool = True,
    ) -> Playlist | None:
        """
        Mix用プレイリストを新規保存または自動上書きします。
        """
        if not songs:
            self._logger.warning("No songs provided for mix playlist.")
            return None

        target_name = mix_name
        song_ids = [s.id for s in songs]

        # 1. 自動上書きモードの場合、同名プレイリストを探して中身を更新
        if auto_overwrite:
            existing_playlists = self.fetch_playlists(raise_on_error=True)
            for pl in existing_playlists:
                if pl.name == target_name:
                    # ★修正：NavidromeClientに合わせて引数名を song_ids に統一
                    result = self._client.update_playlist(
                        playlist_id=pl.id,
                        name=target_name,
                        song_ids=song_ids,
                    )
                    if result:
                        return pl
                    self._logger.error(
                        "Failed to overwrite existing Mix playlist '%s'; "
                        "a duplicate will not be created.",
                        target_name,
                    )
                    return None

        # 2. 同名が見つからない、または新規作成モードの場合は新しく作る
        return self.create_playlist(target_name, song_ids)