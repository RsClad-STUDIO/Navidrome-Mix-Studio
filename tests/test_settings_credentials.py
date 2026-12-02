import json
import tempfile
import unittest
from pathlib import Path

from config.settings import Settings
from models.server_profile import ServerProfile


class FakeCredentialStore:
    def __init__(self):
        self.values = {}
        self.deleted = []
        self.fail_delete = False

    def set_password(self, target, password):
        self.values[target] = password

    def get_password(self, target):
        return self.values.get(target)

    def delete_password(self, target):
        self.deleted.append(target)
        if self.fail_delete:
            raise RuntimeError("delete unavailable")
        self.values.pop(target, None)


class SettingsCredentialTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "config.json"
        self.store = FakeCredentialStore()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_save_never_writes_profile_password_to_json(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "password": "secret",
        }])
        settings.save()
        profile = json.loads(self.path.read_text(encoding="utf-8"))["profiles"][0]
        self.assertNotIn("password", profile)
        self.assertNotIn("credential_missing", profile)
        self.assertTrue(profile["credential_target"].startswith("NavidromeMixStudio/"))
        self.assertEqual(self.store.values[profile["credential_target"]], "secret")

    def test_load_migrates_legacy_plaintext_password(self):
        self.path.write_text(json.dumps({"profiles": [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "password": "legacy-secret",
        }]}), encoding="utf-8")
        settings = Settings(str(self.path), credential_store=self.store)
        self.assertEqual(settings.get("profiles")[0]["password"], "legacy-secret")
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("password", saved["profiles"][0])
        target = saved["profiles"][0]["credential_target"]
        self.assertEqual(self.store.get_password(target), "legacy-secret")

    def test_reload_resolves_password_from_credential_store(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "password": "secret",
        }])
        settings.save()
        self.assertEqual(Settings(str(self.path), credential_store=self.store).get("profiles")[0]["password"], "secret")

    def test_gui_model_roundtrip_preserves_credential_target(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "password": "secret",
        }])
        settings.save()
        first = settings.get("profiles")[0]["credential_target"]
        model = ServerProfile.from_dict(settings.get("profiles")[0])
        settings.set("profiles", [model.to_dict()])
        settings.save()
        self.assertEqual(settings.get("profiles")[0]["credential_target"], first)
        self.assertEqual(len(self.store.values), 1)

    def test_missing_credential_is_preserved_for_unrelated_settings_save(self):
        target = "NavidromeMixStudio/00000000-0000-0000-0000-000000000000"
        self.path.write_text(json.dumps({"profiles": [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "credential_target": target,
        }]}), encoding="utf-8")
        settings = Settings(str(self.path), credential_store=self.store)
        self.assertTrue(settings.get("profiles")[0]["credential_missing"])
        settings.set("language", "en")
        settings.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["profiles"][0]["credential_target"], target)
        self.assertNotIn("password", saved["profiles"][0])

    def test_invalid_target_is_not_passed_to_credential_store(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Bad", "url": "", "username": "user", "password": "",
            "credential_target": "OtherApp/credential",
        }])
        settings.save()
        self.assertEqual(self.store.values, {})
        self.assertEqual(self.store.deleted, [])

    def test_failed_credential_deletion_is_persisted_for_retry(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Home", "url": "", "username": "user", "password": "secret",
        }])
        settings.save()
        target = settings.get("profiles")[0]["credential_target"]
        self.store.fail_delete = True
        settings.set("profiles", [])
        settings.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIn(target, saved["pending_credential_cleanup"])
        self.assertIn(target, settings._known_credential_targets)

    def test_clearing_password_deletes_credential(self):
        settings = Settings(str(self.path), credential_store=self.store)
        settings.set("profiles", [{
            "name": "Home", "url": "", "username": "user", "password": "secret",
        }])
        settings.save()
        target = settings.get("profiles")[0]["credential_target"]
        settings.set("profiles", [{
            "name": "Home", "url": "", "username": "user", "password": "",
            "credential_target": target,
        }])
        settings.save()
        self.assertNotIn(target, self.store.values)

    def test_legacy_global_connection_is_migrated_to_local_profile(self):
        self.path.write_text(json.dumps({"connection": {
            "server_url": "http://localhost", "username": "legacy-user",
            "password": "legacy-password",
        }}), encoding="utf-8")
        settings = Settings(str(self.path), credential_store=self.store)
        profile = settings.get("profiles")[0]
        self.assertEqual(profile["name"], "Local")
        self.assertEqual(profile["password"], "legacy-password")
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("password", saved["connection"])
        self.assertNotIn("password", saved["profiles"][0])

    def test_legacy_global_password_is_assigned_to_primary_profile_without_password(self):
        self.path.write_text(json.dumps({
            "server": {"primary": "Home"},
            "profiles": [{
                "name": "Home", "url": "http://localhost", "username": "legacy-user",
            }],
            "connection": {
                "server_url": "http://localhost", "username": "legacy-user",
                "password": "legacy-password",
            },
        }), encoding="utf-8")
        settings = Settings(str(self.path), credential_store=self.store)
        profile = settings.get("profiles")[0]
        self.assertEqual(profile["password"], "legacy-password")
        self.assertTrue(profile["credential_target"])
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("password", saved["connection"])
        self.assertNotIn("password", saved["profiles"][0])

    def test_store_write_failure_never_writes_plaintext(self):
        class FailingStore(FakeCredentialStore):
            def set_password(self, target, password):
                raise RuntimeError("store unavailable")
        settings = Settings(str(self.path), credential_store=FailingStore())
        settings.set("profiles", [{
            "name": "Home", "url": "http://localhost", "username": "user",
            "password": "secret",
        }])
        with self.assertRaisesRegex(RuntimeError, "store unavailable"):
            settings.save()
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
