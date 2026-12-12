import math
from collections import Counter

from engine.pipeline.rotation_calculator import RotationCalculator
from models.music_score import MusicScore
from models.song import Song
from models.statistics_data import (
    DiversityStats,
    RotationStats,
    ScoreStats,
    StatisticsData,
    UtilizationRow,
)


class StatisticsCollector:
    """各工程の確定情報を集約し、不整合のない StatisticsData を生成。"""

    def collect(self, preset_name: str, limit: int, all_songs: list[Song], clean_pool: list[Song],
                scored_list: list[MusicScore], final_songs: list[Song], filtered_songs: list[Song],
                refill_songs: list[Song], days_map: dict[str, int], rotation_history: dict[str, int],
                gen_time_ms: int, context: dict) -> StatisticsData:
        """
        選曲プロセスの各段階（Strategy/Filter/Refill）からデータを収集。
        Utilization は filtered_songs (戦略による初期選出) のみに基づいて計算されます。
        """
        
        # 1. 各段階のソース（タグ）集計
        # strat_counts: フィルタ通過直後（Initial Selection）の内訳。利用率計算の分子。
        strat_counts = Counter(getattr(s, "selection_source", "discovery") for s in filtered_songs)
        
        # final_counts: 最終的なリスト（Final Playlist）の内訳。全体の構成比用。
        final_counts = Counter(getattr(s, "selection_source", "discovery") for s in final_songs)
        
        # refill_counts: 補充された曲の内訳
        refill_counts = Counter(getattr(s, "selection_source", "discovery") for s in refill_songs)
        
        # 統計用プールの定義 (Top 300)
        top_pool = scored_list[:300]
        final_scores = sorted([ms.total_score for ms in scored_list if ms.song in final_songs], reverse=True)

        # 2. 利用率 (Utilization) の計算
        # 補充曲を含めず、戦略による初期選出分だけを利用率の分子にする。
        def make_util(label, cand_count, used_count):
            # 候補数を超えて採用することは理論上ないため、安全のために min をとる
            actual_used = min(used_count, cand_count)
            ratio = (actual_used / cand_count * 100) if cand_count > 0 else 0.0
            return UtilizationRow(label, cand_count, actual_used, ratio)

        util_list = [
            make_util("Favorite", len([ms for ms in top_pool if ms.song.starred]), strat_counts["favorite"]),
            make_util("Recent", len([ms for ms in top_pool if ms.song_id in days_map and days_map[ms.song_id] <= 14]), strat_counts["recent"]),
            make_util("High PlayCount", len([ms for ms in top_pool if ms.play_count >= 50]), strat_counts["play_count"]),
            make_util("Album Candidates", len([ms for ms in top_pool if ms.album in {s.album for s in filtered_songs}]), strat_counts.get("similarity_album", 0)),
            make_util("Artist Candidates", len([ms for ms in top_pool if ms.artist in {s.artist for s in filtered_songs}]), strat_counts.get("similarity", 0) + strat_counts.get("similarity_artist", 0))
        ]

        # 3. Confidence 計算 (不確実性による減点方式)
        refill_total = len(refill_songs)
        discovery_count = final_counts.get("discovery", 0)

        refill_penalty_raw = (refill_total / limit) * 100 if limit > 0 else 0
        discovery_penalty_raw = (discovery_count / limit) * 40 if limit > 0 else 0
        
        ref_penalty_pct = int(refill_penalty_raw * 0.5)
        disc_penalty_pct = int(discovery_penalty_raw * 0.4)
        
        completion_ratio = min(len(final_songs), limit) / limit if limit > 0 else 1.0
        completion_penalty_pct = int((1.0 - completion_ratio) * 100)
        confidence = max(
            0,
            min(
                100,
                100 - ref_penalty_pct - disc_penalty_pct - completion_penalty_pct,
            ),
        )

        # 4. その他統計 (Rotation / Score / Diversity)
        rot = RotationCalculator.get_stats(scored_list, rotation_history)
        avg_s = sum(final_scores)/len(final_scores) if final_scores else 0
        med_s = final_scores[len(final_scores)//2] if final_scores else 0
        std_s = math.sqrt(sum((x - avg_s)**2 for x in final_scores)/len(final_scores)) if final_scores else 0
        
        lib_art = len({s.artist for s in all_songs}) or 1
        lib_alb = len({s.album for s in all_songs}) or 1
        mix_art = len({s.artist for s in final_songs})
        mix_alb = len({s.album for s in final_songs})
        # Measure diversity against the maximum possible unique entities in this Mix,
        # not against the entire library (which unfairly penalizes large libraries).
        max_mix_artists = min(len(final_songs), lib_art)
        max_mix_albums = min(len(final_songs), lib_alb)
        art_ratio = (mix_art / max_mix_artists * 100) if max_mix_artists else 0.0
        album_ratio = (mix_alb / max_mix_albums * 100) if max_mix_albums else 0.0
        combined_diversity = (art_ratio + album_ratio) / 2
        div_level = "Low" if combined_diversity < 15 else "Moderate" if combined_diversity < 30 else "High" if combined_diversity < 50 else "Excellent"

        return StatisticsData(
            preset=preset_name,
            limit=limit,
            library_total=len(all_songs),
            pool_count=len(clean_pool),
            history_loaded=context.get("history_loaded", 0),
            gen_time_ms=gen_time_ms,
            confidence=confidence,
            conf_intended_count=len(filtered_songs),
            conf_disc_count=discovery_count,
            conf_disc_penalty_pct=disc_penalty_pct,
            conf_refill_count=refill_total,
            conf_refill_penalty_pct=ref_penalty_pct,
            utilization=util_list, 
            rotation=RotationStats(rot['rotation_count'], rot['avg_penalty'], rot['max_penalty'], rot.get('rotation_exempt', 0)), 
            scores=ScoreStats(final_scores[0] if final_scores else 0, avg_s, med_s, final_scores[-1] if final_scores else 0, std_s), 
            diversity=DiversityStats(mix_art, max_mix_artists, mix_alb, max_mix_albums, art_ratio, album_ratio, div_level, "Balanced diversity."),
            strat_initial_count=len(filtered_songs),
            refill_total=refill_total,
            final_total=len(final_songs),
            refill_sources=dict(refill_counts),
            strat_composition=dict(strat_counts),
            final_composition=dict(final_counts),
            disc_stats=context.get("disc_stats", {})
        )