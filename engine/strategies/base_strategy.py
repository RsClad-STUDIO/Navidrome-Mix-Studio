from typing import Any, Dict, List

from models.music_score import MusicScore
from models.song import Song


class BaseStrategy:
    """選曲戦略の基底クラス"""
    def generate(self, scored_list: list[MusicScore], days_map: dict[str, int], limit: int, clean_pool: list[Song], context: dict[str, Any]) -> list[Song]:
        raise NotImplementedError