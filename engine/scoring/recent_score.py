import math

from models.song import Song

from .base_score import BaseScore


class RecentScore(BaseScore):
    def calculate(self, song: Song, **kwargs) -> float:
        # 再生日不明は経過日数を推定せず、Recency加点なしとする。
        days = kwargs.get("days_since_last_play")
        if days is None:
            return 0.0

        # 100 * exp(-days / 30)
        return 100.0 * math.exp(-days / 30.0)