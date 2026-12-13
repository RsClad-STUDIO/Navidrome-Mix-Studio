"""Navidrome APIとの通信を担当するクライアントモジュール。 (Phase 13.3 対応版)"""

import logging
import time
from typing import Any

import requests

from models.server_profile import ConnectionResult


class NavidromeClient:
    def __init__(
        self,
        server_url: str = "",
        username: str = "",
        password: str = "",
        logger: logging.Logger | None = None,
    ) -> None:
        self.server_url = server_url.rstrip("/") if server_url else ""
        self.username = username
        self.password = password
        self._logger = logger or logging.getLogger(__name__)
        self._session = requests.Session()
        self._open_subsonic_extensions: set[str] | None = None

    def close(self) -> None:
        """保持しているHTTPセッションを閉じます。"""
        self._session.close()

    def _get_base_params(self) -> dict[str, str]:
        """共通パラメータ。"""
        return {
            "u": self.username,
            "p": self.password,
            "v": "1.16.1",
            "c": "FeishinMixGenerator",
            "f": "json",
        }

    @staticmethod
    def _as_list(value: Any) -> list[dict[str, Any]]:
        """Subsonic JSONの単一オブジェクト／配列の揺れを正規化します。"""
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    def test_connection(self) -> ConnectionResult:
        """Phase 11: 接続テストを実施する。"""
        if not self.server_url:
            return ConnectionResult(success=False, error_message="Server URL is empty")

        start_perf = time.perf_counter()
        url = f"{self.server_url}/rest/ping"
        params = self._get_base_params()

        try:
            resp = self._session.get(url, params=params, timeout=10)
            elapsed_ms = int((time.perf_counter() - start_perf) * 1000)

            if resp.status_code == 404:
                return ConnectionResult(success=False, error_message="Navidrome API not found (404)")

            resp.raise_for_status()
            data = resp.json()
            sub = data.get("subsonic-response", {})

            if sub.get("status") == "ok":
                return ConnectionResult(
                    success=True,
                    version=sub.get("version", "Unknown"),
                    username=self.username,
                    response_time_ms=elapsed_ms,
                )
            else:
                err = sub.get("error", {})
                code = err.get("code")
                msg = err.get("message", "Unknown API Error")
                if code == "40":
                    msg = "Unauthorized: Wrong username or password"
                return ConnectionResult(success=False, error_message=msg)

        except requests.exceptions.Timeout:
            return ConnectionResult(success=False, error_message="Timeout: Server did not respond")
        except requests.exceptions.ConnectionError:
            return ConnectionResult(success=False, error_message="Connection Failed: Host not found or refused")
        except (requests.RequestException, ValueError, TypeError, AttributeError, KeyError) as e:
            return ConnectionResult(success=False, error_message=f"Error: {e!s}")

    def _request(
        self,
        endpoint: str,
        params: dict[str, str] | None = None,
        *,
        raise_on_error: bool = False,
        method: str = "GET",
        form_data: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        """汎用リクエスト。通常は安全に空応答へ変換し、完全取得処理では例外を通知する。"""
        if not self.server_url:
            if raise_on_error:
                raise RuntimeError("Navidrome server URL is empty")
            return {}
        url = f"{self.server_url}/rest/{endpoint}"
        req_params = self._get_base_params()
        if params:
            req_params.update(params)

        try:
            request_method = method.upper()
            if request_method == "POST":
                body = list(req_params.items()) + (form_data or [])
                resp = self._session.post(url, data=body, timeout=30)
            elif request_method == "GET":
                resp = self._session.get(url, params=req_params, timeout=30)
            else:
                raise ValueError("Unsupported HTTP method: " + method)
            if resp.status_code == 404:
                message = f"Navidrome API endpoint not found: {endpoint}"
                if raise_on_error:
                    raise RuntimeError(message)
                self._logger.debug("[API] 404 Not Found: %s", endpoint)
                return {}
            resp.raise_for_status()
            data = resp.json()
            sub = data.get("subsonic-response", {})
            if sub.get("status") == "ok":
                return sub

            err = sub.get("error", {})
            message = (
                f"Navidrome API Error ({endpoint}): "
                f"{err.get('message', 'Unknown API error')}"
            )
            if raise_on_error:
                raise RuntimeError(message)
            self._logger.error(message)
            return {}
        except (requests.RequestException, ValueError, TypeError, AttributeError, RuntimeError) as e:
            if raise_on_error:
                raise RuntimeError(
                    f"Failed HTTP request to {endpoint}: {e}"
                ) from e
            self._logger.warning("Failed HTTP request to %s: %s", endpoint, e)
            return {}

    def get_starred(self, *, raise_on_error: bool = False) -> dict[str, Any]:
        """お気に入りを取得します。strict時は取得失敗を空データに変換しません。"""
        res = self._request("getStarred", raise_on_error=raise_on_error)
        starred = res.get("starred") or {}
        return {
            key: self._as_list(starred.get(key))
            for key in ("song", "album", "artist")
        }

    def get_starred_songs(self) -> list[dict[str, Any]]:
        return self.get_starred().get("song", [])

    def get_starred_albums(self) -> list[dict[str, Any]]:
        return self.get_starred().get("album", [])

    def get_starred_artists(self) -> list[dict[str, Any]]:
        return self.get_starred().get("artist", [])



    def get_artists(self) -> list[dict[str, Any]]:
        """getArtistsのインデックスを平坦化してアーティスト一覧を返す。"""
        response = self._request("getArtists")
        artists_data = response.get("artists") or {}
        indexes = artists_data.get("index") or []
        if isinstance(indexes, dict):
            indexes = [indexes]

        artists: list[dict[str, Any]] = []
        for index in indexes:
            entries = index.get("artist", [])
            if isinstance(entries, dict):
                entries = [entries]
            artists.extend(entries)

        # サーバー実装によってはindexを介さずartistを返す場合に対応する。
        direct_entries = artists_data.get("artist") or []
        if isinstance(direct_entries, dict):
            direct_entries = [direct_entries]
        artists.extend(direct_entries)
        return artists

    def get_albums(self, size: int | None = None) -> list[dict[str, Any]]:
        """getAlbumList2をページングしてアルバムを取得する。size=Noneなら全件。"""
        if size is not None and size <= 0:
            return []

        page_size = 500
        offset = 0
        albums: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        while size is None or len(albums) < size:
            request_size = page_size if size is None else min(page_size, size - len(albums))
            response = self._request(
                "getAlbumList2",
                {
                    "type": "alphabeticalByName",
                    "size": str(request_size),
                    "offset": str(offset),
                },
                raise_on_error=True,
            )
            page = (response.get("albumList2") or {}).get("album") or []
            if isinstance(page, dict):
                page = [page]
            if not page:
                break

            added = 0
            for album in page:
                album_id = str(album.get("id", ""))
                if not album_id or album_id not in seen_ids:
                    albums.append(album)
                    if album_id:
                        seen_ids.add(album_id)
                    added += 1
            if added == 0:
                raise RuntimeError("Navidrome getAlbumList2 pagination did not advance.")
            offset += len(page)
            if len(page) < request_size:
                break
        return albums

    def search_songs(
        self,
        query: str = "",
        count: int | None = None,
        size: int | None = None,
    ) -> list[dict[str, Any]]:
        """search3をオフセットページングし、指定がなければ全曲を取得する。

        count/sizeは後方互換用の総取得上限。APIへの1回の要求は最大500曲。
        """
        total_limit = count if count is not None else size
        if total_limit is not None and total_limit <= 0:
            return []

        page_size = 500
        offset = 0
        songs: list[dict[str, Any]] = []
        seen_ids = set()

        while total_limit is None or len(songs) < total_limit:
            request_size = (
                page_size
                if total_limit is None
                else min(page_size, total_limit - len(songs))
            )
            response = self._request(
                "search3",
                {
                    "query": query,
                    "songCount": str(request_size),
                    "songOffset": str(offset),
                    "artistCount": "0",
                    "albumCount": "0",
                },
                raise_on_error=True,
            )
            search_result = response.get("searchResult3", {})
            page = search_result.get("song", [])
            if isinstance(page, dict):
                page = [page]
            if not page:
                break

            added = 0
            for song in page:
                song_id = str(song.get("id", ""))
                if not song_id or song_id not in seen_ids:
                    songs.append(song)
                    if song_id:
                        seen_ids.add(song_id)
                    added += 1

            if added == 0:
                raise RuntimeError(
                    "Navidrome search3 pagination did not advance; "
                    "the server may be ignoring songOffset."
                )

            offset += len(page)
            if len(page) < request_size:
                break

        self._logger.info(
            "Fetched %s songs from Navidrome (query=%r)",
            len(songs), query
        )
        return songs

    def get_songs(
        self,
        query: str = "",
        size: int | None = None,
        count: int | None = None,
    ) -> list[dict[str, Any]]:
        """search_songs互換API。上限未指定時は全曲を取得する。"""
        total_limit = count if count is not None else size
        return self.search_songs(query=query, count=total_limit)

    def get_history(
        self, count: int = 500, size: int | None = None
    ) -> list[dict[str, Any]]:
        """Subsonic互換APIでは再生履歴一覧を取得できないため未サポート。

        再生回数と最終再生日はsearch3の各曲メタデータを利用する。
        getNowPlayingは現在再生中の情報であり、履歴として扱わない。
        """
        raise NotImplementedError(
            "Navidrome playback-history listing is not available through "
            "the supported Subsonic API; use song playCount/played metadata."
        )

    def create_playlist(self, name: str, song_ids: list[str]) -> dict[str, Any] | None:
        """フォームPOSTで新しいプレイリストを作成します。"""
        params = [("name", name)] + [("songId", sid) for sid in song_ids]
        try:
            sub = self._request(
                "createPlaylist",
                raise_on_error=True,
                method="POST",
                form_data=params,
            )
            self._logger.info("Playlist '%s' created successfully.", name)
            return sub.get("playlist", {})
        except (requests.RequestException, ValueError, TypeError, AttributeError, RuntimeError) as e:
            self._logger.error("Error creating playlist: %s", e)
            return None

    def update_playlist(
        self, playlist_id: str, name: str, song_ids: list[str]
    ) -> dict[str, Any] | None:
        """フォームPOSTで既存プレイリストを更新します。"""
        params = [("playlistId", playlist_id), ("name", name)]
        params.extend(("songId", sid) for sid in song_ids)
        try:
            self._request(
                "createPlaylist",
                raise_on_error=True,
                method="POST",
                form_data=params,
            )
            self._logger.info("Playlist '%s' updated successfully.", name)
            return {"id": playlist_id, "name": name}
        except (requests.RequestException, ValueError, TypeError, AttributeError, RuntimeError) as e:
            self._logger.error("Error updating playlist: %s", e)
            return None

    def get_open_subsonic_extensions(self) -> set[str]:
        """サーバーが広告するOpenSubsonic拡張名を取得します。"""
        if self._open_subsonic_extensions is not None:
            return set(self._open_subsonic_extensions)

        response = self._request(
            "getOpenSubsonicExtensions", raise_on_error=True
        )
        payload = response.get("openSubsonicExtensions") or {}
        extensions = payload.get("extension") or []
        if isinstance(extensions, dict):
            extensions = [extensions]
        names = {
            str(extension.get("name"))
            for extension in extensions
            if extension.get("name")
        }
        self._open_subsonic_extensions = names
        return set(names)

    def get_similar_songs(
        self, song_id: str, count: int = 20
    ) -> list[dict[str, Any]]:
        """利用可能な場合だけ類似曲APIを試す任意機能。"""
        if not song_id or count <= 0:
            return []
        extensions = self.get_open_subsonic_extensions()
        if "sonicSimilarity" in extensions:
            response = self._request(
                "getSonicSimilarTracks",
                {"id": song_id, "count": str(count)},
            )
            payload = response.get("similarTracks") or {}
        else:
            response = self._request(
                "getSimilarSongs2",
                {"id": song_id, "count": str(count)},
            )
            payload = response.get("similarSongs2") or {}
        return self._as_list(payload.get("song"))

    def get_playlists(self) -> list[dict[str, Any]]:
        """プレイリスト一覧を取得します。"""
        res = self._request("getPlaylists", raise_on_error=True)
        return self._as_list((res.get("playlists") or {}).get("playlist"))

    def get_playlist(self, playlist_id: str) -> dict[str, Any]:
        """特定のプレイリストの詳細（曲リスト含む）を取得します。"""
        res = self._request("getPlaylist", {"id": playlist_id})
        return res.get("playlist", {})

    def delete_playlist(self, playlist_id: str) -> bool:
        """指定されたプレイリストを削除します。"""
        res = self._request("deletePlaylist", {"id": playlist_id})
        return res.get("status") == "ok"