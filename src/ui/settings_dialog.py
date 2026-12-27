"""Uygulama ayarları penceresi (sağlayıcı, API anahtarı, model, kısayollar, tema)."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from src.config import PROVIDER_PRESETS, AppSettings
from src.hotkey_manager import parse_hotkey
from src.model_checker import check_model_availability
from src.ui.styles import get_palette


class _ModelTestWorker(QObject):
    finished = Signal(bool, str)

    def __init__(self, provider: str, model: str, api_key: str, base_url: str) -> None:
        super().__init__()
        self._provider = provider
        self._model = model
        self._api_key = api_key
        self._base_url = base_url

    def run(self) -> None:
        ok, msg = check_model_availability(
            provider=self._provider,
            model_name=self._model,
            api_key=self._api_key,
            base_url=self._base_url,
        )
        self.finished.emit(ok, msg)


class SettingsDialog(QDialog):
    """Yapay zeka sağlayıcısı, API anahtarı, model, tema ve global kısayol ayarları."""

    all_data_cleared = Signal()

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("FactLens AI — Ayarlar")
        self.setMinimumWidth(540)
        self._settings = settings
        self._gemini_key_buf = settings.gemini_api_key
        self._custom_key_buf = settings.custom_api_key
        self._active_provider = settings.provider
        self._test_thread: QThread | None = None
        self._test_worker: _ModelTestWorker | None = None
        pal = get_palette(settings.theme_mode)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)

        info_label = QLabel(
            "Google Gemini, Groq, OpenRouter, OpenAI, lokal Ollama veya API'siz "
            "Windows OCR + Web Arama modlarından istediğinizi seçebilirsiniz."
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet(f"color: {pal.text_secondary};")
        layout.addWidget(info_label)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        # Sağlayıcı seçimi
        self.provider_combo = QComboBox()
        for key, preset in PROVIDER_PRESETS.items():
            self.provider_combo.addItem(preset["label"], key)
        p_idx = self.provider_combo.findData(settings.provider)
        if p_idx >= 0:
            self.provider_combo.setCurrentIndex(p_idx)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        form.addRow("Yapay Zeka Sağlayıcısı:", self.provider_combo)

        # API Key + göster/gizle
        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.toggle_key_btn = QPushButton("Göster")
        self.toggle_key_btn.setFixedWidth(74)
        self.toggle_key_btn.clicked.connect(self._toggle_api_visibility)
        key_row.addWidget(self.api_key_edit)
        key_row.addWidget(self.toggle_key_btn)
        form.addRow("API Anahtarı:", key_row)

        self.get_key_btn = QPushButton("API Anahtarı Al / İndir ↗")
        self.get_key_btn.setObjectName("GhostButton")
        self.get_key_btn.clicked.connect(self._open_provider_url)
        form.addRow("", self.get_key_btn)

        # Base URL (OpenAI-uyumlu sağlayıcılar için)
        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("https://api.groq.com/openai/v1")
        form.addRow("Base URL:", self.base_url_edit)

        # Model seçimi + Test Et butonu
        model_row = QHBoxLayout()
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.test_model_btn = QPushButton("Modeli Test Et")
        self.test_model_btn.setObjectName("GhostButton")
        self.test_model_btn.setFixedWidth(120)
        self.test_model_btn.clicked.connect(self._on_test_model)
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(self.test_model_btn)
        form.addRow("Model:", model_row)

        self.test_status_lbl = QLabel("")
        self.test_status_lbl.setWordWrap(True)
        self.test_status_lbl.setVisible(False)
        form.addRow("", self.test_status_lbl)

        # Tema seçimi (Siyah / Beyaz)
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Siyah Tema (Koyu Monokrom)", "dark")
        self.theme_combo.addItem("Beyaz Tema (Açık Monokrom)", "light")
        theme_idx = self.theme_combo.findData(settings.theme_mode)
        if theme_idx >= 0:
            self.theme_combo.setCurrentIndex(theme_idx)
        form.addRow("Görünüm Teması:", self.theme_combo)

        # Kısayollar
        self.region_hk_edit = QLineEdit(settings.hotkey_region)
        self.region_hk_edit.setPlaceholderText("Örn: Ctrl+Shift+S")
        form.addRow("Bölge Tarama Kısayolu:", self.region_hk_edit)

        self.fullscreen_hk_edit = QLineEdit(settings.hotkey_fullscreen)
        self.fullscreen_hk_edit.setPlaceholderText("Örn: Ctrl+Shift+F")
        form.addRow("Tam Ekran Kısayolu:", self.fullscreen_hk_edit)

        hk_hint = QLabel("Desteklenen tuşlar: Ctrl, Shift, Alt, Win + A-Z, 0-9, F1-F12, PrintScreen")
        hk_hint.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px;")
        form.addRow("", hk_hint)

        # Seçenekler
        self.save_shots_chk = QCheckBox("Yakalanan ekran görüntülerini geçmişte sakla")
        self.save_shots_chk.setChecked(settings.save_screenshots)
        form.addRow("", self.save_shots_chk)

        self.tray_chk = QCheckBox("Pencere kapatıldığında sistem tepsisinde arka planda çalışmaya devam et")
        self.tray_chk.setChecked(settings.minimize_to_tray)
        form.addRow("", self.tray_chk)

        self.auto_open_chk = QCheckBox("Doğrulama tamamlanınca ana pencereyi öne getir")
        self.auto_open_chk.setChecked(settings.auto_open_on_verify)
        form.addRow("", self.auto_open_chk)

        self.hud_chk = QCheckBox("Ekran tarama sonrası mini yüzen önizleme (Floating HUD) göster")
        self.hud_chk.setChecked(settings.show_floating_hud)
        form.addRow("", self.hud_chk)

        layout.addLayout(form)

        # Alt butonlar
        btn_row = QHBoxLayout()
        self.wipe_data_btn = QPushButton("Tüm Verileri Sil")
        self.wipe_data_btn.setObjectName("DangerButton")
        self.wipe_data_btn.setToolTip(
            "Tüm geçmişi, ekran görüntülerini ve kayıtlı ayarları/API anahtarlarını siler"
        )
        self.wipe_data_btn.clicked.connect(self._on_wipe_all_data)
        btn_row.addWidget(self.wipe_data_btn)

        btn_row.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.setObjectName("GhostButton")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Kaydet")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        self._sync_provider_fields(initial=True)

    def _on_provider_changed(self) -> None:
        # Önceki sağlayıcının anahtarını bellekte sakla
        if self._active_provider == "gemini":
            self._gemini_key_buf = self.api_key_edit.text().strip()
        elif self._active_provider != "local":
            self._custom_key_buf = self.api_key_edit.text().strip()

        self._active_provider = str(self.provider_combo.currentData() or "gemini")
        self._sync_provider_fields(initial=False)

    def _sync_provider_fields(self, initial: bool) -> None:
        provider = str(self.provider_combo.currentData() or "gemini")
        preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["gemini"])

        self.model_combo.clear()
        self.model_combo.addItems(preset["models"])

        if provider == "gemini":
            self.api_key_edit.setEnabled(True)
            self.api_key_edit.setText(self._gemini_key_buf)
            self.api_key_edit.setPlaceholderText("AIza...")
            self.base_url_edit.setEnabled(False)
            self.base_url_edit.setText("")
            current_model = self._settings.model_name if initial else preset["default_model"]
        elif provider == "local":
            self.api_key_edit.setEnabled(False)
            self.api_key_edit.setText("")
            self.api_key_edit.setPlaceholderText("API anahtarı gerekmez")
            self.base_url_edit.setEnabled(False)
            self.base_url_edit.setText("")
            current_model = "local-ocr-web"
        else:
            self.api_key_edit.setEnabled(True)
            self.api_key_edit.setText(self._custom_key_buf)
            self.api_key_edit.setPlaceholderText(
                "API Anahtarı" if preset["requires_key"] else "Opsiyonel (Ollama için boş bırakın)"
            )
            self.base_url_edit.setEnabled(True)
            if initial and self._settings.custom_base_url:
                self.base_url_edit.setText(self._settings.custom_base_url)
            else:
                self.base_url_edit.setText(preset["base_url"])
            current_model = (
                self._settings.custom_model
                if (initial and self._settings.custom_model)
                else preset["default_model"]
            )

        idx = self.model_combo.findText(current_model)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        else:
            self.model_combo.setCurrentText(current_model)

        self.get_key_btn.setVisible(bool(preset["key_url"]))
        if hasattr(self, "test_status_lbl"):
            self.test_status_lbl.setVisible(False)

    def _on_test_model(self) -> None:
        if self._test_thread is not None and self._test_thread.isRunning():
            return
        pal = get_palette(self._settings.theme_mode)
        provider = str(self.provider_combo.currentData() or "gemini")
        model = self.model_combo.currentText().strip()
        api_key = self.api_key_edit.text().strip()
        base_url = self.base_url_edit.text().strip()

        self.test_model_btn.setEnabled(False)
        self.test_status_lbl.setText("Model ve bağlantı kontrol ediliyor...")
        self.test_status_lbl.setStyleSheet(f"color: {pal.text_secondary}; font-size: 11px;")
        self.test_status_lbl.setVisible(True)

        self._test_thread = QThread(self)
        self._test_worker = _ModelTestWorker(provider, model, api_key, base_url)
        self._test_worker.moveToThread(self._test_thread)
        self._test_thread.started.connect(self._test_worker.run)
        self._test_worker.finished.connect(self._on_test_finished)
        self._test_worker.finished.connect(self._test_thread.quit)
        self._test_thread.finished.connect(self._cleanup_test_worker)
        self._test_thread.start()

    def _on_test_finished(self, ok: bool, message: str) -> None:
        pal = get_palette(self._settings.theme_mode)
        self.test_model_btn.setEnabled(True)
        prefix = "✓ " if ok else "✕ "
        color = pal.text_primary if ok else pal.text_secondary
        self.test_status_lbl.setText(f"{prefix}{message}")
        self.test_status_lbl.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: {'700' if ok else '600'};"
        )
        self.test_status_lbl.setVisible(True)

    def _cleanup_test_worker(self) -> None:
        if self._test_worker is not None:
            self._test_worker.deleteLater()
            self._test_worker = None
        if self._test_thread is not None:
            self._test_thread.deleteLater()
            self._test_thread = None

    def _open_provider_url(self) -> None:
        provider = str(self.provider_combo.currentData() or "gemini")
        url = PROVIDER_PRESETS.get(provider, {}).get("key_url", "")
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _on_wipe_all_data(self) -> None:
        ans = QMessageBox.warning(
            self,
            "Tüm Verileri Sil",
            "Tüm doğrulama geçmişi, kaydedilen ekran görüntüleri, API anahtarları ve ayarlar "
            "kalıcı olarak silinecek.\n\nDevam etmek istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        self._settings = AppSettings()
        self._gemini_key_buf = ""
        self._custom_key_buf = ""
        self._active_provider = self._settings.provider

        p_idx = self.provider_combo.findData(self._settings.provider)
        if p_idx >= 0:
            self.provider_combo.setCurrentIndex(p_idx)
        t_idx = self.theme_combo.findData(self._settings.theme_mode)
        if t_idx >= 0:
            self.theme_combo.setCurrentIndex(t_idx)

        self.region_hk_edit.setText(self._settings.hotkey_region)
        self.fullscreen_hk_edit.setText(self._settings.hotkey_fullscreen)
        self.save_shots_chk.setChecked(self._settings.save_screenshots)
        self.tray_chk.setChecked(self._settings.minimize_to_tray)
        self.auto_open_chk.setChecked(self._settings.auto_open_on_verify)
        self.hud_chk.setChecked(self._settings.show_floating_hud)
        self._sync_provider_fields(initial=True)

        self.all_data_cleared.emit()
        QMessageBox.information(
            self,
            "Veriler Silindi",
            "Tüm veriler temizlendi ve ayarlar varsayılana sıfırlandı.",
        )

    def _toggle_api_visibility(self) -> None:
        if self.api_key_edit.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("Gizle")
        else:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("Göster")

    def _on_save(self) -> None:
        region_hk = self.region_hk_edit.text().strip()
        full_hk = self.fullscreen_hk_edit.text().strip()

        try:
            parse_hotkey(region_hk)
            parse_hotkey(full_hk)
        except ValueError as exc:
            QMessageBox.warning(self, "Geçersiz Kısayol", str(exc))
            return

        if region_hk.upper() == full_hk.upper():
            QMessageBox.warning(
                self,
                "Çakışan Kısayol",
                "Bölge tarama ve tam ekran tarama kısayolları aynı olamaz.",
            )
            return

        self.accept()

    def build_settings(self) -> AppSettings:
        """Form değerlerinden yeni AppSettings nesnesi üretir."""
        provider = str(self.provider_combo.currentData() or "gemini")
        selected_model = self.model_combo.currentText().strip()

        gemini_key = self._gemini_key_buf
        custom_key = self._custom_key_buf
        model_name = self._settings.model_name
        custom_model = self._settings.custom_model
        custom_base_url = self._settings.custom_base_url

        if provider == "gemini":
            gemini_key = self.api_key_edit.text().strip()
            model_name = selected_model or "gemini-3.5-flash-lite"
        elif provider != "local":
            custom_key = self.api_key_edit.text().strip()
            custom_base_url = self.base_url_edit.text().strip()
            custom_model = selected_model or PROVIDER_PRESETS[provider]["default_model"]

        return AppSettings(
            provider=provider,
            gemini_api_key=gemini_key,
            model_name=model_name,
            custom_api_key=custom_key,
            custom_base_url=custom_base_url,
            custom_model=custom_model,
            hotkey_region=self.region_hk_edit.text().strip(),
            hotkey_fullscreen=self.fullscreen_hk_edit.text().strip(),
            save_screenshots=self.save_shots_chk.isChecked(),
            minimize_to_tray=self.tray_chk.isChecked(),
            auto_open_on_verify=self.auto_open_chk.isChecked(),
            response_language=self._settings.response_language,
            theme_mode=str(self.theme_combo.currentData() or "dark"),
            show_floating_hud=self.hud_chk.isChecked(),
        )
