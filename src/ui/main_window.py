"""FactLens AI ana masaüstü penceresi, sistem tepsisi ve modern monokrom arayüz."""

from __future__ import annotations

from pathlib import Path
import shutil
from typing import Optional
from urllib.parse import urlparse

from PIL import Image
from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from src.config import (
    CAPTURES_DIR,
    DEFAULT_SETTINGS_PATH,
    PROVIDER_PRESETS,
    AppSettings,
    ensure_data_dirs,
    save_settings,
)
from src.database import VALID_VERDICTS, HistoryDatabase, VerificationRecord
from src.gemini_verifier import GeminiFactVerifier, VerificationResult
from src.hotkey_manager import GlobalHotkeyManager
from src.openai_compat_verifier import OpenAICompatibleVerifier
from src.screen_capture import capture_virtual_screen, save_capture_image
from src.ui.floating_hud import FloatingHud
from src.ui.settings_dialog import SettingsDialog
from src.ui.snip_overlay import SnippingOverlay
from src.ui.styles import (
    build_stylesheet,
    create_app_icon,
    format_verdict_label,
    get_palette,
    get_verdict_colors,
)


class VerificationWorker(QObject):
    """Gemini Vision + Google Search çağrısını arka plan iş parçacığında çalıştırır."""

    finished = Signal(object, str, str, str)  # VerificationResult, mode, shot_path, user_note
    failed = Signal(str)

    def __init__(
        self,
        verifier: object,
        mode: str,
        image: Optional[Image.Image] = None,
        text: str = "",
        user_question: str = "",
        screenshot_path: str = "",
        language: str = "Türkçe",
    ) -> None:
        super().__init__()
        self._verifier = verifier
        self._mode = mode
        self._image = image
        self._text = text
        self._user_question = user_question
        self._screenshot_path = screenshot_path
        self._language = language

    def run(self) -> None:
        try:
            if self._image is not None:
                result = self._verifier.verify_image(
                    self._image,
                    user_question=self._user_question,
                    language=self._language,
                )
            else:
                result = self._verifier.verify_text(
                    self._text,
                    language=self._language,
                )
            self.finished.emit(result, self._mode, self._screenshot_path, self._user_question)
        except Exception as exc:
            self.failed.emit(str(exc))


class ImagePreviewDialog(QDialog):
    """Geçmişteki ekran görüntüsünü büyük boyutta gösterir."""

    def __init__(self, image_path: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Ekran Görüntüsü — {image_path.name}")
        self.resize(920, 620)
        layout = QVBoxLayout(self)

        label = QLabel()
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap(str(image_path))
        if not pix.isNull():
            scaled = pix.scaled(
                880,
                560,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            label.setPixmap(scaled)
        else:
            label.setText("Görsel yüklenemedi.")
        layout.addWidget(label)


class HistoryCardWidget(QWidget):
    """Sol geçmiş listesinde modern monokrom kart görünümü sunar."""

    def __init__(self, rec: VerificationRecord, theme_mode: str = "dark") -> None:
        super().__init__()
        pal = get_palette(theme_mode)
        bg, border, fg = get_verdict_colors(rec.verdict, theme_mode)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        # Üst satır: Karar rozeti + güven skoru & favori
        top = QHBoxLayout()
        top.setSpacing(6)

        pill = QLabel(format_verdict_label(rec.verdict))
        pill.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border};"
            " padding: 2px 8px; border-radius: 999px; font-size: 10px; font-weight: 700;"
        )
        top.addWidget(pill)
        top.addStretch()

        if rec.is_favorite:
            star_lbl = QLabel("★")
            star_lbl.setStyleSheet(f"color: {pal.text_primary}; font-size: 12px;")
            top.addWidget(star_lbl)

        score_lbl = QLabel(f"%{rec.confidence_score}")
        score_lbl.setStyleSheet(
            f"color: {pal.text_secondary}; font-size: 11px; font-weight: 700;"
        )
        top.addWidget(score_lbl)
        layout.addLayout(top)

        # Orta satır: İddia özeti
        claim_preview = (rec.main_claim or rec.summary or rec.extracted_text or "Kayıt").strip()
        if len(claim_preview) > 76:
            claim_preview = claim_preview[:73] + "..."
        title_lbl = QLabel(claim_preview)
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(
            f"color: {pal.text_primary}; font-size: 12px; font-weight: 600;"
        )
        layout.addWidget(title_lbl)

        # Alt satır: Zaman damgası + yakalama modu
        mode_names = {
            "region": "Bölge",
            "fullscreen": "Tam Ekran",
            "image": "Görsel",
            "text": "Metin",
        }
        stamp = rec.created_at[:16].replace("T", " ")
        mode_label = mode_names.get(rec.capture_mode, rec.capture_mode)
        meta_lbl = QLabel(f"{stamp}  •  {mode_label}")
        meta_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 10px;")
        layout.addWidget(meta_lbl)


