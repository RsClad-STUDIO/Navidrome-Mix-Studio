"""設定ファイルの読み書きとOS資格情報ストアを管理します。"""
import json
import logging
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, ClassVar

from utils.credential_store import WindowsCredentialStore


class CredentialTargetError(ValueError):
    """アプリケーションが所有しない資格情報参照が指定された場合。"""


class Settings:
    DEFAULT_SETTINGS: ClassVar[dict[str, Any]] = {
        "language": "ja",
        "connection": {"server_url": "", "username": ""},
        "window": {"width": 1100, "height": 700, "maximized": False},
        "scheduler": {"enabled": False, "mode": "daily", "time": "07:00", "interval_hours": 6},
        "cache": {"enabled": True, "expire_hours": 24},
        "mix": {"default_count": 50, "auto_update": False, "default_type": "Recent"},
    }
    CREDENTIAL_PREFIX = "NavidromeMixStudio"
    CREDENTIAL_TARGET_RE = re.compile(
        r"^NavidromeMixStudio/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )

    def __init__(self, filepath: str = "config.json", credential_store=None) -> None:
        self._filepath = Path(filepath)
        self._credential_store = credential_store or WindowsCredentialStore()
        self._logger = logging.getLogger(__name__)
        self._data: dict[str, Any] = {}
        self._known_credential_targets = set()
        self._pending_credential_cleanup = set()
        self.load()

    @classmethod
    def _is_valid_target(cls, target: Any) -> bool:
        return isinstance(target, str) and bool(cls.CREDENTIAL_TARGET_RE.fullmatch(target))

    def _validated_target(self, target: Any):
        if target in (None, ""):
            return None
        if not self._is_valid_target(target):
            raise CredentialTargetError("Invalid Navidrome Mix Studio credential reference.")
        return target

    def _new_target(self) -> str:
        return f"{self.CREDENTIAL_PREFIX}/{uuid.uuid4()}"

    def load(self) -> None:
        """設定を読み込み、旧形式の平文認証情報を移行します。"""
        self._data = self._deep_copy(self.DEFAULT_SETTINGS)
        self._known_credential_targets.clear()
        self._pending_credential_cleanup.clear()
        if self._filepath.exists():
            with self._filepath.open("r", encoding="utf-8") as file:
                file_data = json.load(file)
            if not isinstance(file_data, dict):
                raise ValueError("config.json のルートはオブジェクトである必要があります。")
            self._merge_dict(self._data, file_data)

        pending = self._data.pop("pending_credential_cleanup", [])
        if isinstance(pending, list):
            self._pending_credential_cleanup = {
                target for target in pending if self._is_valid_target(target)
            }

        profiles = self._data.get("profiles")
        if not isinstance(profiles, list):
            profiles = []
        self._data["profiles"] = profiles
        connection = self._data.setdefault("connection", {})
        if not isinstance(connection, dict):
            connection = {}
            self._data["connection"] = connection

        # 旧版の単一接続設定をLocalプロファイルへ移行します。
        if not profiles and any(connection.get(k) for k in ("server_url", "username", "password", "credential_target")):
            profiles.append({
                "name": "Local",
                "url": connection.get("server_url", ""),
                "username": connection.get("username", ""),
                "password": connection.get("password", ""),
                "credential_target": connection.get("credential_target"),
            })
            self._data.setdefault("server", {})["primary"] = "Local"
            self._data["active_profile"] = "Local"
            connection.pop("password", None)
            connection.pop("credential_target", None)

        migration_needed = False
        global_password = connection.pop("password", None)
        global_target = connection.get("credential_target")
        global_target_transferred = False
        if profiles:
            primary_name = self._data.get("server", {}).get("primary")
            primary_profile = next(
                (item for item in profiles if isinstance(item, dict) and item.get("name") == primary_name),
                None,
            )
            if primary_profile is None:
                primary_profile = next((item for item in profiles if isinstance(item, dict)), None)
            if primary_profile and not primary_profile.get("password") and not primary_profile.get("credential_target"):
                if global_password:
                    primary_profile["password"] = str(global_password)
                    if self._is_valid_target(global_target):
                        primary_profile["credential_target"] = global_target
                        global_target_transferred = True
                    migration_needed = True
                elif self._is_valid_target(global_target):
                    primary_profile["credential_target"] = global_target
                    global_target_transferred = True
                    migration_needed = True
                elif global_target:
                    primary_profile["credential_missing"] = True
                    migration_needed = True

        for profile in profiles:
            if not isinstance(profile, dict):
                continue
            try:
                target = self._validated_target(profile.get("credential_target"))
            except CredentialTargetError:
                self._logger.warning("Ignoring invalid credential reference in a server profile.")
                target = None
                profile.pop("credential_target", None)
                profile["credential_missing"] = True
                migration_needed = True

            if "password" in profile:
                password = str(profile.pop("password") or "")
                if password:
                    target = target or self._new_target()
                    self._credential_store.set_password(target, password)
                    profile["credential_target"] = target
                    profile.pop("credential_missing", None)
                elif target:
                    profile.pop("credential_target", None)
                    profile.pop("credential_missing", None)
                    target = None
                migration_needed = True
                profile["password"] = password
            elif target:
                try:
                    password = self._credential_store.get_password(target)
                except (RuntimeError, ValueError) as exc:
                    self._logger.warning("Credential lookup failed for a server profile: %s", exc)
                    password = None
                if password is None:
                    profile["password"] = ""
                    profile["credential_missing"] = True
                else:
                    profile["password"] = password
                    profile.pop("credential_missing", None)
            else:
                profile["password"] = ""
            if target:
                profile["credential_target"] = target
                self._known_credential_targets.add(target)

        # profiles方式へ移行した後のglobal passwordは利用しません。
        if global_password is not None:
            migration_needed = True
        connection.pop("password", None)
        global_target = connection.pop("credential_target", None)
        if global_target and not global_target_transferred:
            if self._is_valid_target(global_target):
                self._pending_credential_cleanup.add(global_target)
            else:
                self._logger.warning("Ignoring invalid legacy global credential reference.")
            migration_needed = True
        if migration_needed or self._pending_credential_cleanup:
            self.save()

    def save(self) -> None:
        """秘密情報を除外し、参照検証と削除再試行情報を含めて原子的に保存します。"""
        persisted = self._deep_copy(self._data)
        new_targets = set()
        cleanup_targets = set(self._pending_credential_cleanup)
        profiles = persisted.get("profiles", [])
        source_profiles = self._data.get("profiles", [])
        if isinstance(profiles, list):
            for index, profile in enumerate(profiles):
                if not isinstance(profile, dict):
                    continue
                source = source_profiles[index] if isinstance(source_profiles, list) and index < len(source_profiles) and isinstance(source_profiles[index], dict) else None
                password = str(profile.pop("password", "") or "")
                missing = bool(profile.get("credential_missing", False))
                try:
                    target = self._validated_target(profile.get("credential_target"))
                except CredentialTargetError:
                    target = None
                    profile.pop("credential_target", None)

                if password:
                    target = target or self._new_target()
                    self._credential_store.set_password(target, password)
                    profile["credential_target"] = target
                    profile.pop("credential_missing", None)
                    if source is not None:
                        source["credential_target"] = target
                        source.pop("credential_missing", None)
                elif missing:
                    profile["credential_missing"] = True
                    if target:
                        profile["credential_target"] = target
                        new_targets.add(target)
                    if source is not None:
                        if target:
                            source["credential_target"] = target
                        else:
                            source.pop("credential_target", None)
                        source["credential_missing"] = True
                else:
                    profile.pop("credential_target", None)
                    if target:
                        cleanup_targets.add(target)
                    if source is not None:
                        source.pop("credential_target", None)
                        source.pop("credential_missing", None)

                if target and (password or missing):
                    new_targets.add(target)

        connection = persisted.get("connection", {})
        if isinstance(connection, dict):
            connection.pop("password", None)
            global_target = connection.pop("credential_target", None)
            if self._is_valid_target(global_target):
                cleanup_targets.add(global_target)
        source_connection = self._data.setdefault("connection", {})
        source_connection.pop("password", None)
        source_connection.pop("credential_target", None)

        cleanup_targets.update(self._known_credential_targets - new_targets)
        cleanup_targets.difference_update(new_targets)
        persisted["pending_credential_cleanup"] = sorted(cleanup_targets)
        self._write_json_atomically(persisted)

        failed = set()
        for target in cleanup_targets:
            try:
                self._credential_store.delete_password(target)
            except (RuntimeError, ValueError) as exc:
                failed.add(target)
                self._logger.warning("Credential cleanup will be retried for %s: %s", target, exc)
        if failed != cleanup_targets:
            persisted["pending_credential_cleanup"] = sorted(failed)
            self._write_json_atomically(persisted)
        self._pending_credential_cleanup = failed
        self._known_credential_targets = new_targets | failed
        self._data.pop("pending_credential_cleanup", None)

    def _write_json_atomically(self, data: dict[str, Any]) -> None:
        self._filepath.parent.mkdir(parents=True, exist_ok=True)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self._filepath.parent,
                prefix=f".{self._filepath.name}.", suffix=".tmp", delete=False,
            ) as file:
                temp_path = Path(file.name)
                json.dump(data, file, indent=2, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp_path, self._filepath)
        except Exception:
            if temp_path and temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
            raise

    def get(self, key_path: str, default: Any = None) -> Any:
        value = self._data
        for key in key_path.split("."):
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default
        return value

    def set(self, key_path: str, value: Any) -> None:
        keys = key_path.split(".")
        current = self._data
        for key in keys[:-1]:
            if key not in current or not isinstance(current[key], dict):
                current[key] = {}
            current = current[key]
        current[keys[-1]] = value

    def _merge_dict(self, base: dict[str, Any], override: dict[str, Any]) -> None:
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._merge_dict(base[key], value)
            else:
                base[key] = value

    def _deep_copy(self, data: dict[str, Any]) -> dict[str, Any]:
        return json.loads(json.dumps(data))
