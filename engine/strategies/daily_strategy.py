import random
from typing import Any

from models.music_score import MusicScore
from models.song import Song

from .base_strategy import BaseStrategy
from .strategy_config import DailyMixConfig


class DailyStrategy(BaseStrategy):
    def generate(self, scored_list: list[MusicScore], days_map: dict[str, int], limit: int, clean_pool: list[Song], context: dict[str, Any]) -> list[Song]:
        raw_candidates = []
        # 比率は最終出力数を基準に計算する。limit は多様性フィルター用の候補取得数。
        requested_limit = max(0, int(context.get("requested_limit", limit)))
        n_fav = int(requested_limit * DailyMixConfig.RATIO_FAVORITE)
        n_recent = int(requested_limit * DailyMixConfig.RATIO_RECENT)
        n_boost = int(requested_limit * DailyMixConfig.RATIO_BOOST)
        n_past = int(requested_limit * DailyMixConfig.RATIO_PAST)

        # 好みの核を特定
        core_pool_size = max(1, int(context.get("requested_limit", limit // 2) * DailyMixConfig.CORE_POOL_RATIO))
        core_pool = [
            ms for ms in scored_list
            if ms.song.starred
            or (
                ms.song_id in days_map
                and days_map[ms.song_id] <= DailyMixConfig.RECENT_DAYS_THRESHOLD
            )
        ][:core_pool_size]
        core_artists = {ms.artist for ms in core_pool}
        core_albums = {ms.album for ms in core_pool}

        # 1. お気に入り枠
        fav_pool = [ms for ms in scored_list if ms.song.starred]
        for ms in fav_pool[:n_fav]:
            ms.song.selection_source = "favorite"
            raw_candidates.append(ms.song)

        # 2. 最近聴いた非お気に入り枠
        recent_pool = [
            ms for ms in scored_list
            if not ms.song.starred
            and ms.song_id in days_map
            and days_map[ms.song_id] <= DailyMixConfig.RECENT_DAYS_THRESHOLD
        ]
        for ms in recent_pool[:n_recent]:
            ms.song.selection_source = "recent"
            raw_candidates.append(ms.song)

        # 3. ブースト枠 (関連曲)
        selected_ids = {song.id for song in raw_candidates}
        boost_pool = [
            ms for ms in scored_list
            if not ms.song.starred
            and (ms.artist in core_artists or ms.album in core_albums)
            and ms.song_id not in selected_ids
            and ms.song_id in days_map
            and days_map[ms.song_id] > DailyMixConfig.RECENT_DAYS_THRESHOLD
        ]
        for ms in boost_pool[:n_boost]:
            ms.song.selection_source = "similarity_album" if ms.album in core_albums else "similarity_artist"
            raw_candidates.append(ms.song)
            selected_ids.add(ms.song_id)

        # 4. 懐かしのヘビロテ枠
        boost_ids = {ms.song_id for ms in boost_pool}
        past_pool = [
            ms for ms in scored_list
            if not ms.song.starred
            and ms.play_count >= DailyMixConfig.PAST_PLAY_COUNT_MIN
            and ms.song_id in days_map
            and days_map[ms.song_id] > DailyMixConfig.PAST_DAYS_THRESHOLD
            and ms.song_id not in selected_ids
            and ms.song_id not in boost_ids
        ]
        for ms in past_pool[:n_past]:
            ms.song.selection_source = "play_count"
            raw_candidates.append(ms.song)
            selected_ids.add(ms.song_id)

        # 5. 発見枠 (残りを中堅スコアから)
        # Discovery は他の枠に該当しない曲から選び、未使用の枠候補を誤分類しない。
        category_ids = (
            {ms.song_id for ms in fav_pool}
            | {ms.song_id for ms in recent_pool}
            | {ms.song_id for ms in boost_pool}
            | {ms.song_id for ms in past_pool}
        )
        start = int(len(scored_list) * DailyMixConfig.DISCOVERY_START_RATIO)
        end = max(start + 1, int(len(scored_list) * DailyMixConfig.DISCOVERY_END_RATIO))
        disc_pool = [
            ms for ms in scored_list[start:end]
            if ms.song_id not in category_ids and ms.song_id not in selected_ids
        ]

        # Keep score ranking, but randomize equal-score candidates so API/library
        # ordering cannot repeatedly favor one album or artist.
        random.shuffle(disc_pool)
        disc_pool.sort(key=lambda item: item.total_score, reverse=True)

        needed = max(0, requested_limit - len(raw_candidates))
        for ms in disc_pool[:needed]:
            ms.song.selection_source = "discovery"
            raw_candidates.append(ms.song)
            selected_ids.add(ms.song_id)

        # 目標構成を先頭に保ったまま、フィルターで落ちた場合の代替候補を後置する。
        fallback_groups = (
            (fav_pool[n_fav:], "favorite"),
            (recent_pool[n_recent:], "recent"),
            (boost_pool[n_boost:], "boost"),
            (past_pool[n_past:], "play_count"),
            (disc_pool[needed:], "discovery"),
        )
        for pool, source in fallback_groups:
            for ms in pool:
                if len(raw_candidates) >= limit:
                    break
                if ms.song_id in selected_ids:
                    continue
                if source == "boost":
                    ms.song.selection_source = (
                        "similarity_album" if ms.album in core_albums
                        else "similarity_artist"
                    )
                else:
                    ms.song.selection_source = source
                raw_candidates.append(ms.song)
                selected_ids.add(ms.song_id)
            if len(raw_candidates) >= limit:
                break

        return raw_candidates