class MainWindow(QMainWindow):
    """FactLens AI ana uygulama penceresi."""

    def __init__(
        self,
        settings: AppSettings,
        db: HistoryDatabase,
        hotkey_manager: GlobalHotkeyManager,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.db = db
        self.hotkey_manager = hotkey_manager

        self._active_record: Optional[VerificationRecord] = None
        self._worker_thread: Optional[QThread] = None
        self._worker: Optional[VerificationWorker] = None
        self._overlay: Optional[SnippingOverlay] = None
        self._is_quitting = False
        self._was_hidden_for_capture = False
        self._capture_from_hotkey = False
        self._hotkeys_ok = False
        self._hotkey_errors = ""
        self._hud = FloatingHud(theme_mode=self.settings.theme_mode)
        self._hud.open_details_requested.connect(self._on_hud_open_details)

        self.setWindowTitle("FactLens AI — Bilgi Doğrulama Platformu")
        self.resize(1260, 790)
        self.setMinimumSize(980, 640)

        self._build_ui()
        self._setup_tray()
        self._connect_hotkeys()
        self._apply_theme()
        self.refresh_history()

        records = self.db.list_records(limit=1)
        if records:
            self._select_history_by_id(records[0].id)
        else:
            self._render_empty_state()

    # ------------------------------------------------------------------ UI Kurulumu
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Üst Başlık Çubuğu
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(68)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 10, 20, 10)
        header_layout.setSpacing(10)

        self.logo_lbl = QLabel()
        self.logo_lbl.setFixedSize(32, 32)
        header_layout.addWidget(self.logo_lbl)

        title_lbl = QLabel("FactLens AI")
        title_lbl.setObjectName("BrandTitle")
        header_layout.addWidget(title_lbl)

        header_layout.addStretch()

        self.hotkey_badge = QLabel()
        self.hotkey_badge.setVisible(False)
        header_layout.addWidget(self.hotkey_badge)

        self.region_btn = QPushButton("Bölge Tara")
        self.region_btn.setObjectName("PrimaryButton")
        self.region_btn.clicked.connect(lambda: self.trigger_region_capture(from_hotkey=False))
        header_layout.addWidget(self.region_btn)

        self.fullscreen_btn = QPushButton("Tüm Ekran")
        self.fullscreen_btn.setObjectName("SecondaryButton")
        self.fullscreen_btn.clicked.connect(
            lambda: self.trigger_fullscreen_capture(from_hotkey=False)
        )
        header_layout.addWidget(self.fullscreen_btn)

        self.upload_btn = QPushButton("Görsel")
        self.upload_btn.setObjectName("GhostButton")
        self.upload_btn.setToolTip("Bilgisayardan görsel yükle")
        self.upload_btn.clicked.connect(self._on_upload_image)
        header_layout.addWidget(self.upload_btn)

        self.theme_toggle_btn = QPushButton()
        self.theme_toggle_btn.setObjectName("GhostButton")
        self.theme_toggle_btn.setToolTip("Siyah / Beyaz tema arasında geçiş yap")
        self.theme_toggle_btn.clicked.connect(self._toggle_theme)
        header_layout.addWidget(self.theme_toggle_btn)

        self.settings_btn = QPushButton("Ayarlar")
        self.settings_btn.setObjectName("GhostButton")
        self.settings_btn.clicked.connect(self._open_settings)
        header_layout.addWidget(self.settings_btn)

        root_layout.addWidget(header)

        # Ana Bölünmüş Alan
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        root_layout.addWidget(splitter, 1)

        # SOL PANEL: Geçmiş
        sidebar = QFrame()
        sidebar.setObjectName("SidebarPanel")
        sidebar.setMinimumWidth(320)
        sidebar.setMaximumWidth(440)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 16, 14, 14)
        sb_layout.setSpacing(10)

        sb_title_row = QHBoxLayout()
        sb_title = QLabel("ARAMA GEÇMİŞİ")
        sb_title.setObjectName("SectionTitle")
        self.stats_lbl = QLabel("0 kayıt")
        sb_title_row.addWidget(sb_title)
        sb_title_row.addStretch()
        sb_title_row.addWidget(self.stats_lbl)
        sb_layout.addLayout(sb_title_row)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Geçmişte iddia veya metin ara...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.refresh_history)
        sb_layout.addWidget(self.search_input)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.verdict_filter = QComboBox()
        self.verdict_filter.addItem("TÜMÜ")
        for v in VALID_VERDICTS:
            self.verdict_filter.addItem(v)
        self.verdict_filter.currentTextChanged.connect(self.refresh_history)
        filter_row.addWidget(self.verdict_filter, 1)

        self.fav_filter_btn = QPushButton("★")
        self.fav_filter_btn.setCheckable(True)
        self.fav_filter_btn.setToolTip("Yalnızca favorileri göster")
        self.fav_filter_btn.setFixedWidth(38)
        self.fav_filter_btn.toggled.connect(self.refresh_history)
        filter_row.addWidget(self.fav_filter_btn)
        sb_layout.addLayout(filter_row)

        self.history_list = QListWidget()
        self.history_list.setSpacing(2)
        self.history_list.currentItemChanged.connect(self._on_history_selection_changed)
        sb_layout.addWidget(self.history_list, 1)

        sb_actions = QHBoxLayout()
        sb_actions.setSpacing(8)
        self.delete_btn = QPushButton("Seçiliyi Sil")
        self.delete_btn.setObjectName("GhostButton")
        self.delete_btn.clicked.connect(self._on_delete_selected)
        self.clear_btn = QPushButton("Tümünü Temizle")
        self.clear_btn.setObjectName("DangerButton")
        self.clear_btn.clicked.connect(self._on_clear_history)
        sb_actions.addWidget(self.delete_btn)
        sb_actions.addWidget(self.clear_btn)
        sb_layout.addLayout(sb_actions)

        splitter.addWidget(sidebar)

        # SAĞ PANEL: Doğrulama Alanı
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(22, 18, 22, 18)
        right_layout.setSpacing(14)

        # Modern Komut Çubuğu
        prompt_card = QFrame()
        prompt_card.setObjectName("CommandBar")
        prompt_row = QHBoxLayout(prompt_card)
        prompt_row.setContentsMargins(14, 8, 10, 8)
        prompt_row.setSpacing(10)

        self.claim_input = QLineEdit()
        self.claim_input.setObjectName("CommandInput")
        self.claim_input.setPlaceholderText(
            "Doğrulanacak bir haber başlığı / iddia yazın veya ekran tarama için ek soru ekleyin..."
        )
        self.claim_input.returnPressed.connect(self._on_verify_text_clicked)
        prompt_row.addWidget(self.claim_input, 1)

        self.verify_text_btn = QPushButton("Doğrula →")
        self.verify_text_btn.setObjectName("PrimaryButton")
        self.verify_text_btn.clicked.connect(self._on_verify_text_clicked)
        prompt_row.addWidget(self.verify_text_btn)
        right_layout.addWidget(prompt_card)

        # Yükleniyor Banner'ı
        self.loading_banner = QFrame()
        self.loading_banner.setObjectName("StatusBanner")
        self.loading_banner.setVisible(False)
        lb_layout = QHBoxLayout(self.loading_banner)
        lb_layout.setContentsMargins(16, 12, 16, 12)
        self.loading_label = QLabel(
            "Ekran okunuyor ve internet kaynaklarıyla doğrulanıyor..."
        )
        self.loading_label.setStyleSheet("font-weight: 600;")
        lb_layout.addWidget(self.loading_label)
        lb_layout.addStretch()
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setFixedWidth(180)
        lb_layout.addWidget(self.loading_bar)
        right_layout.addWidget(self.loading_banner)

        # Kaydırılabilir Sonuç İçeriği
        scroll = QScrollArea()
        scroll.setObjectName("DetailScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.viewport().setObjectName("DetailViewport")
        self.detail_container = QWidget()
        self.detail_container.setObjectName("DetailContainer")
        self.detail_layout = QVBoxLayout(self.detail_container)
        self.detail_layout.setContentsMargins(0, 0, 6, 0)
        self.detail_layout.setSpacing(14)
        scroll.setWidget(self.detail_container)
        right_layout.addWidget(scroll, 1)

        splitter.addWidget(right_panel)
        splitter.setSizes([350, 910])

        self._update_button_labels()

    def _apply_theme(self) -> None:
        """Seçili siyah/beyaz monokrom temayı tüm arayüze uygular."""
        mode = self.settings.theme_mode
        pal = get_palette(mode)

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(mode))
            app.setWindowIcon(create_app_icon(64, mode))

        icon = create_app_icon(64, mode)
        self.setWindowIcon(icon)
        self.logo_lbl.setPixmap(icon.pixmap(32, 32))
        if hasattr(self, "tray_icon"):
            self.tray_icon.setIcon(icon)

        self.stats_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px;")
        self.theme_toggle_btn.setText("☀ Beyaz" if mode == "dark" else "☾ Siyah")
        self._update_hotkey_badge_style()

    def _toggle_theme(self) -> None:
        new_mode = "light" if self.settings.theme_mode == "dark" else "dark"
        self.settings.theme_mode = new_mode
        self.settings = save_settings(self.settings)
        self._apply_theme()
        self.refresh_history()
        if self._active_record is not None:
            self._render_record(self._active_record)
        else:
            self._render_empty_state()

    def _setup_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(create_app_icon(64, self.settings.theme_mode), self)
        self.tray_icon.setToolTip("FactLens AI — Ekran Bilgi Doğrulayıcı")

        tray_menu = QMenu()
        act_region = QAction("Bölge Seçerek Tara", self)
        act_region.triggered.connect(lambda: self.trigger_region_capture(from_hotkey=True))
        act_full = QAction("Tüm Ekranı Tara", self)
        act_full.triggered.connect(lambda: self.trigger_fullscreen_capture(from_hotkey=True))
        act_show = QAction("Pencereyi Göster", self)
        act_show.triggered.connect(self._restore_window)
        act_quit = QAction("Çıkış", self)
        act_quit.triggered.connect(self._quit_app)

        tray_menu.addAction(act_region)
        tray_menu.addAction(act_full)
        tray_menu.addSeparator()
        tray_menu.addAction(act_show)
        tray_menu.addAction(act_quit)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self._on_tray_activated)
        self.tray_icon.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_window()

    def _restore_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        self._is_quitting = True
        self.hotkey_manager.unregister_all()
        self._hud.close()
        self.tray_icon.hide()
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self._is_quitting and self.settings.minimize_to_tray and self.tray_icon.isVisible():
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "FactLens AI arka planda çalışıyor",
                f"Ekran taramak için {self.settings.hotkey_region} kısayolunu kullanabilirsiniz.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return
        self.hotkey_manager.unregister_all()
        self._hud.close()
        self.tray_icon.hide()
        super().closeEvent(event)
        QApplication.quit()

    # ------------------------------------------------------------------ Kısayollar
    def _connect_hotkeys(self) -> None:
        self.hotkey_manager.hotkey_triggered.connect(self._on_global_hotkey)
        self._register_configured_hotkeys()

    def _register_configured_hotkeys(self) -> None:
        self.hotkey_manager.unregister_all()
        ok_reg, err_reg = self.hotkey_manager.register("region", self.settings.hotkey_region)
        ok_full, err_full = self.hotkey_manager.register(
            "fullscreen", self.settings.hotkey_fullscreen
        )
        self._hotkeys_ok = bool(ok_reg and ok_full)
        self._hotkey_errors = " | ".join(e for e in (err_reg, err_full) if e)
        self._update_hotkey_badge_style()

    def _update_hotkey_badge_style(self) -> None:
        pal = get_palette(self.settings.theme_mode)
        if self._hotkeys_ok:
            self.hotkey_badge.setVisible(False)
        else:
            self.hotkey_badge.setVisible(True)
            self.hotkey_badge.setText("Kısayol Çakışması")
            self.hotkey_badge.setStyleSheet(
                f"background-color: {pal.surface_alt}; color: {pal.text_secondary};"
                f" border: 1px dashed {pal.border_strong}; padding: 5px 10px;"
                " border-radius: 999px; font-size: 11px; font-weight: 600;"
            )
            self.hotkey_badge.setToolTip(self._hotkey_errors)

    def _update_button_labels(self) -> None:
        self.region_btn.setText("Bölge Tara")
        self.region_btn.setToolTip(f"Seçili alanı tara ({self.settings.hotkey_region})")
        self.fullscreen_btn.setText("Tüm Ekran")
        self.fullscreen_btn.setToolTip(f"Tüm ekranı tara ({self.settings.hotkey_fullscreen})")

    def _on_global_hotkey(self, action_name: str) -> None:
        if action_name == "region":
            self.trigger_region_capture(from_hotkey=True)
        elif action_name == "fullscreen":
            self.trigger_fullscreen_capture(from_hotkey=True)

    # ------------------------------------------------------------------ Ekran Tarama Akışı
    def _ensure_api_key_ready(self) -> bool:
        provider = self.settings.provider
        if provider in ("gemini", "local", "ollama"):
            return True
        preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["gemini"])
        if not preset["requires_key"] or self.settings.custom_api_key.strip():
            return True
        ans = QMessageBox.question(
            self,
            "API Anahtarı Gerekli",
            f"Seçili sağlayıcı ({preset['label']}) için API anahtarı girmelisiniz.\n"
            "Şimdi Ayarlar penceresini açmak ister misiniz?",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._open_settings()
        else:
            return False
        new_provider = self.settings.provider
        if new_provider in ("gemini", "local", "ollama"):
            return True
        return bool(self.settings.custom_api_key.strip())

    def trigger_region_capture(self, from_hotkey: bool = False) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            return
        if not self._ensure_api_key_ready():
            return

        self._capture_from_hotkey = from_hotkey
        if not from_hotkey and self.isVisible() and not self.isMinimized():
            self._was_hidden_for_capture = True
            self.hide()
            QTimer.singleShot(280, self._open_snip_overlay)
        else:
            self._was_hidden_for_capture = False
            QTimer.singleShot(60, self._open_snip_overlay)

    def _open_snip_overlay(self) -> None:
        try:
            full_img, _ = capture_virtual_screen()
        except Exception as exc:
            if self._was_hidden_for_capture:
                self._restore_window()
            QMessageBox.critical(self, "Ekran Yakalama Hatası", str(exc))
            return

        self._overlay = SnippingOverlay(full_img)
        self._overlay.region_captured.connect(self._on_region_captured)
        self._overlay.cancelled.connect(self._on_snip_cancelled)
        self._overlay.start()

    def _on_snip_cancelled(self) -> None:
        self._overlay = None
        if self._was_hidden_for_capture:
            self._was_hidden_for_capture = False
            self._restore_window()

    def _on_region_captured(self, cropped_image: Image.Image) -> None:
        self._overlay = None
        if self._was_hidden_for_capture:
            self._was_hidden_for_capture = False
            self._restore_window()
        self._start_image_verification(cropped_image, mode="region")

    def trigger_fullscreen_capture(self, from_hotkey: bool = False) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            return
        if not self._ensure_api_key_ready():
            return

        self._capture_from_hotkey = from_hotkey
        if not from_hotkey and self.isVisible() and not self.isMinimized():
            self._was_hidden_for_capture = True
            self.hide()
            QTimer.singleShot(280, self._capture_and_verify_fullscreen)
        else:
            self._was_hidden_for_capture = False
            QTimer.singleShot(60, self._capture_and_verify_fullscreen)

    def _capture_and_verify_fullscreen(self) -> None:
        try:
            full_img, _ = capture_virtual_screen()
        except Exception as exc:
            if self._was_hidden_for_capture:
                self._restore_window()
            QMessageBox.critical(self, "Ekran Yakalama Hatası", str(exc))
            return

        if self._was_hidden_for_capture:
            self._was_hidden_for_capture = False
            self._restore_window()

        self._start_image_verification(full_img, mode="fullscreen")

    def _on_upload_image(self) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            return
        if not self._ensure_api_key_ready():
            return

        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Doğrulanacak Ekran Görüntüsünü Seçin",
            "",
            "Görseller (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not path_str:
            return
        try:
            img = Image.open(path_str)
            img.load()
        except Exception as exc:
            QMessageBox.critical(self, "Görsel Açılamadı", str(exc))
            return

        self._start_image_verification(img, mode="image")

    def _on_verify_text_clicked(self) -> None:
        if self._worker_thread is not None and self._worker_thread.isRunning():
            return
        text = self.claim_input.text().strip()
        if not text:
            QMessageBox.information(
                self,
                "Metin Girilmedi",
                "Doğrulanacak bir haber başlığı veya iddia yazın ya da ekran tarama butonlarını kullanın.",
            )
            return
        if not self._ensure_api_key_ready():
            return

        self._start_worker(mode="text", text=text)

    def _start_image_verification(self, image: Image.Image, mode: str) -> None:
        shot_path = ""
        if self.settings.save_screenshots:
            ensure_data_dirs()
            saved = save_capture_image(image, CAPTURES_DIR, prefix=mode)
            shot_path = str(saved)

        user_q = self.claim_input.text().strip()
        self._start_worker(
            mode=mode,
            image=image,
            user_question=user_q,
            screenshot_path=shot_path,
        )

    def _start_worker(
        self,
        mode: str,
        image: Optional[Image.Image] = None,
        text: str = "",
        user_question: str = "",
        screenshot_path: str = "",
    ) -> None:
        self._set_busy(True)
        if self.settings.show_floating_hud and mode in ("region", "fullscreen"):
            self._hud.show_loading(self.settings.theme_mode)

        provider = self.settings.provider
        preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["gemini"])

        if provider == "gemini":
            verifier: object = GeminiFactVerifier(
                api_key=self.settings.gemini_api_key,
                model_name=self.settings.model_name,
            )
        elif provider == "local":
            verifier = GeminiFactVerifier(
                api_key="",
                model_name="local-ocr-web",
                auto_local_fallback=True,
            )
        else:
            verifier = OpenAICompatibleVerifier(
                base_url=self.settings.custom_base_url or preset["base_url"],
                model_name=self.settings.custom_model or preset["default_model"],
                api_key=self.settings.custom_api_key,
                provider_label=preset["label"],
                requires_key=preset["requires_key"],
            )

        self._worker_thread = QThread(self)
        self._worker = VerificationWorker(
            verifier=verifier,
            mode=mode,
            image=image,
            text=text,
            user_question=user_question,
            screenshot_path=screenshot_path,
            language=self.settings.response_language,
        )
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_verification_finished)
        self._worker.failed.connect(self._on_verification_failed)
        self._worker.finished.connect(self._worker_thread.quit)
        self._worker.failed.connect(self._worker_thread.quit)
        self._worker_thread.finished.connect(self._cleanup_worker)
        self._worker_thread.start()

    def _cleanup_worker(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._worker_thread is not None:
            self._worker_thread.deleteLater()
            self._worker_thread = None

    def _set_busy(self, busy: bool) -> None:
        self.loading_banner.setVisible(busy)
        self.region_btn.setEnabled(not busy)
        self.fullscreen_btn.setEnabled(not busy)
        self.upload_btn.setEnabled(not busy)
        self.verify_text_btn.setEnabled(not busy)

    def _on_verification_finished(
        self,
        result: VerificationResult,
        mode: str,
        screenshot_path: str,
        user_note: str,
    ) -> None:
        self._set_busy(False)
        record = result.to_record(
            capture_mode=mode,
            screenshot_path=screenshot_path,
            model_name=result.used_model or self.settings.model_name,
            user_note=user_note,
        )
        if mode == "text" and not record.extracted_text:
            record.extracted_text = self.claim_input.text().strip()

        saved_record = self.db.add_record(record)
        if mode == "text":
            self.claim_input.clear()

        self.refresh_history()
        self._select_history_by_id(saved_record.id)

        use_hud = self.settings.show_floating_hud and mode in ("region", "fullscreen")
        if use_hud:
            self._hud.show_result(saved_record, self.settings.theme_mode)
            if not self._capture_from_hotkey and self.settings.auto_open_on_verify:
                self._restore_window()
        elif self.settings.auto_open_on_verify:
            self._restore_window()

        if self.tray_icon.isVisible() and not use_hud:
            self.tray_icon.showMessage(
                f"Sonuç: {saved_record.verdict} (%{saved_record.confidence_score})",
                saved_record.main_claim or saved_record.summary,
                QSystemTrayIcon.MessageIcon.Information,
                3500,
            )

    def _on_verification_failed(self, error_msg: str) -> None:
        self._set_busy(False)
        if self.settings.show_floating_hud and self._hud.isVisible():
            self._hud.show_error(error_msg, self.settings.theme_mode)
            if self._capture_from_hotkey:
                return
        if self.settings.auto_open_on_verify:
            self._restore_window()
        QMessageBox.critical(
            self,
            "Doğrulama Hatası",
            f"Gemini ile doğrulama sırasında bir hata oluştu:\n\n{error_msg}",
        )

    def _on_hud_open_details(self, record_id: int) -> None:
        self._select_history_by_id(record_id)
        self._restore_window()

    # ------------------------------------------------------------------ Geçmiş Yönetimi
    def refresh_history(self) -> None:
        query = self.search_input.text() if hasattr(self, "search_input") else ""
        verdict = self.verdict_filter.currentText() if hasattr(self, "verdict_filter") else "TÜMÜ"
        fav_only = self.fav_filter_btn.isChecked() if hasattr(self, "fav_filter_btn") else False

        records = self.db.list_records(
            search_query=query,
            verdict_filter=verdict,
            favorites_only=fav_only,
        )
        stats = self.db.get_stats()
        total = stats.get("total", 0)
        self.stats_lbl.setText(f"{total} kayıt")

        selected_id = self._active_record.id if self._active_record else None
        self.history_list.blockSignals(True)
        self.history_list.clear()

        target_row = -1
        for idx, rec in enumerate(records):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, rec.id)
            card = HistoryCardWidget(rec, theme_mode=self.settings.theme_mode)
            hint = card.sizeHint()
            item.setSizeHint(QSize(hint.width(), max(86, hint.height())))
            self.history_list.addItem(item)
            self.history_list.setItemWidget(item, card)
            if selected_id is not None and rec.id == selected_id:
                target_row = idx

        if target_row >= 0:
            self.history_list.setCurrentRow(target_row)
        self.history_list.blockSignals(False)

    def _select_history_by_id(self, record_id: Optional[int]) -> None:
        if record_id is None:
            return
        for row in range(self.history_list.count()):
            item = self.history_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == record_id:
                self.history_list.setCurrentRow(row)
                rec = self.db.get_record(record_id)
                if rec:
                    self._render_record(rec)
                return

    def _on_history_selection_changed(
        self, current: Optional[QListWidgetItem], previous: Optional[QListWidgetItem]
    ) -> None:
        if current is None:
            return
        record_id = current.data(Qt.ItemDataRole.UserRole)
        rec = self.db.get_record(int(record_id))
        if rec:
            self._render_record(rec)

    def _on_delete_selected(self) -> None:
        item = self.history_list.currentItem()
        if item is None:
            return
        record_id = int(item.data(Qt.ItemDataRole.UserRole))
        self.db.delete_record(record_id)
        if self._active_record and self._active_record.id == record_id:
            self._active_record = None
        self.refresh_history()
        if self.history_list.count() > 0:
            self.history_list.setCurrentRow(0)
            first_id = int(self.history_list.item(0).data(Qt.ItemDataRole.UserRole))
            rec = self.db.get_record(first_id)
            if rec:
                self._render_record(rec)
        else:
            self._render_empty_state()

    def _on_clear_history(self) -> None:
        if self.db.get_stats().get("total", 0) == 0:
            return
        ans = QMessageBox.question(
            self,
            "Geçmişi Temizle",
            "Tüm arama ve doğrulama geçmişi kalıcı olarak silinsin mi?",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.db.clear_all()
            self._active_record = None
            self.refresh_history()
            self._render_empty_state()

    # ------------------------------------------------------------------ Detay Görünümü
    def _clear_detail_layout(self) -> None:
        while self.detail_layout.count():
            child = self.detail_layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

    def _render_empty_state(self) -> None:
        self._clear_detail_layout()
        pal = get_palette(self.settings.theme_mode)

        hero = QFrame()
        hero.setObjectName("Card")
        lay = QVBoxLayout(hero)
        lay.setContentsMargins(32, 36, 32, 36)
        lay.setSpacing(16)

        title = QLabel("Ekranınızdaki Bilgiyi Doğrulayın")
        title.setStyleSheet(
            f"font-size: 22px; font-weight: 800; letter-spacing: -0.4px; color: {pal.text_primary};"
        )
        title.setWordWrap(True)
        lay.addWidget(title)

        subtitle = QLabel(
            "Ekrandaki haber, görsel veya iddiayı seçin; yapay zeka okuyup internet kaynaklarıyla doğrulasın."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {pal.text_secondary}; font-size: 13px;")
        lay.addWidget(subtitle)

        shortcuts_row = QHBoxLayout()
        shortcuts_row.setSpacing(10)
        for kbd, desc in (
            (self.settings.hotkey_region, "Bölge Tara"),
            (self.settings.hotkey_fullscreen, "Tüm Ekran"),
        ):
            chip = QLabel(f"{kbd}  •  {desc}")
            chip.setStyleSheet(
                f"background-color: {pal.surface_alt}; color: {pal.text_primary};"
                f" border: 1px solid {pal.border}; padding: 6px 12px;"
                " border-radius: 8px; font-size: 12px; font-weight: 600;"
            )
            shortcuts_row.addWidget(chip)
        shortcuts_row.addStretch()
        lay.addLayout(shortcuts_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        start_btn = QPushButton("Ekranı Tara")
        start_btn.setObjectName("PrimaryButton")
        start_btn.clicked.connect(lambda: self.trigger_region_capture(from_hotkey=False))
        btn_row.addWidget(start_btn)
        if not self.settings.gemini_api_key:
            key_btn = QPushButton("API Anahtarı Ekle")
            key_btn.setObjectName("SecondaryButton")
            key_btn.clicked.connect(self._open_settings)
            btn_row.addWidget(key_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.detail_layout.addWidget(hero)
        self.detail_layout.addStretch()

    def _render_record(self, rec: VerificationRecord) -> None:
        self._active_record = rec
        self._clear_detail_layout()

        mode = self.settings.theme_mode
        pal = get_palette(mode)
        bg, border, fg = get_verdict_colors(rec.verdict, mode)

        # 1) Karar Hero Kartı
        verdict_card = QFrame()
        verdict_card.setObjectName("Card")
        vc_layout = QVBoxLayout(verdict_card)
        vc_layout.setContentsMargins(22, 20, 22, 20)
        vc_layout.setSpacing(12)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        badge = QLabel(format_verdict_label(rec.verdict))
        badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1.5px solid {border};"
            " padding: 6px 14px; border-radius: 999px; font-weight: 800; font-size: 12px;"
        )
        top_row.addWidget(badge)

        conf_lbl = QLabel(f"Güven  %{rec.confidence_score}")
        conf_lbl.setStyleSheet(
            f"font-weight: 700; color: {pal.text_primary}; font-size: 12px; margin-left: 4px;"
        )
        top_row.addWidget(conf_lbl)

        conf_bar = QProgressBar()
        conf_bar.setRange(0, 100)
        conf_bar.setValue(rec.confidence_score)
        conf_bar.setTextVisible(False)
        conf_bar.setFixedWidth(130)
        top_row.addWidget(conf_bar)

        top_row.addStretch()

        fav_btn = QPushButton("★ Favori" if rec.is_favorite else "☆ Favorile")
        fav_btn.setObjectName("GhostButton")
        fav_btn.clicked.connect(lambda: self._toggle_favorite(rec))
        top_row.addWidget(fav_btn)

        copy_btn = QPushButton("Raporu Kopyala")
        copy_btn.setObjectName("GhostButton")
        copy_btn.clicked.connect(lambda: self._copy_record_summary(rec))
        top_row.addWidget(copy_btn)
        vc_layout.addLayout(top_row)

        claim_lbl = QLabel(rec.main_claim or "Doğrulanan İçerik")
        claim_lbl.setObjectName("ClaimTitle")
        claim_lbl.setWordWrap(True)
        claim_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        vc_layout.addWidget(claim_lbl)

        if rec.summary:
            sum_lbl = QLabel(rec.summary)
            sum_lbl.setWordWrap(True)
            sum_lbl.setStyleSheet(f"color: {pal.text_secondary}; font-size: 14px;")
            sum_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vc_layout.addWidget(sum_lbl)

        meta_text = f"{rec.created_at[:19].replace('T', ' ')}  •  {rec.model_name or self.settings.model_name}"
        if rec.user_note:
            meta_text += f"  •  Soru: {rec.user_note}"
        meta_lbl = QLabel(meta_text)
        meta_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px;")
        vc_layout.addWidget(meta_lbl)

        self.detail_layout.addWidget(verdict_card)

        # 2) Detaylı İnternet Doğrulama Analizi (özetle birebir aynıysa tekrarlama)
        if rec.explanation and rec.explanation.strip() != rec.summary.strip():
            exp_card = QFrame()
            exp_card.setObjectName("Card")
            exp_lay = QVBoxLayout(exp_card)
            exp_lay.setContentsMargins(22, 18, 22, 18)
            exp_lay.setSpacing(8)

            hdr = QLabel("ANALİZ")
            hdr.setObjectName("SectionTitle")
            exp_lay.addWidget(hdr)

            body = QLabel(rec.explanation)
            body.setWordWrap(True)
            body.setStyleSheet(
                f"color: {pal.text_primary}; font-size: 13px; line-height: 1.55;"
            )
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            exp_lay.addWidget(body)
            self.detail_layout.addWidget(exp_card)

        # 2b) Çoklu İddia Parçalama (yalnızca birden fazla veya ana iddiadan farklı alt iddialar varsa)
        show_breakdown = len(rec.claims_breakdown) > 1 or (
            len(rec.claims_breakdown) == 1
            and rec.claims_breakdown[0].claim.strip() != rec.main_claim.strip()
        )
        if show_breakdown:
            cb_card = QFrame()
            cb_card.setObjectName("Card")
            cb_lay = QVBoxLayout(cb_card)
            cb_lay.setContentsMargins(22, 18, 22, 18)
            cb_lay.setSpacing(10)

            cb_hdr = QLabel(f"ÇOKLU İDDİA PARÇALAMA ({len(rec.claims_breakdown)} MADDE)")
            cb_hdr.setObjectName("SectionTitle")
            cb_lay.addWidget(cb_hdr)

            for idx, item in enumerate(rec.claims_breakdown, start=1):
                row_card = QFrame()
                row_card.setObjectName("SourceCard")
                row_lay = QVBoxLayout(row_card)
                row_lay.setContentsMargins(14, 10, 14, 10)
                row_lay.setSpacing(6)

                top_r = QHBoxLayout()
                top_r.setSpacing(8)
                num_lbl = QLabel(f"{idx:02d}")
                num_lbl.setStyleSheet(
                    f"color: {pal.text_muted}; font-size: 11px; font-weight: 700;"
                )
                top_r.addWidget(num_lbl)

                c_bg, c_border, c_fg = get_verdict_colors(item.verdict, mode)
                c_badge = QLabel(format_verdict_label(item.verdict))
                c_badge.setStyleSheet(
                    f"background-color: {c_bg}; color: {c_fg}; border: 1px solid {c_border};"
                    " padding: 2px 9px; border-radius: 999px; font-size: 10px; font-weight: 700;"
                )
                top_r.addWidget(c_badge)
                top_r.addStretch()
                row_lay.addLayout(top_r)

                c_title = QLabel(item.claim)
                c_title.setWordWrap(True)
                c_title.setStyleSheet(
                    f"color: {pal.text_primary}; font-size: 13px; font-weight: 600;"
                )
                c_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                row_lay.addWidget(c_title)

                if item.note:
                    c_note = QLabel(item.note)
                    c_note.setWordWrap(True)
                    c_note.setStyleSheet(f"color: {pal.text_secondary}; font-size: 12px;")
                    c_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    row_lay.addWidget(c_note)

                cb_lay.addWidget(row_card)

            self.detail_layout.addWidget(cb_card)

        # 2c) Görsel / Deepfake ve Bağlam Analizi (yalnızca görsel taramalarda)
        if rec.visual_analysis is not None and rec.capture_mode != "text":
            va = rec.visual_analysis
            va_card = QFrame()
            va_card.setObjectName("Card")
            va_lay = QVBoxLayout(va_card)
            va_lay.setContentsMargins(22, 18, 22, 18)
            va_lay.setSpacing(10)

            va_top = QHBoxLayout()
            va_hdr = QLabel("GÖRSEL / DEEPFAKE VE BAĞLAM ANALİZİ")
            va_hdr.setObjectName("SectionTitle")
            va_top.addWidget(va_hdr)
            va_top.addStretch()

            risk_bg = pal.primary_btn_bg if va.manipulation_risk in ("YÜKSEK", "ORTA") else pal.surface_alt
            risk_fg = pal.primary_btn_text if va.manipulation_risk in ("YÜKSEK", "ORTA") else pal.text_primary
            risk_pill = QLabel(f"MANİPÜLASYON RİSKİ: {va.manipulation_risk}")
            risk_pill.setStyleSheet(
                f"background-color: {risk_bg}; color: {risk_fg};"
                f" border: 1px solid {pal.border_strong}; padding: 3px 10px;"
                " border-radius: 999px; font-size: 10px; font-weight: 800;"
            )
            va_top.addWidget(risk_pill)
            va_lay.addLayout(va_top)

            if va.summary:
                va_sum = QLabel(va.summary)
                va_sum.setWordWrap(True)
                va_sum.setStyleSheet(f"color: {pal.text_primary}; font-size: 13px; line-height: 1.5;")
                va_sum.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                va_lay.addWidget(va_sum)

            for ind in va.indicators:
                ind_lbl = QLabel(f"•  {ind}")
                ind_lbl.setWordWrap(True)
                ind_lbl.setStyleSheet(
                    f"background-color: {pal.surface_alt}; color: {pal.text_secondary};"
                    f" border-left: 2px solid {pal.border_strong}; padding: 7px 11px;"
                    " border-radius: 6px; font-size: 12px;"
                )
                va_lay.addWidget(ind_lbl)

            self.detail_layout.addWidget(va_card)

        # 3) Şüpheli İşaretler / Red Flags
        if rec.red_flags:
            flag_card = QFrame()
            flag_card.setObjectName("Card")
            flag_lay = QVBoxLayout(flag_card)
            flag_lay.setContentsMargins(22, 18, 22, 18)
            flag_lay.setSpacing(8)

            hdr = QLabel("TESPİT EDİLEN ŞÜPHELİ İŞARETLER")
            hdr.setObjectName("SectionTitle")
            flag_lay.addWidget(hdr)

            for flag in rec.red_flags:
                lbl = QLabel(f"—  {flag}")
                lbl.setWordWrap(True)
                lbl.setStyleSheet(
                    f"background-color: {pal.surface_alt}; color: {pal.text_primary};"
                    f" border-left: 2px solid {pal.text_primary}; padding: 8px 12px;"
                    " border-radius: 6px; font-size: 12px;"
                )
                flag_lay.addWidget(lbl)
            self.detail_layout.addWidget(flag_card)

        # 4) Web Kaynakları
        if rec.sources:
            src_card = QFrame()
            src_card.setObjectName("Card")
            src_lay = QVBoxLayout(src_card)
            src_lay.setContentsMargins(22, 18, 22, 18)
            src_lay.setSpacing(10)

            src_hdr = QLabel("KAYNAKLAR")
            src_hdr.setObjectName("SectionTitle")
            src_lay.addWidget(src_hdr)

            for idx, s in enumerate(rec.sources, start=1):
                item_card = QFrame()
                item_card.setObjectName("SourceCard")
                item_lay = QHBoxLayout(item_card)
                item_lay.setContentsMargins(12, 9, 12, 9)
                item_lay.setSpacing(10)

                idx_lbl = QLabel(f"{idx:02d}")
                idx_lbl.setStyleSheet(
                    f"color: {pal.text_muted}; font-size: 11px; font-weight: 700;"
                )
                idx_lbl.setFixedWidth(22)
                item_lay.addWidget(idx_lbl, alignment=Qt.AlignmentFlag.AlignVCenter)

                safe_title = (
                    s.title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                )
                safe_url = s.url.replace('"', "&quot;")
                link_lbl = QLabel(
                    f"<a href='{safe_url}' style='color:{pal.text_primary}; text-decoration:none; font-weight:600;'>"
                    f"{safe_title} ↗</a>"
                )
                link_lbl.setOpenExternalLinks(True)
                link_lbl.setWordWrap(True)
                item_lay.addWidget(link_lbl, 1)

                host = urlparse(s.url).netloc
                if host and "vertexaisearch.cloud.google.com" not in host:
                    host_lbl = QLabel(host)
                    host_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px;")
                    item_lay.addWidget(host_lbl)

                src_lay.addWidget(item_card)

            self.detail_layout.addWidget(src_card)

        # 5) Ekrandan Okunan Metin + Ekran Görüntüsü (tekrarlayan metinleri gizle)
        has_distinct_ocr = (
            rec.capture_mode != "text"
            and bool(rec.extracted_text.strip())
            and rec.extracted_text.strip() != rec.main_claim.strip()
        )
        has_shot = bool(rec.screenshot_path and Path(rec.screenshot_path).exists())
        if has_distinct_ocr or has_shot:
            ctx_card = QFrame()
            ctx_card.setObjectName("Card")
            ctx_lay = QVBoxLayout(ctx_card)
            ctx_lay.setContentsMargins(22, 18, 22, 18)
            ctx_lay.setSpacing(10)

            ctx_hdr = QLabel("EKRAN GÖRÜNTÜSÜ" if has_shot and not has_distinct_ocr else "EKRAN İÇERİĞİ")
            ctx_hdr.setObjectName("SectionTitle")
            ctx_lay.addWidget(ctx_hdr)

            if has_distinct_ocr:
                ext_lbl = QLabel(rec.extracted_text)
                ext_lbl.setWordWrap(True)
                ext_lbl.setStyleSheet(
                    f"background-color: {pal.surface_alt}; color: {pal.text_secondary};"
                    f" border-left: 3px solid {pal.border_strong}; padding: 12px 14px;"
                    " border-radius: 8px; font-size: 12px;"
                )
                ext_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                ctx_lay.addWidget(ext_lbl)

            if rec.screenshot_path and Path(rec.screenshot_path).exists():
                shot_path = Path(rec.screenshot_path)
                pix = QPixmap(str(shot_path))
                if not pix.isNull():
                    thumb = pix.scaled(
                        640,
                        300,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    img_lbl = QLabel()
                    img_lbl.setPixmap(thumb)
                    img_lbl.setStyleSheet(
                        f"border: 1px solid {pal.border}; border-radius: 10px; padding: 4px;"
                    )
                    ctx_lay.addWidget(img_lbl)

                    open_img_btn = QPushButton("Ekran Görüntüsünü Tam Boyut Aç")
                    open_img_btn.setObjectName("GhostButton")
                    open_img_btn.clicked.connect(
                        lambda checked=False, p=shot_path: ImagePreviewDialog(p, self).exec()
                    )
                    ctx_lay.addWidget(open_img_btn, alignment=Qt.AlignmentFlag.AlignLeft)

            self.detail_layout.addWidget(ctx_card)

        self.detail_layout.addStretch()

    def _toggle_favorite(self, rec: VerificationRecord) -> None:
        if rec.id is None:
            return
        new_state = not rec.is_favorite
        self.db.set_favorite(rec.id, new_state)
        rec.is_favorite = new_state
        self.refresh_history()
        self._render_record(rec)

    def _copy_record_summary(self, rec: VerificationRecord) -> None:
        lines = [
            f"Karar: {rec.verdict} (Güven: %{rec.confidence_score})",
            f"İddia: {rec.main_claim}",
            f"Özet: {rec.summary}",
            f"Açıklama: {rec.explanation}",
        ]
        if rec.claims_breakdown:
            lines.append("Alt İddialar:")
            for idx, item in enumerate(rec.claims_breakdown, start=1):
                lines.append(f"  {idx}. [{item.verdict}] {item.claim} — {item.note}")
        if rec.visual_analysis is not None:
            lines.append(
                f"Görsel / Deepfake Analizi (Risk: {rec.visual_analysis.manipulation_risk}): "
                f"{rec.visual_analysis.summary}"
            )
        if rec.sources:
            lines.append("Kaynaklar:")
            for s in rec.sources:
                lines.append(f"- {s.title}: {s.url}")
        QGuiApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, "Kopyalandı", "Doğrulama raporu panoya kopyalandı.")

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        dlg.all_data_cleared.connect(self._on_all_data_cleared)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.settings = save_settings(dlg.build_settings())
            self._register_configured_hotkeys()
            self._update_button_labels()
            self._apply_theme()
            self.refresh_history()
            if self._active_record is not None:
                self._render_record(self._active_record)
            else:
                self._render_empty_state()

    def _on_all_data_cleared(
        self,
        captures_dir: Path = CAPTURES_DIR,
        settings_path: Path = DEFAULT_SETTINGS_PATH,
    ) -> None:
        """Tüm geçmişi, ekran görüntülerini ve kayıtlı ayarları temizler."""
        self.db.clear_all()
        if captures_dir.exists():
            shutil.rmtree(captures_dir, ignore_errors=True)
        captures_dir.mkdir(parents=True, exist_ok=True)
        if settings_path.exists():
            try:
                settings_path.unlink()
            except OSError:
                pass

        self.settings = AppSettings()
        self._active_record = None
        self._hud.hide()
        self._register_configured_hotkeys()
        self._update_button_labels()
        self._apply_theme()
        self.refresh_history()
        self._render_empty_state()
