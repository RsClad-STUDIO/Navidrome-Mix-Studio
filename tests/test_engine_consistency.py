import unittest
from unittest.mock import patch

from engine.filters.album_filter import AlbumFilter
from engine.mix_generator import MixGenerator
from engine.non_favorite_recommender import NonFavoriteRecommender
from engine.pipeline.refill_engine import RefillEngine
from engine.strategies.daily_strategy import DailyStrategy
from engine.strategies.discovery_strategy import DiscoveryStrategy
from engine.strategies.favorites_strategy import FavoritesStrategy
from models.music_score import MusicScore
from models.song import Song


class EngineConsistencyTests(unittest.TestCase):
    @staticmethod
    def make_score(song: Song, score: float = 100.0) -> MusicScore:
        return MusicScore(
            song_id=song.id,
            title=song.title,
            artist=song.artist,
            album=song.album,
            play_count=song.play_count,
            song=song,
            total_score=score,
        )

    def test_daily_mix_uses_requested_limit_for_slot_ratios_and_oversamples_after_primary_slots(self):
        scores = []
        days_map = {}

        for index in range(500):
            song = Song(
                id=f"discovery-{index}",
                title=f"Discovery {index}",
                artist=f"Discovery Artist {index}",
                album=f"Discovery Album {index}",
                play_count=1,
            )
            scores.append(self.make_score(song, 1000 - index))
            days_map[song.id] = 90

        for index in range(20):
            song = Song(
                id=f"favorite-{index}",
                title=f"Favorite {index}",
                artist="Core Artist",
                album=f"Favorite Album {index}",
                starred=True,
                play_count=5,
            )
            scores.append(self.make_score(song, 500 - index))

        for index in range(20):
            song = Song(
                id=f"recent-{index}",
                title=f"Recent {index}",
                artist=f"Recent Artist {index}",
                album=f"Recent Album {index}",
                play_count=3,
            )
            scores.append(self.make_score(song, 400 - index))
            days_map[song.id] = 10

        for index in range(20):
            song = Song(
                id=f"boost-{index}",
                title=f"Boost {index}",
                artist="Core Artist",
                album=f"Boost Album {index}",
                play_count=2,
            )
            scores.append(self.make_score(song, 300 - index))
            days_map[song.id] = 40

        for index in range(20):
            song = Song(
                id=f"past-{index}",
                title=f"Past {index}",
                artist=f"Past Artist {index}",
                album=f"Past Album {index}",
                play_count=20,
            )
            scores.append(self.make_score(song, 200 - index))
            days_map[song.id] = 90

        generated = DailyStrategy().generate(
            scores,
            days_map,
            50,
            [item.song for item in scores],
            {"requested_limit": 25},
        )

        primary = generated[:25]
        counts = {}
        for song in primary:
            counts[song.selection_source] = counts.get(song.selection_source, 0) + 1

        self.assertEqual(counts, {
            "favorite": 8,
            "recent": 7,
            "similarity_artist": 4,
            "play_count": 3,
            "discovery": 3,
        })
        self.assertGreater(len(generated), 25)
        self.assertLessEqual(len(generated), 50)

    def test_daily_mix_enforces_slot_caps_after_diversity_filtering(self):
        candidates = []
        sources = (
            ("favorite", 20),
            ("recent", 20),
            ("similarity_artist", 20),
            ("similarity_album", 20),
            ("play_count", 20),
            ("discovery", 20),
        )
        for source, count in sources:
            for index in range(count):
                song = Song(
                    id=f"{source}-{index}",
                    title=f"{source} {index}",
                    artist=f"{source} Artist {index}",
                )
                song.selection_source = source
                candidates.append(song)

        selected = MixGenerator._select_daily_candidates(candidates, 25)
        counts = {}
        for song in selected:
            source = song.selection_source
            bucket = "boost" if source.startswith("similarity_") else source
            counts[bucket] = counts.get(bucket, 0) + 1

        self.assertEqual(len(selected), 25)
        self.assertEqual(counts, {
            "favorite": 8,
            "recent": 7,
            "boost": 4,
            "play_count": 3,
            "discovery": 3,
        })

    def test_favorites_mix_calculates_favorite_quota_from_final_limit(self):
        favorites = [
            Song(
                id=f"favorite-{index}",
                title=f"Favorite {index}",
                artist=f"Favorite Artist {index}",
                starred=True,
            )
            for index in range(30)
        ]
        recommendations = [
            Song(
                id=f"recommendation-{index}",
                title=f"Recommendation {index}",
                artist=f"Recommendation Artist {index}",
                play_count=2,
            )
            for index in range(40)
        ]
        with patch.object(
            NonFavoriteRecommender,
            "get_recommendations",
            return_value=(recommendations, {}),
        ) as recommender:
            generated = FavoritesStrategy().generate(
                [self.make_score(song) for song in favorites + recommendations],
                {},
                50,
                favorites + recommendations,
                {"requested_limit": 25},
            )

        self.assertEqual(sum(song.starred for song in generated[:25]), 20)
        self.assertEqual(recommender.call_args.args[2], 30)

    def test_discovery_mix_applies_similarity_cap_to_final_limit_and_excludes_unknown_counts(self):
        favorite = Song(
            id="favorite",
            title="Favorite",
            artist="Favorite Artist",
            starred=True,
        )
        similar = [
            Song(
                id=f"similar-{index}",
                title=f"Similar {index}",
                artist="Favorite Artist",
                play_count=1,
            )
            for index in range(20)
        ]
        discoveries = [
            Song(
                id=f"new-{index}",
                title=f"New {index}",
                artist=f"New Artist {index}",
                play_count=1,
            )
            for index in range(100)
        ]
        unknown = Song(
            id="unknown-count",
            title="Unknown Count",
            artist="Unknown Artist",
            play_count=0,
            play_count_known=False,
        )
        recs = similar + discoveries

        with patch.object(
            NonFavoriteRecommender,
            "get_recommendations",
            return_value=(recs, {"scanned": len(recs), "inserted": len(recs)}),
        ) as recommender:
            generated = DiscoveryStrategy().generate(
                [self.make_score(song) for song in [favorite, *similar, *discoveries, unknown]],
                {},
                50,
                [favorite, *similar, *discoveries, unknown],
                {"requested_limit": 25},
            )

        similar_sources = {"similarity", "similarity_artist", "similarity_album"}
        self.assertEqual(
            sum(song.selection_source in similar_sources for song in generated[:25]),
            10,
        )
        self.assertNotIn(unknown, recommender.call_args.args[0])

    def test_refill_never_treats_unknown_play_count_as_zero(self):
        current = Song(
            id="current",
            title="Current",
            artist="Current Artist",
            album="Current Album",
            play_count=1,
        )
        unknown = Song(
            id="unknown",
            title="Unknown",
            artist="Unknown Artist",
            album="Unknown Album",
            play_count=0,
            play_count_known=False,
        )
        scores = [self.make_score(current), self.make_score(unknown)]

        for preset, options in (
            ("Discovery Mix", {}),
            ("Favorites Mix", {}),
            ("Daily Mix", {"history_available": True, "history_empty": True}),
        ):
            with self.subTest(preset=preset):
                final, refilled = RefillEngine.refill(
                    [current],
                    scores,
                    2,
                    preset,
                    {},
                    filter_config={},
                    **options,
                )
                self.assertEqual(final, [current])
                self.assertEqual(refilled, [])

    def test_refill_still_accepts_confirmed_zero_play_count_tracks(self):
        current = Song(
            id="current",
            title="Current",
            artist="Current Artist",
            album="Current Album",
            play_count=1,
        )
        confirmed_zero = Song(
            id="confirmed-zero",
            title="Confirmed Zero",
            artist="New Artist",
            album="New Album",
            play_count=0,
            play_count_known=True,
        )
        scores = [self.make_score(current), self.make_score(confirmed_zero)]

        cases = (
            ("Discovery Mix", {}),
            ("Favorites Mix", {}),
            ("Daily Mix", {"history_available": True, "history_empty": True}),
        )
        for preset, options in cases:
            with self.subTest(preset=preset):
                final, refilled = RefillEngine.refill(
                    [current],
                    scores,
                    2,
                    preset,
                    {},
                    filter_config={},
                    **options,
                )
                self.assertEqual(final, [current, confirmed_zero])
                self.assertEqual(refilled, [confirmed_zero])

    def test_album_filter_keeps_same_title_by_different_artists(self):
        first = Song(
            id="artist-a",
            title="Intro",
            artist="Artist A",
            album="Album A",
        )
        second = Song(
            id="artist-b",
            title="Intro",
            artist="Artist B",
            album="Album B",
        )
        same_artist_version = Song(
            id="artist-a-live",
            title="Intro (Live)",
            artist="Artist A",
            album="Album C",
        )

        result = AlbumFilter(
            filter_versions=True,
            target_size=10,
            available_album_count=3,
        ).apply([first, second, same_artist_version])

        self.assertEqual(result, [first, second])


if __name__ == "__main__":
    unittest.main()
