"""FactLens AI masaüstü uygulaması giriş noktası."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from src.config import ensure_data_dirs, load_settings
from src.database import HistoryDatabase
from src.hotkey_manager import GlobalHotkeyManager
from src.ui.main_window import MainWindow
from src.ui.styles import build_stylesheet, create_app_icon


def main() -> int:
    ensure_data_dirs()
    settings = load_settings()
    db = HistoryDatabase()

    app = QApplication(sys.argv)
    app.setApplicationName("FactLens AI")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(create_app_icon(64, settings.theme_mode))
    app.setStyleSheet(build_stylesheet(settings.theme_mode))

    hotkey_manager = GlobalHotkeyManager(app)
    hotkey_manager.install(app)

    window = MainWindow(settings=settings, db=db, hotkey_manager=hotkey_manager)
    window.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
