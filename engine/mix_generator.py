import logging
import random
import time
from datetime import datetime

from engine.factory.strategy_factory import StrategyFactory
from engine.filters.diversity_engine import DiversityEngine
from engine.pipeline.candidate_pipeline import CandidatePipeline
from engine.pipeline.refill_engine import RefillEngine
from engine.strategies.strategy_config import DailyMixConfig
from engine.reporting.report_formatter import ReportFormatter
from engine.reporting.statistics_collector import StatisticsCollector
from models.song import Song
from services.mix_history_service import MixHistoryService


class MixGenerator:
    HARD_DURATION_LIMIT = 10800

    def __init__(self, **kwargs) -> None:
        self._logger = logging.getLogger("MixGenerator")
        self._library_service = kwargs.get("library_service")
        self._history_service = kwargs.get("history_service")
        self._favorites_service = kwargs.get("favorites_service")
        self._preset_service = kwargs.get("preset_service")
        self._blacklist_service = kwargs.get("blacklist_service")
        self._mix_history_service = kwargs.get("mix_history_service") or MixHistoryService()
        self._pipeline = CandidatePipeline(
            self._favorites_service, self._mix_history_service, self._logger
        )
        self._refill_engine = RefillEngine()
        self._stats_collector = StatisticsCollector()
        self._strategy_factory = StrategyFactory()
        self._last_stats = None
        self._last_scored_list = []
        self._last_history_duplicate = False

    def generate_mix(self, preset_name: str, limit: int | None = None, **kwargs) -> list[Song]:
        start_time = time.perf_counter()
        strategy = self._strategy_factory.create(preset_name)
        limit, filter_config = self._resolve_preset_config(
            preset_name, limit, kwargs
        )
        now = datetime.now()

        if self._favorites_service:
            self._favorites_service.sync_favorites()

        raw_query = str(kwargs.get("query") or "").strip()
        all_songs_raw = self._library_service.fetch_songs(query=raw_query)
        if self._blacklist_service:
            all_songs = [
                song for song in all_songs_raw
                if not self._blacklist_service.is_blacklisted(song)
            ]
            self._logger.info(
                "Blocklist filtered: %s -> %s songs",
                len(all_songs_raw), len(all_songs)
            )
        else:
            all_songs = all_songs_raw

        history = self._history_service.fetch_history(size=2000)
        days_map = self._history_service.prepare_context(history, all_songs, now)
        # Navidrome's supported Subsonic API does not expose a playback-history
        # listing. Use per-track search3 metadata as the authoritative source.
        # An unavailable history endpoint is never interpreted as an empty history.
        playback_metadata_available, history_is_empty = (
            self._playback_metadata_status(all_songs)
        )

        adaptive_mode = bool(kwargs.get("adaptive_mode", True))
        clean_pool, scored_list, rotation_history = self._pipeline.execute(
            all_songs,
            days_map,
            now,
            preset_name,
            filter_config,
            adaptive_mode=adaptive_mode,
        )

        # search3の結果を検索結果の正本として扱う。
        # Navidrome独自の単語先頭一致・多言語検索をローカル部分一致で
        # 再判定すると、APIが返した正当な候補を誤って除外するため再フィルターしない。
        query = " ".join(raw_query.casefold().split())

        library_count = len(clean_pool)
        favorite_ratio = (
            sum(1 for song in clean_pool if song.starred) / library_count
            if library_count else 0.0
        )
        history_coverage = (
            sum(1 for song in clean_pool if song.id in days_map) / library_count
            if library_count else 0.0
        )
        context = {
            "days_since_last_play": days_map,
            "history_loaded": len(history),
            "history_available": playback_metadata_available,
            "history_empty": history_is_empty,
            "requested_limit": limit,
            "favorite_ratio": favorite_ratio,
            "history_coverage": history_coverage,
            "adaptive_mode": adaptive_mode,
            "query": query,
            **filter_config,
        }
        raw_candidates = strategy.generate(
            scored_list, days_map, limit * 2, clean_pool, context
        )
        if "Forgotten" in preset_name:
            diagnostics = context.get("forgotten_diagnostics", {})
            self._logger.info(
                "Forgotten candidates: tracks=%d known_last_played=%d "
                "unknown_last_played=%d unknown_date_played=%d "
                "unknown_date_unplayed=%d unknown_playback_metadata=%d",
                diagnostics.get("scored_tracks", len(scored_list)),
                diagnostics.get("known_last_played", 0),
                diagnostics.get("unknown_last_played", 0),
                diagnostics.get("unknown_date_played", 0),
                diagnostics.get("unknown_date_unplayed", 0),
                diagnostics.get("unknown_playback_metadata", 0),
            )

        available_album_count = len({
            song.album or "Unknown Album" for song in clean_pool
        })
        available_artist_count = len({
            song.artist or "Unknown Artist" for song in clean_pool
        })
        div_engine = DiversityEngine(
            **filter_config,
            filter_versions=True,
            target_size=limit,
            available_album_count=available_album_count,
            available_artist_count=available_artist_count,
        )
        unique_candidates = self._unique_by_id(raw_candidates)
        all_filtered = div_engine.apply(unique_candidates)

        strat_songs = (
            self._select_daily_candidates(all_filtered, limit)
            if "Daily" in preset_name
            else all_filtered[:limit]
        )
        if "Forgotten" in preset_name:
            self._logger.info(
                "Forgotten selection stages: raw=%d unique=%d "
                "after_diversity=%d initial=%d",
                len(raw_candidates),
                len(unique_candidates),
                len(all_filtered),
                len(strat_songs),
            )
        final_songs, refill_songs = self._refill_engine.refill(
            strat_songs,
            scored_list,
            limit,
            preset_name,
            days_map,
            filter_config=filter_config,
            history_available=context["history_available"],
            history_empty=context["history_empty"],
        )

        random.shuffle(final_songs)
        gen_time = int((time.perf_counter() - start_time) * 1000)
        stats_data = self._stats_collector.collect(
            preset_name, limit, all_songs, clean_pool, scored_list,
            final_songs, strat_songs, refill_songs, days_map,
            rotation_history, gen_time, context
        )

        self._last_stats = stats_data
        self._last_scored_list = scored_list
        self._logger.info("\n%s", ReportFormatter.format(stats_data))
        self._save_to_history(preset_name, now, final_songs)
        return final_songs

    def _resolve_preset_config(
        self,
        preset_name: str,
        requested_limit: int | None,
        options: dict,
    ) -> tuple[int, dict]:
        """Resolve saved preset defaults while preserving explicit call options."""
        preset = (
            self._preset_service.get(preset_name)
            if self._preset_service is not None else None
        )
        limit = requested_limit
        if limit is None:
            limit = getattr(preset, "limit", 25)
        limit = max(0, int(limit))

        def preset_value(attribute: str, default):
            return getattr(preset, attribute, default)

        filter_config = {
            "suppress_instrumental": options.get(
                "suppress_instrumental",
                preset_value("suppress_instrumental", True),
            ),
            "suppress_live": options.get(
                "suppress_live", preset_value("suppress_live", False)
            ),
            "suppress_remix": options.get(
                "suppress_remix", preset_value("suppress_remix", False)
            ),
            "suppress_demo": options.get(
                "suppress_demo", preset_value("suppress_demo", False)
            ),
            "suppress_acoustic": options.get(
                "suppress_acoustic", preset_value("suppress_acoustic", False)
            ),
            "album_level": options.get(
                "album_level", preset_value("album_diversity", "Normal")
            ),
            "artist_level": options.get(
                "artist_level", preset_value("artist_diversity", "Normal")
            ),
        }
        return limit, filter_config

    @staticmethod
    def _playback_metadata_status(songs: list[Song]) -> tuple[bool, bool]:
        """Return (available, empty) using complete per-track playback metadata coverage."""
        if not songs or not all(
            getattr(song, "play_count_known", False)
            or song.last_played is not None
            for song in songs
        ):
            return False, False

        is_empty = all(
            getattr(song, "play_count_known", False)
            and song.play_count == 0
            and song.last_played is None
            for song in songs
        )
        return True, is_empty

    @staticmethod
    def _select_daily_candidates(candidates: list[Song], limit: int) -> list[Song]:
        """Apply Daily Mix slot caps after diversity filtering, then use fallbacks."""
        if limit <= 0:
            return []

        favorite = int(limit * DailyMixConfig.RATIO_FAVORITE)
        recent = int(limit * DailyMixConfig.RATIO_RECENT)
        boost = int(limit * DailyMixConfig.RATIO_BOOST)
        past = int(limit * DailyMixConfig.RATIO_PAST)
        quotas = {
            "favorite": favorite,
            "recent": recent,
            "boost": boost,
            "play_count": past,
            "discovery": max(0, limit - favorite - recent - boost - past),
        }
        bucket_for_source = {
            "favorite": "favorite",
            "recent": "recent",
            "similarity_album": "boost",
            "similarity_artist": "boost",
            "play_count": "play_count",
            "discovery": "discovery",
        }

        selected = []
        overflow = []
        counts = {key: 0 for key in quotas}
        for song in candidates:
            bucket = bucket_for_source.get(getattr(song, "selection_source", None))
            if bucket is None or counts[bucket] >= quotas[bucket]:
                overflow.append(song)
                continue
            selected.append(song)
            counts[bucket] += 1

        if len(selected) < limit:
            selected.extend(overflow[:limit - len(selected)])
        return selected[:limit]

    def _unique_by_id(self, songs: list[Song]) -> list[Song]:
        seen, unique = set(), []
        for song in songs:
            if song.id not in seen:
                unique.append(song)
                seen.add(song.id)
        return unique

    def _save_to_history(self, preset: str, now: datetime, songs: list[Song]) -> None:
        preset_key = preset.lower().replace(" ", "_")
        song_dicts = [
            {"id": song.id, "title": song.title, "artist": song.artist}
            for song in songs
        ]
        saved = self._mix_history_service.save_mix(
            preset=preset_key, timestamp=now.isoformat(), songs=song_dicts
        )
        self._last_history_duplicate = bool(
            not saved
            and getattr(self._mix_history_service, "last_save_was_duplicate", False)
        )
        if self._last_history_duplicate:
            self._logger.info("Duplicate generated Mix was not added to history.")

    def was_last_mix_history_duplicate(self) -> bool:
        """直近の生成結果が既存履歴と重複していたかを返す。"""
        return self._last_history_duplicate
