import logging
import random

from engine.filters.album_filter import AlbumFilter
from engine.filters.artist_filter import ArtistFilter
from engine.filters.version_filter import VersionFilter
from engine.strategies.forgotten_strategy import ForgottenStrategy
from engine.strategies.strategy_config import DiscoveryMixConfig
from models.music_score import MusicScore
from models.song import Song


class RefillEngine:
    """Refill missing tracks using the same ranking and diversity rules."""

    @staticmethod
    def refill(
        current_songs: list[Song],
        scored_list: list[MusicScore],
        limit: int,
        preset_name: str,
        days_map: dict,
        filter_config: dict | None = None,
        history_available: bool = False,
        history_empty: bool = False,
    ) -> tuple[list[Song], list[Song]]:
        final_list = list(current_songs[:limit])
        if len(final_list) >= limit:
            return final_list, []

        config = filter_config or {}
        available_album_count = len({
            score.album or "Unknown Album" for score in scored_list
        })
        available_artist_count = len({
            score.artist or "Unknown Artist" for score in scored_list
        })
        version_filter = VersionFilter(config)
        album_filter = AlbumFilter(
            level=config.get("album_level", "Normal"),
            filter_versions=config.get("filter_versions", True),
            target_size=limit,
            available_album_count=available_album_count,
        )
        artist_filter = ArtistFilter(
            level=config.get("artist_level", "Normal"),
            target_size=limit,
            available_artist_count=available_artist_count,
        )
        existing_ids = {song.id for song in final_list}
        refilled_list: list[Song] = []
        forgotten_scanned = 0
        forgotten_eligible = 0
        forgotten_rejected_album = 0
        forgotten_rejected_artist = 0

        # Shuffle before the stable score sort: scores stay ranked, while ties
        # no longer inherit the Navidrome API's album/group ordering.
        ranked_scores = list(scored_list)
        random.shuffle(ranked_scores)
        if preset_name == "Favorites Mix":
            # Favorites Mix may have too few previously-played non-favorites.
            # Keep played tracks ahead of never-played discovery fallbacks.
            ranked_scores.sort(
                key=lambda item: (item.play_count == 0, -item.total_score)
            )
        else:
            ranked_scores.sort(key=lambda item: item.total_score, reverse=True)

        for music_score in ranked_scores:
            song = music_score.song
            if song.id in existing_ids:
                continue
            if version_filter.is_suppressed(song):
                continue

            if "Discovery" in preset_name:
                eligible = not song.starred and music_score.play_count < DiscoveryMixConfig.PLAY_COUNT_THRESHOLD_INITIAL
                source_tag = "discovery"
            elif "Forgotten" in preset_name:
                forgotten_scanned += 1
                eligible = ForgottenStrategy.is_eligible(music_score, days_map)
                source_tag = (
                    "forgotten_favorite" if song.starred else "recent"
                )
            else:
                # Bootstrap never-played tracks only when complete per-track
                # playback metadata is available. An unsupported/failed history
                # listing must never be mistaken for a confirmed empty library.
                allow_unplayed_fallback = (
                    preset_name == "Favorites Mix"
                    or (
                        history_available
                        and (
                            history_empty
                            or preset_name == "Daily Mix"
                        )
                    )
                )
                eligible = not song.starred and (
                    music_score.play_count >= 1
                    or (allow_unplayed_fallback and music_score.play_count == 0)
                )
                source_tag = "discovery"

            if not eligible:
                continue
            if "Forgotten" in preset_name:
                forgotten_eligible += 1

            # Reject a refill candidate if it would displace an existing selection.
            trial_list = final_list + [song]
            trial_ids = [item.id for item in trial_list]
            if [item.id for item in album_filter.apply(trial_list)] != trial_ids:
                if "Forgotten" in preset_name:
                    forgotten_rejected_album += 1
                continue
            if [item.id for item in artist_filter.apply(trial_list)] != trial_ids:
                if "Forgotten" in preset_name:
                    forgotten_rejected_artist += 1
                continue

            song.selection_source = source_tag
            final_list.append(song)
            refilled_list.append(song)
            existing_ids.add(song.id)
            if len(final_list) >= limit:
                break

        if "Forgotten" in preset_name:
            logging.getLogger(__name__).info(
                "Forgotten refill: scanned=%d eligible=%d "
                "rejected_album=%d rejected_artist=%d added=%d",
                forgotten_scanned,
                forgotten_eligible,
                forgotten_rejected_album,
                forgotten_rejected_artist,
                len(refilled_list),
            )

        return final_list, refilled_list
