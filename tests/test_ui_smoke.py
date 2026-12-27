"""PySide6 arayüz, kırpma katmanı ve ayar penceresi duman testleri."""

from __future__ import annotations

import os
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication

from src.config import AppSettings
from src.database import (
    ClaimBreakdownItem,
    HistoryDatabase,
    VerificationRecord,
    VerificationSource,
    VisualAnalysis,
)
from src.hotkey_manager import GlobalHotkeyManager
from src.ui.floating_hud import FloatingHud
from src.ui.main_window import MainWindow
from src.ui.settings_dialog import SettingsDialog
from src.ui.snip_overlay import SnippingOverlay


def _get_or_create_app() -> QApplication:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_renders_history_and_record(tmp_path: Path) -> None:
    app = _get_or_create_app()
    db = HistoryDatabase(tmp_path / "ui_test.db")
    db.add_record(
        VerificationRecord(
            capture_mode="region",
            extracted_text="Test haberi başlığı",
            main_claim="Test haberi doğrudur",
            verdict="DOĞRU",
            confidence_score=91,
            summary="Kaynaklar tarafından doğrulandı.",
            explanation="Detaylı açıklama metni.",
            red_flags=["Test uyarısı"],
            claims_breakdown=[
                ClaimBreakdownItem(claim="Alt iddia", verdict="DOĞRU", note="Doğrulandı")
            ],
            visual_analysis=VisualAnalysis(
                manipulation_risk="DÜŞÜK",
                summary="Görsel tutarlı görünüyor.",
                indicators=["Doğal aydınlatma"],
            ),
            search_queries=["test haberi"],
            sources=[VerificationSource(title="Örnek Kaynak", url="https://example.com")],
            model_name="gemini-2.5-flash",
        )
    )

    hk = GlobalHotkeyManager(app)
    win = MainWindow(
        settings=AppSettings(minimize_to_tray=False),
        db=db,
        hotkey_manager=hk,
    )
    assert win.history_list.count() == 1
    assert win._active_record is not None
    assert win._active_record.verdict == "DOĞRU"

    win.search_input.setText("olmayan_kelime")
    assert win.history_list.count() == 0

    win.search_input.clear()
    assert win.history_list.count() == 1

    # Siyah <-> Beyaz monokrom tema geçişi
    assert win.settings.theme_mode == "dark"
    win.settings.theme_mode = "light"
    win._apply_theme()
    win.refresh_history()
    assert win.theme_toggle_btn.text() == "☾ Siyah"
    assert win.history_list.count() == 1

    win.close()
    win.deleteLater()


def test_snipping_overlay_proportional_crop() -> None:
    _get_or_create_app()
    img = Image.new("RGB", (3840, 2160), color=(30, 60, 90))
    overlay = SnippingOverlay(img)
    overlay.resize(1920, 1080)

    cropped = overlay._crop_proportional(QRect(100, 100, 400, 200))
    assert cropped.size[0] in (799, 800, 801)
    assert cropped.size[1] in (399, 400, 401)
    overlay.close()


def test_settings_dialog_builds_settings() -> None:
    _get_or_create_app()
    initial = AppSettings(
        gemini_api_key="test-key",
        model_name="gemini-2.5-flash",
        hotkey_region="Ctrl+Shift+S",
        hotkey_fullscreen="Ctrl+Shift+F",
    )
    dlg = SettingsDialog(initial)
    dlg.api_key_edit.setText("updated-key")
    dlg.theme_combo.setCurrentIndex(1)
    built = dlg.build_settings()
    assert built.gemini_api_key == "updated-key"
    assert built.hotkey_region == "Ctrl+Shift+S"
    assert built.theme_mode == "light"
    assert built.provider == "gemini"

    # Groq sağlayıcısına geçiş testi
    groq_idx = dlg.provider_combo.findData("groq")
    dlg.provider_combo.setCurrentIndex(groq_idx)
    dlg.api_key_edit.setText("gsk_demo")
    built_groq = dlg.build_settings()
    assert built_groq.provider == "groq"
    assert built_groq.custom_api_key == "gsk_demo"
    assert built_groq.gemini_api_key == "updated-key"
    assert "groq.com" in built_groq.custom_base_url
    dlg.close()


def test_floating_hud_states_and_signal() -> None:
    _get_or_create_app()
    hud = FloatingHud(theme_mode="dark")
    hud.show_loading("dark")
    assert hud.isVisible()

    rec = VerificationRecord(
        id=42,
        main_claim="Test HUD iddiası",
        verdict="DOĞRU",
        confidence_score=95,
        summary="Özet metni",
        claims_breakdown=[ClaimBreakdownItem(claim="Madde 1", verdict="DOĞRU")],
        visual_analysis=VisualAnalysis(manipulation_risk="ORTA", summary="Bağlam notu"),
    )
    hud.show_result(rec, "light")
    assert hud._record_id == 42

    emitted = []
    closed_events = []
    hud.open_details_requested.connect(emitted.append)
    hud.closed.connect(lambda: closed_events.append(True))
    hud._on_open_details()
    assert emitted == [42]

    hud.show_error("Örnek hata", "dark")
    assert hud.isVisible()
    hud._dismiss()
    assert not hud.isVisible()
    assert closed_events == [True]
    hud.close()


def test_wipe_all_data_resets_db_captures_and_settings(tmp_path: Path) -> None:
    app = _get_or_create_app()
    db = HistoryDatabase(tmp_path / "wipe_test.db")
    db.add_record(
        VerificationRecord(
            capture_mode="region",
            main_claim="Silinecek iddia",
            verdict="DOĞRU",
            confidence_score=90,
        )
    )
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir()
    (captures_dir / "scan_1.png").write_bytes(b"fake-png")
    settings_path = tmp_path / "settings.json"
    settings_path.write_text('{"gemini_api_key": "secret"}', encoding="utf-8")

    hk = GlobalHotkeyManager(app)
    win = MainWindow(
        settings=AppSettings(gemini_api_key="secret", minimize_to_tray=False),
        db=db,
        hotkey_manager=hk,
    )
    assert win.history_list.count() == 1

    win._on_all_data_cleared(captures_dir=captures_dir, settings_path=settings_path)
    assert db.list_records() == []
    assert list(captures_dir.iterdir()) == []
    assert not settings_path.exists()
    assert win.settings.gemini_api_key == ""
    assert win.history_list.count() == 0

    win.close()
    win.deleteLater()
