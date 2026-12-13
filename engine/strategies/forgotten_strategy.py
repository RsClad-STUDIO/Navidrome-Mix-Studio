from typing import Any

from models.music_score import MusicScore
from models.song import Song

from .base_strategy import BaseStrategy
from .strategy_config import ForgottenMixConfig


class ForgottenStrategy(BaseStrategy):
    """Select previously played tracks whose last-played age is known."""

    @staticmethod
    def is_eligible(score: MusicScore, days_map: dict[str, int]) -> bool:
        """Return whether a track meets the Forgotten Favorites age/play rules.

        A missing last-played age is unknown, not evidence that a track is old.
        For favorites, a known last-played entry itself proves prior playback.
        Non-favorites must additionally meet the configured play-count minimum.
        """
        days_since = days_map.get(score.song_id)
        if days_since is None:
            return False

        if score.song.starred:
            return days_since > ForgottenMixConfig.RECENT_DAYS_LIMIT

        return (
            score.play_count >= ForgottenMixConfig.PLAY_COUNT_MIN
            and days_since > ForgottenMixConfig.NON_FAVORITE_DAYS_LIMIT
        )

    def generate(
        self,
        scored_list: list[MusicScore],
        days_map: dict[str, int],
        limit: int,
        clean_pool: list[Song],
        context: dict[str, Any],
    ) -> list[Song]:
        favorite_candidates = [
            score for score in scored_list
            if score.song.starred and self.is_eligible(score, days_map)
        ]
        non_favorite_candidates = [
            score for score in scored_list
            if not score.song.starred and self.is_eligible(score, days_map)
        ]

        context["forgotten_diagnostics"] = {
            "scored_tracks": len(scored_list),
            "unknown_last_played": sum(
                score.song_id not in days_map for score in scored_list
            ),
            "eligible_favorites": len(favorite_candidates),
            "eligible_non_favorites": len(non_favorite_candidates),
        }

        # Prefer forgotten favorites, then fill remaining slots with played
        # non-favorites. Both groups require a known last-played age.
        favorite_candidates.sort(
            key=lambda score: days_map[score.song_id], reverse=True
        )
        non_favorite_candidates.sort(
            key=lambda score: days_map[score.song_id], reverse=True
        )

        selected = []
        for score in favorite_candidates[:limit]:
            score.song.selection_source = "forgotten_favorite"
            selected.append(score.song)

        remaining = max(0, limit - len(selected))
        for score in non_favorite_candidates[:remaining]:
            score.song.selection_source = "recent"
            selected.append(score.song)

        return selected
