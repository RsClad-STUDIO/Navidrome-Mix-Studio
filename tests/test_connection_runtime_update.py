import logging
import unittest
from unittest.mock import Mock, patch

from api.navidrome_client import NavidromeClient

try:
    from core.app import Application
except ImportError as exc:
    if "libEGL.so.1" not in str(exc):
        raise
    Application = None
from core.context import AppContext


class AppContextConnectionTests(unittest.TestCase):
    def test_connection_callback_receives_validated_client(self):
        context = AppContext(settings=Mock(), logger=logging.getLogger(__name__))
        callback = Mock()
        client = Mock(spec=NavidromeClient)
        context.set_connection_services_callback(callback)
        context.replace_connection_services_callback(client)
        callback.assert_called_once_with(client)

    def test_connection_callback_must_be_configured(self):
        context = AppContext(settings=Mock(), logger=logging.getLogger(__name__))
        with self.assertRaisesRegex(RuntimeError, "handler is not configured"):
            context.replace_connection_services_callback(Mock(spec=NavidromeClient))

    def test_context_replaces_all_connection_dependent_services(self):
        context = AppContext(settings=Mock(), logger=logging.getLogger(__name__))
        client = Mock(spec=NavidromeClient)
        services = {
            "client": client, "library_service": object(), "playlist_service": object(),
            "history_service": object(), "favorites_service": object(),
            "library_analyzer": object(), "mix_history_service": object(),
            "mix_generator": object(), "mix_service": object(), "scheduler_service": object(),
        }
        context.replace_connection_services(**services)
        self.assertIs(context.client, client)
        for property_name in (
            "library_service", "playlist_service", "history_service",
            "favorites_service", "mix_service", "scheduler_service",
        ):
            self.assertIs(getattr(context, property_name), services[property_name])


@unittest.skipIf(Application is None, "Qt GUI system libraries are unavailable")
class ApplicationConnectionSwitchTests(unittest.TestCase):
    def _make_application(self):
        app = Application.__new__(Application)
        app._client = Mock()
        app._scheduler_service = Mock()
        app._settings = Mock()
        app._settings.get.return_value = False
        app._logger = Mock()
        app._cache_manager = Mock()
        app._blacklist_service = Mock()
        app._preset_service = Mock()
        app._context = Mock()
        return app

    @patch("core.app.SchedulerService")
    @patch("core.app.MixService")
    @patch("core.app.MixGenerator")
    @patch("core.app.FavoritesService")
    @patch("core.app.LibraryAnalyzer")
    @patch("core.app.MixHistoryService")
    @patch("core.app.HistoryService")
    @patch("core.app.PlaylistService")
    @patch("core.app.LibraryService")
    def test_switch_rebuilds_services_and_closes_old_client(
        self, library_cls, playlist_cls, history_cls, mix_history_cls,
        analyzer_cls, favorites_cls, generator_cls, mix_service_cls, scheduler_cls,
    ):
        app = self._make_application()
        old_client = app._client
        old_scheduler = app._scheduler_service
        client = Mock(server_url="https://navidrome.example", username="user")
        favorites_cls.return_value.sync_favorites.side_effect = RuntimeError("sync failed")

        app._apply_connection_client(client)

        old_scheduler.stop.assert_called_once_with()
        old_client.close.assert_called_once_with()
        client.close.assert_not_called()
        self.assertIs(app._client, client)
        self.assertIs(app._context.replace_connection_services.call_args.kwargs["client"], client)
        self.assertIs(app._scheduler_service, scheduler_cls.return_value)

    @patch("core.app.SchedulerService")
    @patch("core.app.MixService", side_effect=RuntimeError("service construction failed"))
    @patch("core.app.MixGenerator")
    @patch("core.app.FavoritesService")
    @patch("core.app.LibraryAnalyzer")
    @patch("core.app.MixHistoryService")
    @patch("core.app.HistoryService")
    @patch("core.app.PlaylistService")
    @patch("core.app.LibraryService")
    def test_failed_switch_keeps_old_runtime_services_and_closes_candidate(
        self, library_cls, playlist_cls, history_cls, mix_history_cls,
        analyzer_cls, favorites_cls, generator_cls, mix_service_cls, scheduler_cls,
    ):
        app = self._make_application()
        old_client = app._client
        old_scheduler = app._scheduler_service
        client = Mock(server_url="https://navidrome.example", username="user")

        with self.assertRaisesRegex(RuntimeError, "service construction failed"):
            app._apply_connection_client(client)

        self.assertIs(app._client, old_client)
        self.assertIs(app._scheduler_service, old_scheduler)
        client.close.assert_called_once_with()
        old_client.close.assert_not_called()
        old_scheduler.stop.assert_called_once_with()
        app._context.replace_connection_services.assert_not_called()

    def test_application_shutdown_closes_current_client_session(self):
        app = Application.__new__(Application)
        app._main_window = Mock()
        app._client = Mock()
        app._scheduler_service = Mock()
        app._qapp = Mock()
        app._qapp.exec.return_value = 0
        app._apply_scheduler_settings = Mock()

        self.assertEqual(app.run(), 0)

        app._scheduler_service.stop.assert_called_once_with()
        app._client.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
