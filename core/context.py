"""アプリケーション全体の共有状態と依存関係を保持するコンテキストモジュール。"""

import logging
from typing import Optional

from api.navidrome_client import NavidromeClient
from cache.cache_manager import CacheManager
from config.settings import Settings
from engine.mix_generator import MixGenerator
from services.analysis_service import AnalysisService
from services.blacklist_service import BlacklistService
from services.favorites_service import FavoritesService
from services.history_service import HistoryService
from services.library_service import LibraryService
from services.mix_service import MixService
from services.playlist_service import PlaylistService
from services.preset_service import PresetService
from services.scheduler_service import SchedulerService


class AppContext:
    """アプリケーション全体で共有するリソースを保持するクラス。"""

    def __init__(
        self,
        settings: Settings,
        logger: logging.Logger,
        client: NavidromeClient | None = None,
        cache_manager: CacheManager | None = None,
        library_service: LibraryService | None = None,
        playlist_service: PlaylistService | None = None,
        history_service: HistoryService | None = None,
        analysis_service: AnalysisService | None = None,
        favorites_service: FavoritesService | None = None,
        blacklist_service: BlacklistService | None = None,
        preset_service: PresetService | None = None,
        mix_generator: MixGenerator | None = None,
        mix_service: MixService | None = None,
        scheduler_service: SchedulerService | None = None,
        library_analyzer=None,
        mix_history_service=None,
    ) -> None:
        self._settings = settings
        self._logger = logger
        self._client = client
        self._cache_manager = cache_manager
        self._library_service = library_service
        self._playlist_service = playlist_service
        self._history_service = history_service
        self._analysis_service = analysis_service
        self._favorites_service = favorites_service
        self._blacklist_service = blacklist_service
        self._preset_service = preset_service
        self._mix_generator = mix_generator
        self._mix_service = mix_service
        self._scheduler_service = scheduler_service
        self._library_analyzer = library_analyzer
        self._mix_history_service = mix_history_service
        self._connection_services_callback = None

    def set_connection_services_callback(self, callback) -> None:
        """実行時の接続先切替を担当するアプリケーション処理を登録します。"""
        self._connection_services_callback = callback

    def replace_connection_services_callback(
        self, client: NavidromeClient
    ) -> None:
        """登録済みの接続切替処理を実行します。"""
        if self._connection_services_callback is None:
            raise RuntimeError("Connection update handler is not configured.")
        self._connection_services_callback(client)

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def logger(self) -> logging.Logger:
        return self._logger

    @property
    def client(self) -> NavidromeClient | None:
        return self._client

    @property
    def library_service(self) -> LibraryService | None:
        return self._library_service

    @property
    def playlist_service(self) -> PlaylistService | None:
        return self._playlist_service

    @property
    def history_service(self) -> HistoryService | None:
        return self._history_service

    @property
    def analysis_service(self) -> AnalysisService | None:
        return self._analysis_service

    @property
    def favorites_service(self) -> FavoritesService | None:
        return self._favorites_service

    @property
    def blacklist_service(self) -> BlacklistService | None:
        return self._blacklist_service

    @property
    def preset_service(self) -> PresetService | None:
        return self._preset_service

    @property
    def mix_generator(self) -> MixGenerator | None:
        return self._mix_generator

    @property
    def mix_service(self) -> MixService | None:
        return self._mix_service

    def replace_connection_services(
        self,
        *,
        client: NavidromeClient,
        library_service: LibraryService,
        playlist_service: PlaylistService,
        history_service: HistoryService,
        favorites_service: FavoritesService,
        library_analyzer,
        mix_history_service,
        mix_generator: MixGenerator,
        mix_service: MixService,
        scheduler_service: SchedulerService,
    ) -> None:
        """接続先切替後のサービス一式を、共有コンテキストへ反映します。"""
        self._client = client
        self._library_service = library_service
        self._playlist_service = playlist_service
        self._history_service = history_service
        self._favorites_service = favorites_service
        self._library_analyzer = library_analyzer
        self._mix_history_service = mix_history_service
        self._mix_generator = mix_generator
        self._mix_service = mix_service
        self._scheduler_service = scheduler_service

    @property
    def scheduler_service(self) -> SchedulerService | None:
        return self._scheduler_service