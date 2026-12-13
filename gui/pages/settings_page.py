"""Phase 13.4: SettingsPage - Final Polished version."""

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from api.navidrome_client import NavidromeClient
from gui.dialogs.about_dialog import AboutDialog
from models.server_profile import ServerProfile
from services.translation import TKey, TranslationManager, tr

if TYPE_CHECKING:
    from core.context import AppContext


class SettingsPage(QWidget):
    def __init__(self, context: "AppContext") -> None:
        super().__init__()
        self._context: AppContext = context
        self._profiles: list[ServerProfile] = []
        self._last_test_result = None

        self._init_ui()
        TranslationManager.instance().language_changed.connect(self.retranslate_ui)
        self.retranslate_ui()
        self._load_settings()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)

        self.tabs = QTabWidget()
        self._init_server_tab()
        self._init_general_tab()
        layout.addWidget(self.tabs)

        btn_layout = QHBoxLayout()
        self.btn_about = QPushButton("?")
        self.btn_about.setFixedSize(30, 30)
        self.btn_about.setToolTip(tr(TKey.SETTINGS_ABOUT_TOOLTIP))
        self.btn_about.clicked.connect(self._on_about_clicked)
        btn_layout.addWidget(self.btn_about)
        btn_layout.addStretch()

        self.btn_reset = QPushButton()
        self.btn_reset.clicked.connect(self._load_settings)
        btn_layout.addWidget(self.btn_reset)

        self.btn_save_all = QPushButton()
        self.btn_save_all.setStyleSheet("height: 35px; font-weight: bold; min-width: 180px;")
        self.btn_save_all.clicked.connect(self._on_save)
        btn_layout.addWidget(self.btn_save_all)
        layout.addLayout(btn_layout)

    def _init_server_tab(self) -> None:
        tab = QWidget(); scroll = QScrollArea(); scroll.setWidgetResizable(True)
        container = QWidget(); lyt = QVBoxLayout(container); lyt.setSpacing(20)
        self.group_prof_list = QGroupBox()
        plist_lyt = QHBoxLayout(self.group_prof_list)
        self.lbl_active_prof = QLabel()
        self.combo_profiles = QComboBox()
        self.combo_profiles.currentIndexChanged.connect(self._on_profile_index_changed)
        self.btn_add = QPushButton(); self.btn_add.clicked.connect(self._on_add_profile)
        self.btn_delete = QPushButton(); self.btn_delete.clicked.connect(self._on_delete_profile)
        plist_lyt.addWidget(self.lbl_active_prof); plist_lyt.addWidget(self.combo_profiles, 1)
        plist_lyt.addWidget(self.btn_add); plist_lyt.addWidget(self.btn_delete)
        lyt.addWidget(self.group_prof_list)

        self.group_details = QGroupBox()
        det_lyt = QGridLayout(self.group_details)
        self.lbl_prof_name = QLabel(); self.edit_prof_name = QLineEdit()
        self.lbl_server_url = QLabel(); self.edit_server_url = QLineEdit()
        self.lbl_username = QLabel(); self.edit_username = QLineEdit()
        self.lbl_password = QLabel(); self.edit_password = QLineEdit()
        self.edit_password.setEchoMode(QLineEdit.EchoMode.Password)
        det_lyt.addWidget(self.lbl_prof_name, 0, 0); det_lyt.addWidget(self.edit_prof_name, 0, 1)
        det_lyt.addWidget(self.lbl_server_url, 1, 0); det_lyt.addWidget(self.edit_server_url, 1, 1)
        det_lyt.addWidget(self.lbl_username, 2, 0); det_lyt.addWidget(self.edit_username, 2, 1)
        det_lyt.addWidget(self.lbl_password, 3, 0); det_lyt.addWidget(self.edit_password, 3, 1)
        self.lbl_test_status = QLabel(); det_lyt.addWidget(self.lbl_test_status, 4, 1)
        self.btn_test_conn = QPushButton(); self.btn_test_conn.clicked.connect(self._on_test_connection)
        det_lyt.addWidget(self.btn_test_conn, 5, 1, Qt.AlignmentFlag.AlignRight)
        lyt.addWidget(self.group_details)

        self.group_priority = QGroupBox()
        pri_lyt = QGridLayout(self.group_priority)
        self.lbl_primary = QLabel(); self.combo_primary = QComboBox()
        self.lbl_secondary = QLabel(); self.combo_secondary = QComboBox()
        pri_lyt.addWidget(self.lbl_primary, 0, 0); pri_lyt.addWidget(self.combo_primary, 0, 1)
        pri_lyt.addWidget(self.lbl_secondary, 1, 0); pri_lyt.addWidget(self.combo_secondary, 1, 1)
        lyt.addWidget(self.group_priority)
        lyt.addStretch(); scroll.setWidget(container)
        v = QVBoxLayout(tab); v.addWidget(scroll); self.tabs.addTab(tab, "")

    def _init_general_tab(self) -> None:
        tab = QWidget(); lyt = QVBoxLayout(tab)
        self.group_lang = QGroupBox()
        lang_lyt = QHBoxLayout(self.group_lang)
        self.lbl_lang = QLabel(); self.combo_lang = QComboBox()
        langs = TranslationManager.instance().available_languages()
        for code, name in langs.items(): self.combo_lang.addItem(name, code)
        self.combo_lang.currentIndexChanged.connect(self._on_language_ui_changed)
        lang_lyt.addWidget(self.lbl_lang); lang_lyt.addWidget(self.combo_lang); lang_lyt.addStretch()
        lyt.addWidget(self.group_lang)
        self.group_cache = QGroupBox(); clyt = QGridLayout(self.group_cache)
        self.chk_cache_enable = QCheckBox(); self.lbl_cache_expire = QLabel(); self.spin_cache_expire = QSpinBox()
        self.spin_cache_expire.setRange(1, 720); clyt.addWidget(self.chk_cache_enable, 0, 0, 1, 2)
        clyt.addWidget(self.lbl_cache_expire, 1, 0); clyt.addWidget(self.spin_cache_expire, 1, 1); lyt.addWidget(self.group_cache)
        self.group_sched = QGroupBox(); slyt = QGridLayout(self.group_sched)
        self.chk_sched_enable = QCheckBox(); self.lbl_sched_mode = QLabel(); self.combo_sched_mode = QComboBox()
        self.combo_sched_mode.addItem("", "daily"); self.combo_sched_mode.addItem("", "startup"); self.combo_sched_mode.addItem("", "interval")
        self.lbl_sched_time = QLabel(); self.time_sched = QTimeEdit()
        slyt.addWidget(self.chk_sched_enable, 0, 0, 1, 2); slyt.addWidget(self.lbl_sched_mode, 1, 0); slyt.addWidget(self.combo_sched_mode, 1, 1)
        slyt.addWidget(self.lbl_sched_time, 2, 0); slyt.addWidget(self.time_sched, 2, 1); lyt.addWidget(self.group_sched)
        self.group_mix = QGroupBox(); mlyt = QGridLayout(self.group_mix)
        self.lbl_mix_count = QLabel(); self.spin_mix_count = QSpinBox()
        self.spin_mix_count.setRange(1, 200); self.chk_mix_auto = QCheckBox()
        mlyt.addWidget(self.lbl_mix_count, 0, 0); mlyt.addWidget(self.spin_mix_count, 0, 1); mlyt.addWidget(self.chk_mix_auto, 1, 0, 1, 2)
        lyt.addWidget(self.group_mix); lyt.addStretch(); self.tabs.addTab(tab, "")

    def retranslate_ui(self) -> None:
        self.tabs.setTabText(0, tr(TKey.SETTINGS_TAB_SERVER)); self.tabs.setTabText(1, tr(TKey.SETTINGS_TAB_GENERAL))
        self.group_prof_list.setTitle(tr(TKey.SETTINGS_GROUP_PROFILES)); self.group_details.setTitle(tr(TKey.SETTINGS_GROUP_DETAILS))
        self.group_priority.setTitle(tr(TKey.SETTINGS_GROUP_PRIORITY)); self.group_lang.setTitle(tr(TKey.SETTINGS_GROUP_LANGUAGE))
        self.group_cache.setTitle(tr(TKey.SETTINGS_GROUP_CACHE)); self.group_sched.setTitle(tr(TKey.SETTINGS_GROUP_SCHEDULER))
        self.group_mix.setTitle(tr(TKey.SETTINGS_GROUP_MIX_DEFAULTS))
        self.lbl_active_prof.setText(tr(TKey.SETTINGS_LABEL_ACTIVE_PROFILE)); self.lbl_prof_name.setText(tr(TKey.SETTINGS_LABEL_PROF_NAME))
        self.lbl_server_url.setText(tr(TKey.SETTINGS_LABEL_SERVER_URL)); self.lbl_username.setText(tr(TKey.SETTINGS_LABEL_USERNAME))
        self.lbl_password.setText(tr(TKey.SETTINGS_LABEL_PASSWORD)); self.lbl_primary.setText(tr(TKey.SETTINGS_LABEL_PRIMARY))
        self.lbl_secondary.setText(tr(TKey.SETTINGS_LABEL_SECONDARY)); self.lbl_lang.setText(tr(TKey.SETTINGS_LABEL_LANGUAGE))
        self.chk_cache_enable.setText(tr(TKey.SETTINGS_LABEL_CACHE_ENABLE)); self.lbl_cache_expire.setText(tr(TKey.SETTINGS_LABEL_CACHE_EXPIRE))
        self.chk_sched_enable.setText(tr(TKey.SETTINGS_LABEL_SCHED_ENABLE)); self.lbl_sched_mode.setText(tr(TKey.SETTINGS_LABEL_SCHED_MODE))
        self.lbl_sched_time.setText(tr(TKey.SETTINGS_LABEL_SCHED_TIME)); self.lbl_mix_count.setText(tr(TKey.SETTINGS_LABEL_DEFAULT_COUNT))
        self.chk_mix_auto.setText(tr(TKey.SETTINGS_LABEL_AUTO_UPDATE))
        self.btn_add.setText(tr(TKey.SETTINGS_BTN_ADD)); self.btn_delete.setText(tr(TKey.SETTINGS_BTN_DELETE))
        self.btn_test_conn.setText(tr(TKey.SETTINGS_BTN_TEST_CONN)); self.btn_save_all.setText(tr(TKey.SETTINGS_BTN_SAVE))
        self.btn_reset.setText(tr(TKey.SETTINGS_BTN_RESET))
        sm = {"daily": TKey.SETTINGS_SCHED_MODE_DAILY, "startup": TKey.SETTINGS_SCHED_MODE_STARTUP, "interval": TKey.SETTINGS_SCHED_MODE_INTERVAL}
        for i in range(self.combo_sched_mode.count()):
            self.combo_sched_mode.setItemText(i, tr(sm.get(self.combo_sched_mode.itemData(i))))
        if not self._last_test_result: self.lbl_test_status.setText(tr(TKey.SETTINGS_STATUS_NOT_TESTED))
        else: self._update_status_label(self._last_test_result)

    def _update_status_label(self, res):
        if res.success:
            self.lbl_test_status.setText(tr(TKey.SETTINGS_STATUS_CONNECTED_FORMAT, version=res.version, ms=res.response_time_ms))
            self.lbl_test_status.setStyleSheet("color: green;")
        else:
            self.lbl_test_status.setText(tr(TKey.SETTINGS_STATUS_FAILED_FORMAT, error=res.error_message))
            self.lbl_test_status.setStyleSheet("color: red;")

    def _load_settings(self) -> None:
        s = self._context.settings
        p_data = s.get("profiles", [])
        self._profiles = [ServerProfile.from_dict(d) for d in p_data] if p_data else [ServerProfile(name="Local", url="", username="", password="")]
        self._refresh_profile_combos(s.get("active_profile", "Local"))
        if any(profile.credential_missing for profile in self._profiles):
            QMessageBox.warning(
                self, tr(TKey.SETTINGS_TITLE),
                "Windows Credential Manager に保存済みのパスワードが見つかりません。"
                "該当プロファイルのパスワードを再入力して保存してください。",
            )
        self.combo_lang.blockSignals(True)
        idx = self.combo_lang.findData(TranslationManager.instance().current_lang)
        if idx >= 0: self.combo_lang.setCurrentIndex(idx)
        self.combo_lang.blockSignals(False)
        self.chk_cache_enable.setChecked(s.get("cache.enabled", True))
        self.spin_cache_expire.setValue(s.get("cache.expire_hours", 24))
        self.chk_sched_enable.setChecked(s.get("scheduler.enabled", False))
        midx = self.combo_sched_mode.findData(s.get("scheduler.mode", "daily"))
        self.combo_sched_mode.setCurrentIndex(max(midx, 0))
        self.time_sched.setTime(QTime.fromString(s.get("scheduler.time", "07:00"), "HH:mm"))
        self.spin_mix_count.setValue(s.get("mix.default_count", 50))
        self.chk_mix_auto.setChecked(s.get("mix.auto_update", False))

    def _refresh_profile_combos(self, active_name: str) -> None:
        for c in [self.combo_profiles, self.combo_primary, self.combo_secondary]:
            c.blockSignals(True); c.clear()
        self.combo_secondary.addItem(tr(TKey.COMMON_NONE), "None")
        for p in self._profiles:
            for c in [self.combo_profiles, self.combo_primary, self.combo_secondary]: c.addItem(p.name, p.name)
        self.combo_profiles.setCurrentIndex(max(0, self.combo_profiles.findData(active_name)))
        s = self._context.settings
        self.combo_primary.setCurrentText(s.get("server.primary", "Local"))
        self.combo_secondary.setCurrentText(s.get("server.secondary", "None"))
        for c in [self.combo_profiles, self.combo_primary, self.combo_secondary]: c.blockSignals(False)
        self._on_profile_index_changed(self.combo_profiles.currentIndex())

    def _on_profile_index_changed(self, index: int) -> None:
        if 0 <= index < len(self._profiles):
            p = self._profiles[index]
            self.edit_prof_name.setText(p.name); self.edit_server_url.setText(p.url)
            self.edit_username.setText(p.username); self.edit_password.setText(p.password)
            self.lbl_test_status.setText(tr(TKey.SETTINGS_STATUS_NOT_TESTED)); self.lbl_test_status.setStyleSheet("color: gray;"); self._last_test_result = None

    def _on_add_profile(self) -> None:
        name = tr(TKey.SETTINGS_PROFILE_NEW_FORMAT, number=len(self._profiles)+1)
        self._profiles.append(ServerProfile(name=name, url="", username="", password=""))
        self._refresh_profile_combos(name)

    def _on_delete_profile(self) -> None:
        if len(self._profiles) <= 1:
            QMessageBox.warning(self, tr(TKey.SETTINGS_TITLE), tr(TKey.WARNING_PROFILE_REQUIRED))
            return
        idx = self.combo_profiles.currentIndex()
        if idx < 0 or idx >= len(self._profiles):
            return
        removed_name = self._profiles[idx].name
        if QMessageBox.question(self, tr(TKey.DIALOG_CONFIRM_DELETE_TITLE), tr(TKey.DIALOG_CONFIRM_DELETE_MSG, name=removed_name)) == QMessageBox.StandardButton.Yes:
            self._profiles.pop(idx)
            remaining_names = [profile.name for profile in self._profiles]
            settings = self._context.settings
            if settings.get("server.primary", "Local") == removed_name:
                settings.set("server.primary", remaining_names[0])
            if settings.get("server.secondary", "None") == removed_name:
                settings.set("server.secondary", "None")
            if settings.get("active_profile", "Local") == removed_name:
                settings.set("active_profile", remaining_names[0])
            self._refresh_profile_combos(settings.get("active_profile", remaining_names[0]))

    def _on_test_connection(self) -> None:
        self.lbl_test_status.setText(tr(TKey.SETTINGS_STATUS_CONNECTING))
        self.lbl_test_status.setStyleSheet("color: orange;")
        client = NavidromeClient(
            self.edit_server_url.text(),
            self.edit_username.text(),
            self.edit_password.text(),
            self._context.logger,
        )
        try:
            self._last_test_result = client.test_connection()
            self._update_status_label(self._last_test_result)
        finally:
            client.close()

    def _on_language_ui_changed(self) -> None:
        code = self.combo_lang.currentData()
        if code: TranslationManager.instance().load_language(code)

    def _on_about_clicked(self) -> None:
        AboutDialog(self).exec()

    def _on_save(self) -> None:
        """全ての情報を一括保存し、必要に応じて再起動を促す。"""
        s = self._context.settings
        old_primary = s.get("server.primary", "Local")
        old_secondary = s.get("server.secondary", "None")
        old_profiles = s.get("profiles", [])
        old_scheduler = (
            s.get("scheduler.enabled", False),
            s.get("scheduler.mode", "daily"),
            s.get("scheduler.time", "07:00"),
            s.get("scheduler.interval_hours", 6),
            s.get("mix.default_type", "Favorites Mix"),
            s.get("mix.default_count", 50),
            s.get("mix.auto_update", False),
        )

        primary_name = self.combo_primary.currentText()
        secondary_name = self.combo_secondary.currentText()
        idx = self.combo_profiles.currentIndex()
        if idx >= 0:
            old_profile_name = self._profiles[idx].name
            new_profile_name = self.edit_prof_name.text().strip()
            self.edit_prof_name.setText(new_profile_name)
            if not new_profile_name:
                QMessageBox.warning(self, tr(TKey.SETTINGS_TITLE), tr(TKey.SETTINGS_PROFILE_NAME_EMPTY))
                return
            if any(i != idx and p.name.casefold() == new_profile_name.casefold() for i, p in enumerate(self._profiles)):
                QMessageBox.warning(self, tr(TKey.SETTINGS_TITLE), tr(TKey.SETTINGS_PROFILE_NAME_DUPLICATE))
                return
            self._profiles[idx].name = new_profile_name
            self._profiles[idx].url = self.edit_server_url.text().strip()
            self._profiles[idx].username = self.edit_username.text().strip()
            self._profiles[idx].password = self.edit_password.text()
            if self.edit_password.text():
                self._profiles[idx].credential_missing = False
            if primary_name == old_profile_name:
                primary_name = new_profile_name
            if secondary_name == old_profile_name:
                secondary_name = new_profile_name

        s.set("profiles", [p.to_dict() for p in self._profiles])
        s.set("active_profile", self.edit_prof_name.text())
        s.set("server.primary", primary_name)
        s.set("server.secondary", secondary_name)
        s.set("language", self.combo_lang.currentData())
        s.set("scheduler.enabled", self.chk_sched_enable.isChecked())
        s.set("scheduler.mode", self.combo_sched_mode.currentData())
        s.set("scheduler.time", self.time_sched.time().toString("HH:mm"))
        s.set("cache.enabled", self.chk_cache_enable.isChecked())
        s.set("cache.expire_hours", self.spin_cache_expire.value())
        s.set("mix.default_count", self.spin_mix_count.value())
        s.set("mix.auto_update", self.chk_mix_auto.isChecked())
        s.set("connection.server_url", self.edit_server_url.text())
        s.set("connection.username", self.edit_username.text())

        new_profiles = [profile.to_dict() for profile in self._profiles]

        def find_profile(profiles, name):
            return next(
                (profile for profile in profiles if profile.get("name") == name),
                None,
            )

        old_primary_profile = find_profile(old_profiles, old_primary)
        old_secondary_profile = find_profile(old_profiles, old_secondary)
        new_primary_profile = find_profile(new_profiles, primary_name)
        new_secondary_profile = find_profile(new_profiles, secondary_name)
        conn_changed = (
            old_primary != primary_name
            or old_secondary != secondary_name
            or old_primary_profile != new_primary_profile
            or old_secondary_profile != new_secondary_profile
        )
        if not old_profiles:
            conn_changed = conn_changed or (
                s.get("connection.server_url", "") != self.edit_server_url.text().strip()
                or s.get("connection.username", "") != self.edit_username.text().strip()
                or s.get("connection.password", "") != self.edit_password.text()
            )
        new_scheduler = (
            s.get("scheduler.enabled", False),
            s.get("scheduler.mode", "daily"),
            s.get("scheduler.time", "07:00"),
            s.get("scheduler.interval_hours", 6),
            s.get("mix.default_type", "Favorites Mix"),
            s.get("mix.default_count", 50),
            s.get("mix.auto_update", False),
        )
        scheduler_changed = old_scheduler != new_scheduler

        # 接続テストと一般設定の保存を分離します。
        connection_candidate = None
        connection_error = None
        if conn_changed:
            profile_by_name = {profile.get("name"): profile for profile in new_profiles}
            candidates = [
                profile_by_name[name]
                for name in (primary_name, secondary_name)
                if profile_by_name.get(name) and profile_by_name[name].get("url")
            ]
            if candidates:
                connection_error = "設定は保存しましたが、Navidromeへの接続に失敗しました。"
                for profile in candidates:
                    candidate = NavidromeClient(
                        profile.get("url", ""), profile.get("username", ""),
                        profile.get("password", ""), self._context.logger,
                    )
                    try:
                        result = candidate.test_connection()
                    except (RuntimeError, ValueError, TypeError, AttributeError, KeyError) as exc:
                        result = None
                        connection_error = str(exc)
                    if result is not None and result.success:
                        connection_candidate = candidate
                        connection_error = None
                        break
                    if result is not None:
                        connection_error = result.error_message or connection_error
                    candidate.close()
            else:
                connection_candidate = NavidromeClient("", "", "", self._context.logger)

        try:
            s.save()
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            if connection_candidate:
                connection_candidate.close()
            QMessageBox.critical(
                self, tr(TKey.SETTINGS_TITLE), f"設定を保存できませんでした: {exc}",
            )
            return

        if connection_candidate:
            try:
                self._context.replace_connection_services_callback(connection_candidate)
                main_window = self.window()
                refresh_status = getattr(main_window, "retranslate_ui", None)
                if callable(refresh_status):
                    refresh_status()
            except (RuntimeError, AttributeError, TypeError) as exc:
                connection_candidate.close()
                connection_error = (
                    "設定は保存しましたが、実行中の接続先を切り替えられませんでした。"
                    "アプリケーションを再起動して接続状態をご確認ください。\n" + str(exc)
                )

        # 保存時に確定したcredential_targetをGUIモデルへ戻します。
        self._profiles = [ServerProfile.from_dict(item) for item in s.get("profiles", [])]

        scheduler = self._context.scheduler_service
        if scheduler:
            if not s.get("scheduler.enabled", False):
                scheduler.stop()
            elif scheduler_changed or connection_candidate:
                scheduler.start(
                    mode=s.get("scheduler.mode", "daily"),
                    target_time=s.get("scheduler.time", "07:00"),
                    interval_hours=s.get("scheduler.interval_hours", 6),
                    default_mix_type=s.get("mix.default_type", "Favorites Mix"),
                    default_count=s.get("mix.default_count", 50),
                    auto_overwrite=s.get("mix.auto_update", False),
                    run_on_startup=False,
                )

        if connection_error:
            QMessageBox.warning(self, tr(TKey.SETTINGS_TITLE), connection_error)
        else:
            QMessageBox.information(
                self, tr(TKey.DIALOG_SAVE_SUCCESS_TITLE), tr(TKey.DIALOG_SAVE_SUCCESS_MSG),
            )
        self._refresh_profile_combos(self.edit_prof_name.text())


