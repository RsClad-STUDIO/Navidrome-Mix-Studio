from typing import Any

from engine.non_favorite_recommender import NonFavoriteRecommender
from models.music_score import MusicScore
from models.song import Song

from .base_strategy import BaseStrategy
from .strategy_config import FavoritesMixConfig


class FavoritesStrategy(BaseStrategy):
    def generate(self, scored_list: list[MusicScore], days_map: dict[str, int], limit: int, clean_pool: list[Song], context: dict[str, Any]) -> list[Song]:
        raw_candidates = []
        favs = [ms for ms in scored_list if ms.song.starred]
        requested_limit = max(0, int(context.get("requested_limit", limit)))
        n_fav = int(requested_limit * FavoritesMixConfig.RATIO_FAVORITE)
        
        for ms in favs[:n_fav]:
            ms.song.selection_source = "favorite"
            raw_candidates.append(ms.song)
            
        needed = limit - len(raw_candidates)
        if needed > 0:
            recs, _ = NonFavoriteRecommender.get_recommendations(clean_pool, raw_candidates, needed, context)
            raw_candidates.extend(recs)
            
        return raw_candidates