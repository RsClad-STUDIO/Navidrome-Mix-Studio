"""Mix生成サービスのエントリポイント。"""

from typing import Any, List, Optional  # Any 繧定ｿｽ蜉

from models.library_profile import LibraryProfile
from models.song import Song
from models.statistics_data import StatisticsData


class MixService:
    def __init__(self, generator, playlist_service, library_analyzer=None, preset_service=None, logger=None) -> None:
        """
        MixServiceを初期化します。
        """
        self._generator = generator
        self._playlist_service = playlist_service
        self._library_analyzer = library_analyzer
        self._preset_service = preset_service
        self._logger = logger

    def generate_by_preset(self, preset_name: str, limit: int = 25, adaptive: bool = True, **kwargs) -> list[Song]:
        """プリセットに基づき戦略的なMixを生成します。"""
        return self._generator.generate_mix(
            preset_name=preset_name,
            limit=limit,
            adaptive_mode=adaptive,
            **kwargs
        )

    def analyze_library(self, songs: list[Song], force_refresh: bool = False) -> LibraryProfile:
        """
        統計ページから呼ばれるメソッド。
        実際の計算は LibraryAnalyzer に委譲します。
        """
        if self._library_analyzer:
            return self._library_analyzer.analyze_library(songs, force_refresh=force_refresh)
        
        return LibraryProfile()

    def get_last_stats(self) -> StatisticsData | None:
        """直近の生成結果（StatisticsData）を返します。"""
        return getattr(self._generator, "_last_stats", None)

    def get_last_scored_list(self) -> list[Any]:
        """直近の生成で使用された全楽曲のスコア詳細（MusicScoreのリスト）を返します。"""
        return getattr(self._generator, "_last_scored_list", [])

    def was_last_mix_history_duplicate(self) -> bool:
        """直近のMix生成が履歴重複により保存をスキップされたかを返します。"""
        checker = getattr(self._generator, "was_last_mix_history_duplicate", None)
        return bool(checker()) if callable(checker) else False

    def save_to_navidrome(
        self,
        mix_name: str,
        songs: list[Song],
        auto_overwrite: bool = True,
    ):
        """生成されたMixをNavidromeのプレイリストとして保存します。"""
        if self._playlist_service:
            return self._playlist_service.create_mix_playlist(
                mix_name, songs, auto_overwrite=auto_overwrite
            )
        return None