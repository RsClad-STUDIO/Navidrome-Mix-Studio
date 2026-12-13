from typing import Any

from engine.non_favorite_recommender import NonFavoriteRecommender
from models.music_score import MusicScore
from models.song import Song

from .base_strategy import BaseStrategy
from .strategy_config import DiscoveryMixConfig


class DiscoveryStrategy(BaseStrategy):
    def generate(self, scored_list: list[MusicScore], days_map: dict[str, int], limit: int, clean_pool: list[Song], context: dict[str, Any]) -> list[Song]:
        # 候補：再生回数 3回未満
        unheard_pool = [
            song for song in clean_pool
            if song.play_count_known
            and song.play_count < DiscoveryMixConfig.PLAY_COUNT_THRESHOLD_INITIAL
            and not song.starred
        ]
        actual_favorites = [ms.song for ms in scored_list if ms.song.starred]
        fav_artists = {s.artist for s in actual_favorites if s.artist}
        fav_albums = {s.album for s in actual_favorites if s.album}

        discovery_context = context.copy()
        discovery_context["discovery_mode"] = True 
        
        # 大量に候補を取得 (余裕を持って 5倍)
        recs, stats = NonFavoriteRecommender.get_recommendations(unheard_pool, actual_favorites, limit * 5, discovery_context)
        
        raw_candidates = []
        requested_limit = max(0, int(context.get("requested_limit", limit)))
        n_similarity_limit = int(requested_limit * DiscoveryMixConfig.SIMILARITY_LIMIT_RATIO) 
        sim_count = 0
        
        # 高速化のための Set
        seen_ids = set()

        for s in recs:
            if s.id in seen_ids: continue
            is_sim_artist = bool(s.artist and s.artist in fav_artists)
            is_sim_album = bool(s.album and s.album in fav_albums)
            is_sim_hint = bool(getattr(s, "similarity_hint", False))
            is_similar = is_sim_artist or is_sim_album or is_sim_hint

            if is_similar:
                if sim_count >= n_similarity_limit:
                    continue
                if is_sim_artist:
                    s.selection_source = "similarity_artist"
                elif is_sim_album:
                    s.selection_source = "similarity_album"
                else:
                    s.selection_source = "similarity"
                sim_count += 1
            else:
                s.selection_source = "discovery"

            raw_candidates.append(s)
            seen_ids.add(s.id)
            
            if len(raw_candidates) >= limit * 3:
                break

        context["disc_stats"] = stats
        return raw_candidates