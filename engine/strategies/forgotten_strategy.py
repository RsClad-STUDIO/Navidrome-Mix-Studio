from typing import Any

from models.music_score import MusicScore
from models.song import Song

from .base_strategy import BaseStrategy


class ForgottenStrategy(BaseStrategy):
    """Select tracks in order of time since their last known playback."""

    @staticmethod
    def sort_key(score: MusicScore, days_map: dict[str, int]) -> tuple:
        """Rank known dates first, then progressively less certain metadata."""
        days_since = days_map.get(score.song_id)
        play_count_known = getattr(score.song, "play_count_known", False)

        if days_since is not None:
            play_count_key = score.play_count if play_count_known else float("inf")
            return (0, -days_since, play_count_key, score.song_id)

        if play_count_known and score.play_count > 0:
            return (1, score.play_count, score.song_id)
        if play_count_known and score.play_count == 0:
            return (2, 0, score.song_id)
        return (3, 0, score.song_id)

    def generate(
        self,
        scored_list: list[MusicScore],
        days_map: dict[str, int],
        limit: int,
        clean_pool: list[Song],
        context: dict[str, Any],
    ) -> list[Song]:
        ranked_scores = sorted(
            scored_list,
            key=lambda score: self.sort_key(score, days_map),
        )

        context["forgotten_diagnostics"] = {
            "scored_tracks": len(scored_list),
            "unknown_last_played": sum(
                score.song_id not in days_map for score in scored_list
            ),
            "known_last_played": sum(
                score.song_id in days_map for score in scored_list
            ),
            "unknown_date_played": sum(
                score.song_id not in days_map
                and getattr(score.song, "play_count_known", False)
                and score.play_count > 0
                for score in scored_list
            ),
            "unknown_date_unplayed": sum(
                score.song_id not in days_map
                and getattr(score.song, "play_count_known", False)
                and score.play_count == 0
                for score in scored_list
            ),
            "unknown_playback_metadata": sum(
                score.song_id not in days_map
                and not getattr(score.song, "play_count_known", False)
                for score in scored_list
            ),
        }

        selected = []
        for score in ranked_scores[:max(0, limit)]:
            score.song.selection_source = (
                "forgotten_favorite" if score.song.starred else "recent"
            )
            selected.append(score.song)

        return selected
