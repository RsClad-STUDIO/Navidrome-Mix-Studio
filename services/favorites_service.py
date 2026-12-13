"""Navidromeのお気に入り（Star）データを取得・同期・管理するサービス。"""

import hashlib
import logging


from api.navidrome_client import NavidromeClient
from cache.cache_manager import CacheManager


class FavoritesService:
    """スター付き楽曲・アーティスト・アルバムIDのセットを保持・同期するサービス。"""

    def __init__(
        self,
        client: NavidromeClient,
        cache_manager: CacheManager | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._client = client
        self._cache_manager = cache_manager
        self._logger = logger or logging.getLogger(__name__)

        self._starred_song_ids: set[str] = set()
        self._starred_artist_names: set[str] = set()
        self._starred_album_names: set[str] = set()

    def sync_favorites(self, force_refresh: bool = False) -> None:
        """Navidrome APIまたはキャッシュからFavorites情報を最新化します。"""
        server_identity = f"{self._client.server_url}|{self._client.username}"
        server_hash = hashlib.sha256(server_identity.encode("utf-8")).hexdigest()[:16]
        cache_key = f"favorites_data_{server_hash}"
        cached = (
            self._cache_manager.get(cache_key)
            if self._cache_manager else None
        )

        def apply_cached_favorites() -> None:
            self._starred_song_ids = set(cached.get("songs", []))
            self._starred_artist_names = set(cached.get("artists", []))
            self._starred_album_names = set(cached.get("albums", []))

        if cached and not force_refresh:
            apply_cached_favorites()
            self._logger.info("Favorites loaded from cache.")
            return

        self._logger.info("Syncing Favorites from Navidrome API...")
        # Failed requests must not be cached as a valid empty Favorites set.
        # A forced refresh falls back to the last valid cache on API failure.
        try:
            starred = self._client.get_starred(raise_on_error=True)
        except (RuntimeError, ValueError, TypeError, AttributeError) as exc:
            if cached:
                apply_cached_favorites()
                self._logger.warning(
                    "Favorites refresh failed; using cached data: %s", exc
                )
                return
            # Existing in-memory values remain untouched if no cache is available.
            raise

        songs = [str(s.get("id")) for s in starred.get("song", []) if s.get("id")]
        artists = [s.get("name") for s in starred.get("artist", []) if s.get("name")]
        albums = [s.get("name") for s in starred.get("album", []) if s.get("name")]

        self._starred_song_ids = set(songs)
        self._starred_artist_names = set(artists)
        self._starred_album_names = set(albums)

        if self._cache_manager:
            self._cache_manager.set(
                cache_key,
                {
                    "songs": list(self._starred_song_ids),
                    "artists": list(self._starred_artist_names),
                    "albums": list(self._starred_album_names),
                },
            )

        self._logger.info(
            f"Synced Favorites: {len(self._starred_song_ids)} songs, "
            f"{len(self._starred_artist_names)} artists, {len(self._starred_album_names)} albums."
        )

    @property
    def similarity_lookup_enabled(self) -> bool:
        """Sonic similarity is opt-in by server capability, not a hard dependency."""
        return isinstance(self._client, NavidromeClient)

    def get_similar_song_ids(
        self, seed_song_ids: list[str], seed_limit: int = 3, count: int = 20
    ) -> set[str]:
        """Fetch optional sonic neighbors only when the server advertises the extension."""
        if not self.similarity_lookup_enabled or not seed_song_ids:
            return set()

        try:
            extensions = self._client.get_open_subsonic_extensions()
        except (RuntimeError, ValueError, TypeError, AttributeError, KeyError) as exc:
            self._logger.debug("Could not detect similarity extensions: %s", exc)
            return set()

        if "sonicSimilarity" not in extensions:
            return set()

        similar_ids: set[str] = set()
        for seed_id in seed_song_ids[:seed_limit]:
            try:
                for item in self._client.get_similar_songs(seed_id, count=count):
                    song_id = item.get("id")
                    if song_id:
                        similar_ids.add(str(song_id))
            except (RuntimeError, ValueError, TypeError, AttributeError, KeyError) as exc:
                self._logger.warning(
                    "Optional similar-track lookup failed for %s: %s",
                    seed_id,
                    exc,
                )
        return similar_ids

    def is_song_favorite(self, song_id: str) -> bool:
        return song_id in self._starred_song_ids

    def is_artist_favorite(self, artist_name: str) -> bool:
        return artist_name in self._starred_artist_names

    def is_album_favorite(self, album_name: str) -> bool:
        return album_name in self._starred_album_names