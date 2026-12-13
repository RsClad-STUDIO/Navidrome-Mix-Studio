import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from engine.factory.strategy_factory import StrategyFactory
from engine.mix_generator import MixGenerator
from engine.non_favorite_recommender import NonFavoriteRecommender
from engine.pipeline.candidate_pipeline import CandidatePipeline
from engine.pipeline.purge_engine import PurgeEngine
from engine.reporting.statistics_collector import StatisticsCollector
from engine.scoring.recent_score import RecentScore
from engine.scoring.recommendation_scorer import RecommendationScorer
from engine.strategies.daily_strategy import DailyStrategy
from engine.strategies.discovery_strategy import DiscoveryStrategy
from gui.pages.mix_page import MixPage
from gui.pages.statistics.report_tab import ReportTab
from models.mix_preset import MixPreset
from models.music_score import MusicScore
from models.song import Song
from services.preset_service import PresetService
from services.scheduler_service import SchedulerService


class EngineAuditFollowupTests(unittest.TestCase):
    @staticmethod
    def score(song: Song, total: float = 100.0) -> MusicScore:
        return MusicScore(
            song_id=song.id,
            title=song.title,
            artist=song.artist,
            album=song.album,
            play_count=song.play_count,
            song=song,
            total_score=total,
        )

    def test_daily_does_not_treat_unknown_dates_as_old_for_recent_boost_or_past(self):
        favorite = Song(
            id="favorite",
            title="Favorite",
            artist="Core Artist",
            album="Core Album",
            starred=True,
            play_count=2,
        )
        unknown_date = Song(
            id="unknown-date",
            title="Unknown Date",
            artist="Core Artist",
            album="Other Album",
            play_count=40,
            last_played=None,
        )
        generated = DailyStrategy().generate(
            [self.score(favorite, 100), self.score(unknown_date, 99)],
            {},
            2,
            [favorite, unknown_date],
            {"requested_limit": 1},
        )
        self.assertNotIn(unknown_date, generated)

    def test_recent_score_gives_no_recency_bonus_when_date_is_unknown(self):
        song = Song(id="unknown", title="Unknown", artist="Artist")
        self.assertEqual(
            RecentScore().calculate(song, days_since_last_play=None),
            0.0,
        )
        self.assertEqual(
            RecentScore().calculate(song, days_since_last_play=0),
            100.0,
        )

    def test_recommendation_scorer_uses_only_known_dates_and_classifies_similarity_sources(self):
        favorite = Song(
            id="favorite",
            title="Favorite",
            artist="Artist A",
            album="Album A",
            starred=True,
        )
        artist_match = Song(
            id="artist-match",
            title="Artist Match",
            artist="Artist A",
            album="Different Album",
            play_count=1,
        )
        album_match = Song(
            id="album-match",
            title="Album Match",
            artist="Artist B",
            album="Album A",
            play_count=1,
        )
        hinted_match = Song(
            id="hint-match",
            title="Hint Match",
            artist="Artist C",
            album="Album C",
            play_count=1,
            similarity_hint=True,
        )
        unknown_date = Song(
            id="unknown-date",
            title="Unknown Date",
            artist="Artist D",
            album="Album D",
            play_count=1,
        )
        known_recent = Song(
            id="known-recent",
            title="Known Recent",
            artist="Artist E",
            album="Album E",
            play_count=1,
        )

        with patch("engine.scoring.recommendation_scorer.random.uniform", return_value=0):
            ranked = RecommendationScorer.rank(
                [artist_match, album_match, hinted_match, unknown_date, known_recent],
                [favorite],
                10,
                {
                    "discovery_mode": True,
                    "adaptive_mode": False,
                    "days_since_last_play": {"known-recent": 0},
                },
            )

        sources = {song.id: song.selection_source for song in ranked}
        self.assertEqual(sources["artist-match"], "similarity_artist")
        self.assertEqual(sources["album-match"], "similarity_album")
        self.assertEqual(sources["hint-match"], "similarity")
        self.assertEqual(sources["unknown-date"], "discovery")
        self.assertLess(ranked.index(known_recent), ranked.index(unknown_date))

    def test_discovery_similarity_cap_counts_artist_album_and_hint_matches(self):
        favorite = Song(
            id="favorite",
            title="Favorite",
            artist="Favorite Artist",
            album="Favorite Album",
            starred=True,
        )
        similar_artist = [
            Song(
                id=f"artist-{i}",
                title=f"Artist Similar {i}",
                artist="Favorite Artist",
                album=f"Artist Album {i}",
                play_count=1,
            )
            for i in range(4)
        ]
        similar_album = [
            Song(
                id=f"album-{i}",
                title=f"Album Similar {i}",
                artist=f"Album Artist {i}",
                album="Favorite Album",
                play_count=1,
            )
            for i in range(4)
        ]
        similar_hint = [
            Song(
                id=f"hint-{i}",
                title=f"Hint Similar {i}",
                artist=f"Hint Artist {i}",
                album=f"Hint Album {i}",
                play_count=1,
                similarity_hint=True,
            )
            for i in range(4)
        ]
        discoveries = [
            Song(
                id=f"discovery-{i}",
                title=f"Discovery {i}",
                artist=f"Discovery Artist {i}",
                album=f"Discovery Album {i}",
                play_count=1,
            )
            for i in range(100)
        ]
        unknown_count = Song(
            id="unknown-count",
            title="Unknown Count",
            artist="Unknown Artist",
            play_count=0,
            play_count_known=False,
        )
        recommendations = similar_artist + similar_album + similar_hint + discoveries

        with patch.object(
            NonFavoriteRecommender,
            "get_recommendations",
            return_value=(recommendations, {}),
        ) as recommender:
            generated = DiscoveryStrategy().generate(
                [self.score(song) for song in [favorite, *recommendations, unknown_count]],
                {},
                50,
                [favorite, *recommendations, unknown_count],
                {"requested_limit": 25},
            )

        similar_sources = {"similarity", "similarity_artist", "similarity_album"}
        self.assertEqual(
            sum(song.selection_source in similar_sources for song in generated[:25]),
            10,
        )
        self.assertNotIn(unknown_count, recommender.call_args.args[0])

    def test_statistics_utilization_matches_daily_recent_and_past_rules(self):
        recent_30 = Song(id="recent-30", title="Recent 30", artist="A", album="A1", play_count=1)
        recent_31 = Song(id="recent-31", title="Recent 31", artist="B", album="B1", play_count=1)
        past_61 = Song(id="past-61", title="Past 61", artist="C", album="C1", play_count=15)
        past_unknown = Song(id="past-unknown", title="Past Unknown", artist="D", album="D1", play_count=20)
        high_but_recent = Song(id="high-recent", title="High Recent", artist="E", album="E1", play_count=50)
        songs = [recent_30, recent_31, past_61, past_unknown, high_but_recent]
        scores = [self.score(song) for song in songs]
        stats = StatisticsCollector().collect(
            "Daily Mix",
            2,
            songs,
            songs,
            scores,
            [recent_30, past_61],
            [recent_30, past_61],
            [],
            {
                "recent-30": 30,
                "recent-31": 31,
                "past-61": 61,
                "high-recent": 10,
            },
            {},
            0,
            {},
        )
        rows = {row.label: row for row in stats.utilization}
        self.assertEqual((rows["Recent"].candidates, rows["Recent"].used), (1, 1))
        self.assertEqual((rows["Past"].candidates, rows["Past"].used), (1, 1))

    def test_report_tab_maps_all_active_source_tags_and_forgotten_recent_contextually(self):
        self.assertEqual(
            ReportTab.source_label_key("forgotten_favorite", "Forgotten Favorites"),
            "strategy.method.favorite",
        )
        self.assertEqual(
            ReportTab.source_label_key("recent", "Forgotten Favorites"),
            "strategy.method.forgotten",
        )
        self.assertEqual(
            ReportTab.source_label_key("similarity", "Discovery Mix"),
            "strategy.method.similarity",
        )
        self.assertEqual(
            ReportTab.source_label_key("play_count", "Daily Mix"),
            "strategy.method.play_count",
        )

    def test_diversity_display_uses_mix_capacity_not_library_pool_or_requested_limit(self):
        stats = SimpleNamespace(
            diversity=SimpleNamespace(
                unique_artists=7,
                total_artists=9,
                unique_albums=8,
                total_albums=10,
            ),
            pool_count=6000,
            limit=25,
        )
        self.assertEqual(ReportTab.format_artist_diversity(stats), "(7 / 9)")
        self.assertEqual(ReportTab.format_album_diversity(stats), "(8 / 10)")

    def test_diversity_capacity_uses_post_purge_candidate_pool(self):
        eligible = [
            Song(id="eligible-1", title="One", artist="Artist A", album="Album A"),
            Song(id="eligible-2", title="Two", artist="Artist A", album="Album A"),
        ]
        purged = [
            Song(id="purged-1", title="Three", artist="Artist B", album="Album B"),
            Song(id="purged-2", title="Four", artist="Artist C", album="Album C"),
        ]
        scores = [self.score(song) for song in eligible]
        stats = StatisticsCollector().collect(
            "Daily Mix",
            2,
            eligible + purged,
            eligible,
            scores,
            eligible,
            eligible,
            [],
            {},
            {},
            0,
            {},
        )
        self.assertEqual(stats.diversity.total_artists, 1)
        self.assertEqual(stats.diversity.total_albums, 1)
        self.assertEqual(stats.diversity.ratio_artist, 100.0)
        self.assertEqual(stats.diversity.ratio_album, 100.0)

    def test_live_filter_does_not_exclude_long_non_live_tracks(self):
        long_non_live = Song(
            id="long",
            title="Long Ambient Composition",
            artist="Composer",
            album="Ambient Works",
            duration=1900,
        )
        live_track = Song(
            id="live",
            title="Concert Recording (Live)",
            artist="Band",
            album="Live Album",
            duration=240,
        )
        self.assertFalse(PurgeEngine.should_purge(long_non_live, {"suppress_live": True}))
        self.assertTrue(PurgeEngine.should_purge(live_track, {"suppress_live": True}))

    def test_strategy_factory_ui_and_scheduler_share_exact_supported_preset_names(self):
        expected = (
            "Daily Mix",
            "Favorites Mix",
            "Discovery Mix",
            "Forgotten Favorites",
        )
        self.assertEqual(StrategyFactory.PRESET_NAMES, expected)
        self.assertEqual(MixPage.STRATEGIES, list(expected))
        self.assertEqual(SchedulerService.SUPPORTED_PRESETS, frozenset(expected))
        for name in expected:
            self.assertIsNotNone(StrategyFactory.create(name))
        with self.assertRaises(ValueError):
            StrategyFactory.create("Daily Mix typo")
        with self.assertRaises(ValueError):
            MixGenerator().generate_mix("Daily Mix typo")

    def test_preset_service_hides_unsupported_legacy_entries_without_rewriting_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "presets.json"
            original = [
                {"name": "Daily Mix", "mix_type": "Recent"},
                {"name": "Decade Mix", "mix_type": "Era"},
            ]
            path.write_text(json.dumps(original), encoding="utf-8")
            service = PresetService(filepath=str(path))

            self.assertEqual([preset.name for preset in service.get_all()], ["Daily Mix"])
            self.assertIsNone(service.get("Decade Mix"))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), original)
            with self.assertRaises(ValueError):
                service.save_preset(MixPreset(name="Decade Mix"))

    def test_default_presets_include_all_supported_strategies_and_no_decade(self):
        with tempfile.TemporaryDirectory() as directory:
            service = PresetService(filepath=str(Path(directory) / "missing.json"))
            names = {preset.name for preset in service.get_all()}
        self.assertEqual(names, set(StrategyFactory.PRESET_NAMES))
        self.assertNotIn("Decade Mix", names)

    def test_candidate_pipeline_uses_favorite_scoring_profile_only_for_favorites_mix(self):
        class Favorites:
            @staticmethod
            def is_song_favorite(_song_id):
                return False

        class History:
            @staticmethod
            def get_song_occurrence_counts(preset):
                return {}

        expected_profiles = {
            "Daily Mix": "Balanced",
            "Favorites Mix": "Favorite",
            "Discovery Mix": "Balanced",
            "Forgotten Favorites": "Balanced",
        }
        for preset, expected in expected_profiles.items():
            with self.subTest(preset=preset):
                song = Song(id="song", title="Song", artist="Artist", album="Album")
                with patch("engine.pipeline.candidate_pipeline.ScoringCalculator") as calculator:
                    calculator.return_value.calculate_components.return_value = {
                        "recency_score": 0.0,
                        "popularity_score": 0.0,
                        "favorite_score": 0.0,
                        "similarity_score": 0.0,
                        "random_score": 0.0,
                        "total_score": 10.0,
                    }
                    CandidatePipeline(Favorites(), History(), Mock()).execute(
                        [song],
                        {},
                        datetime.now(),
                        preset,
                        {},
                        adaptive_mode=False,
                    )
                self.assertEqual(calculator.call_args.kwargs["mix_type"], expected)


if __name__ == "__main__":
    unittest.main()
