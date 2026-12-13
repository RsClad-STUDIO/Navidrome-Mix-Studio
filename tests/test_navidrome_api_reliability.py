import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from api.navidrome_client import NavidromeClient
from engine.pipeline.candidate_pipeline import CandidatePipeline
from models.song import Song
from services.favorites_service import FavoritesService


class NavidromeApiReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.client = NavidromeClient(
            "https://navidrome.example", "user", "api-key"
        )

    def test_search3_requests_only_song_entities(self):
        self.client._request = Mock(return_value={"searchResult3": {"song": []}})
        self.client.search_songs(query="ambient")
        params = self.client._request.call_args.args[1]
        self.assertEqual(params["artistCount"], "0")
        self.assertEqual(params["albumCount"], "0")

    def test_history_listing_is_explicitly_unsupported(self):
        self.client._request = Mock()
        with self.assertRaisesRegex(NotImplementedError, "playCount/played"):
            self.client.get_history()
        self.client._request.assert_not_called()

    def test_starred_strict_mode_propagates_api_failure(self):
        self.client._request = Mock(side_effect=RuntimeError("API unavailable"))
        with self.assertRaisesRegex(RuntimeError, "API unavailable"):
            self.client.get_starred(raise_on_error=True)
        self.client._request.assert_called_once_with(
            "getStarred", raise_on_error=True
        )

    def test_album_listing_pages_until_short_page(self):
        first = [{"id": "album-" + str(i)} for i in range(500)]
        second = [{"id": "album-500"}]
        self.client._request = Mock(side_effect=[
            {"albumList2": {"album": first}},
            {"albumList2": {"album": second}},
        ])
        albums = self.client.get_albums()
        self.assertEqual(len(albums), 501)
        self.assertEqual(
            [call.args[1]["offset"] for call in self.client._request.call_args_list],
            ["0", "500"],
        )
        self.assertTrue(all(call.kwargs["raise_on_error"] for call in self.client._request.call_args_list))

    def test_favorites_api_failure_does_not_cache_empty_result(self):
        cache = Mock()
        cache.get.return_value = None
        client = Mock()
        client.server_url = "https://navidrome.example"
        client.username = "user"
        client.get_starred.side_effect = RuntimeError("API unavailable")
        service = FavoritesService(client, cache)

        with self.assertRaisesRegex(RuntimeError, "API unavailable"):
            service.sync_favorites()

        client.get_starred.assert_called_once_with(raise_on_error=True)
        cache.set.assert_not_called()

    def test_forced_favorites_refresh_falls_back_to_last_valid_cache(self):
        cache = Mock()
        cache.get.return_value = {
            "songs": ["cached-song"],
            "artists": ["Cached Artist"],
            "albums": ["Cached Album"],
        }
        client = Mock()
        client.server_url = "https://navidrome.example"
        client.username = "user"
        client.get_starred.side_effect = RuntimeError("API unavailable")
        service = FavoritesService(client, cache)

        service.sync_favorites(force_refresh=True)

        self.assertTrue(service.is_song_favorite("cached-song"))
        self.assertTrue(service.is_artist_favorite("Cached Artist"))
        self.assertTrue(service.is_album_favorite("Cached Album"))
        cache.set.assert_not_called()

    def test_favorites_failure_preserves_existing_in_memory_values(self):
        client = Mock()
        client.server_url = "https://navidrome.example"
        client.username = "user"
        client.get_starred.side_effect = RuntimeError("API unavailable")
        service = FavoritesService(client)
        service._starred_song_ids = {"known-favorite"}

        with self.assertRaises(RuntimeError):
            service.sync_favorites()

        self.assertEqual(service._starred_song_ids, {"known-favorite"})

    def test_playlist_creation_uses_form_post_not_get(self):
        payload = {"subsonic-response": {
            "status": "ok", "playlist": {"id": "playlist-1"}
        }}
        with patch.object(self.client._session, "post") as post:
            post.return_value.raise_for_status.return_value = None
            post.return_value.json.return_value = payload
            result = self.client.create_playlist("Daily Mix", ["one", "two"])
        self.assertEqual(result["id"], "playlist-1")
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://navidrome.example/rest/createPlaylist")
        self.assertIn(("songId", "one"), kwargs["data"])
        self.assertIn(("songId", "two"), kwargs["data"])
        self.assertNotIn("api-key", args[0])
        self.assertIn(("u", "user"), kwargs["data"])
        self.assertIn(("p", "api-key"), kwargs["data"])

    def test_playlist_update_uses_post_with_playlist_id(self):
        payload = {"subsonic-response": {"status": "ok"}}
        with patch.object(self.client._session, "post") as post:
            post.return_value.raise_for_status.return_value = None
            post.return_value.json.return_value = payload
            result = self.client.update_playlist("playlist-9", "Daily Mix", ["one"])
        self.assertEqual(result, {"id": "playlist-9", "name": "Daily Mix"})
        post.assert_called_once()
        self.assertIn(("playlistId", "playlist-9"), post.call_args.kwargs["data"])
        self.assertIn(("songId", "one"), post.call_args.kwargs["data"])

    def test_open_subsonic_extension_selects_sonic_similarity(self):
        self.client._request = Mock(side_effect=[
            {"openSubsonicExtensions": {"extension": {"name": "sonicSimilarity", "versions": ["1.0.0"]}}},
            {"similarTracks": {"song": {"id": "similar-1"}}},
        ])
        result = self.client.get_similar_songs("seed-1")
        self.assertEqual(result, [{"id": "similar-1"}])
        self.assertEqual(
            self.client._request.call_args_list[1].args[0],
            "getSonicSimilarTracks",
        )

    def test_similarity_lookup_is_skipped_without_advertised_extension(self):
        client = NavidromeClient("https://navidrome.example", "user", "key")
        client.get_open_subsonic_extensions = Mock(return_value={"formPost"})
        client.get_similar_songs = Mock(return_value=[{"id": "should-not-be-used"}])
        favorites = FavoritesService(client)

        self.assertEqual(
            favorites.get_similar_song_ids(["favorite-seed"]),
            set(),
        )
        client.get_similar_songs.assert_not_called()

    def test_candidate_pipeline_uses_sonic_similarity_when_advertised(self):
        client = NavidromeClient("https://navidrome.example", "user", "key")
        client.get_open_subsonic_extensions = Mock(
            return_value={"sonicSimilarity"}
        )
        client.get_similar_songs = Mock(
            return_value=[{"id": "related-song"}]
        )
        favorites = FavoritesService(client)
        favorites._starred_song_ids = {"favorite-seed"}

        seed = Song(
            id="favorite-seed", title="Seed", artist="Seed Artist",
            play_count=4,
        )
        related = Song(
            id="related-song", title="Related", artist="Other Artist",
            play_count=2,
        )
        pipeline = CandidatePipeline(
            favorites,
            SimpleNamespace(get_song_occurrence_counts=lambda preset: {}),
            None,
        )

        _, scores, _ = pipeline.execute(
            [seed, related],
            {},
            datetime.now(),
            "Daily Mix",
            {},
        )

        related_score = next(score for score in scores if score.song_id == "related-song")
        self.assertTrue(related.similarity_hint)
        self.assertEqual(related_score.similarity_score, 100.0)
        client.get_similar_songs.assert_called_once_with("favorite-seed", count=20)

    def test_similar_song_api_uses_standard_endpoint_without_sonic_extension(self):
        self.client._request = Mock(side_effect=[
            {"openSubsonicExtensions": {"extension": [
                {"name": "formPost", "versions": [1]}
            ]}},
            {"similarSongs2": {"song": [{"id": "similar-standard"}]}},
        ])
        result = self.client.get_similar_songs("seed-2")
        self.assertEqual(result, [{"id": "similar-standard"}])
        self.assertEqual(
            self.client._request.call_args_list[1].args[0],
            "getSimilarSongs2",
        )

    def test_similar_song_api_returns_empty_for_invalid_request(self):
        self.client._request = Mock()
        self.assertEqual(self.client.get_similar_songs("", count=20), [])
        self.assertEqual(self.client.get_similar_songs("seed", count=0), [])
        self.client._request.assert_not_called()

    def test_song_model_preserves_extended_navidrome_metadata(self):
        song = Song.from_dict({
            "id": "song-1",
            "title": "Track",
            "artist": "Artist",
            "artistId": "artist-1",
            "albumId": "album-1",
            "albumArtist": "Album Artist",
            "albumArtistId": "album-artist-1",
            "artists": [{"name": "Artist"}, {"name": "Guest"}],
            "genres": [{"name": "Electronic"}, {"name": "Ambient"}],
            "moods": ["Calm", "Dreamy"],
            "bpm": "120",
            "musicBrainzId": "recording-1",
            "musicBrainzArtistId": "mb-artist-1",
            "musicBrainzAlbumId": "mb-album-1",
            "musicBrainzTrackId": "mb-track-1",
            "playCount": 0,
        })
        self.assertTrue(song.play_count_known)
        self.assertEqual(song.artist_id, "artist-1")
        self.assertEqual(song.album_id, "album-1")
        self.assertEqual(song.artist_names, ["Artist", "Guest"])
        self.assertEqual(song.genres, ["Electronic", "Ambient"])
        self.assertEqual(song.moods, ["Calm", "Dreamy"])
        self.assertEqual(song.bpm, 120)
        self.assertEqual(song.musicbrainz_track_id, "mb-track-1")

    def test_missing_play_count_is_marked_unknown(self):
        song = Song.from_dict({"id": "song-2", "title": "Track", "artist": "Artist"})
        self.assertEqual(song.play_count, 0)
        self.assertFalse(song.play_count_known)

    def test_invalid_play_count_values_are_marked_unknown_not_confirmed_zero(self):
        invalid_values = ("not-a-number", -1, 1.5, True)
        for value in invalid_values:
            with self.subTest(value=value):
                song = Song.from_dict({
                    "id": "song-invalid",
                    "title": "Track",
                    "artist": "Artist",
                    "playCount": value,
                })
                self.assertEqual(song.play_count, 0)
                self.assertFalse(song.play_count_known)


if __name__ == "__main__":
    unittest.main()
