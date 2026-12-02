import logging
import unittest
from unittest.mock import Mock

from api.navidrome_client import NavidromeClient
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


if __name__ == "__main__":
    unittest.main()
