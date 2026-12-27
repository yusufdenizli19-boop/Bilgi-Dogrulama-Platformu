"""Yapılandırma yükleme ve kaydetme testleri."""

from pathlib import Path

from src.config import AppSettings, load_settings, save_settings


def test_save_and_load_settings_roundtrip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings_file = tmp_path / "settings.json"
    env_file = tmp_path / ".env"

    original = AppSettings(
        gemini_api_key="  AIzaTestKey123  ",
        model_name="gemini-2.5-pro",
        hotkey_region="Ctrl+Alt+S",
        hotkey_fullscreen="Ctrl+Alt+F",
        save_screenshots=False,
        minimize_to_tray=False,
        auto_open_on_verify=True,
        theme_mode="light",
    )
    save_settings(original, settings_path=settings_file)

    loaded = load_settings(settings_path=settings_file, env_path=env_file)
    assert loaded.gemini_api_key == "AIzaTestKey123"
    assert loaded.model_name == "gemini-2.5-pro"
    assert loaded.hotkey_region == "Ctrl+Alt+S"
    assert loaded.hotkey_fullscreen == "Ctrl+Alt+F"
    assert loaded.save_screenshots is False
    assert loaded.minimize_to_tray is False
    assert loaded.theme_mode == "light"


def test_load_settings_falls_back_to_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings_file = tmp_path / "missing_settings.json"
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=env-secret-key\nGEMINI_MODEL=gemini-2.0-flash\n", encoding="utf-8")

    loaded = load_settings(settings_path=settings_file, env_path=env_file)
    assert loaded.gemini_api_key == "env-secret-key"
    assert loaded.model_name == "gemini-2.0-flash"
