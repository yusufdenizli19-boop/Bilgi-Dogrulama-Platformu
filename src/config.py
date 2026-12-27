"""Uygulama yapılandırma ve ayar yönetimi."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, TypedDict

from dotenv import load_dotenv

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
CAPTURES_DIR = DATA_DIR / "captures"
DEFAULT_SETTINGS_PATH = DATA_DIR / "settings.json"
DEFAULT_DB_PATH = DATA_DIR / "history.db"

AVAILABLE_MODELS: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
    "local-ocr-web",
]


class ProviderPreset(TypedDict):
    label: str
    base_url: str
    default_model: str
    models: List[str]
    requires_key: bool
    key_url: str


PROVIDER_PRESETS: Dict[str, ProviderPreset] = {
    "gemini": {
        "label": "Google Gemini",
        "base_url": "",
        "default_model": "gemini-3.5-flash-lite",
        "models": [
            "gemini-3.5-flash-lite",
            "gemini-3.5-flash",
            "gemini-3.1-flash-lite",
            "gemini-3.6-flash",
        ],
        "requires_key": True,
        "key_url": "https://aistudio.google.com/apikey",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "qwen/qwen3.8-27b",
        "models": [
            "qwen/qwen3.8-27b",
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "allam-2-7b",
        ],
        "requires_key": True,
        "key_url": "https://console.groq.com/keys",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "google/gemma-3-27b-it:free",
        "models": [
            "google/gemma-3-27b-it:free",
            "meta-llama/llama-3.2-11b-vision-instruct:free",
            "openai/gpt-4o-mini",
        ],
        "requires_key": True,
        "key_url": "https://openrouter.ai/keys",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "models": [
            "gpt-4.1-mini",
            "gpt-4o-mini",
            "gpt-4o",
        ],
        "requires_key": True,
        "key_url": "https://platform.openai.com/api-keys",
    },
    "ollama": {
        "label": "Ollama",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen2.5vl",
        "models": [
            "qwen2.5vl",
            "llama3.2-vision",
            "gemma3",
        ],
        "requires_key": False,
        "key_url": "https://ollama.com/download",
    },
    "custom": {
        "label": "Özel OpenAI-Uyumlu API",
        "base_url": "http://localhost:8000/v1",
        "default_model": "default",
        "models": ["default"],
        "requires_key": False,
        "key_url": "",
    },
    "local": {
        "label": "Sadece Yerel",
        "base_url": "",
        "default_model": "local-ocr-web",
        "models": ["local-ocr-web"],
        "requires_key": False,
        "key_url": "",
    },
}


@dataclass
class AppSettings:
    """Kalıcı kullanıcı ayarları."""

    provider: str = "gemini"
    gemini_api_key: str = ""
    model_name: str = "gemini-3.5-flash-lite"
    custom_api_key: str = ""
    custom_base_url: str = ""
    custom_model: str = ""
    hotkey_region: str = "Ctrl+Shift+S"
    hotkey_fullscreen: str = "Ctrl+Shift+F"
    save_screenshots: bool = True
    minimize_to_tray: bool = True
    auto_open_on_verify: bool = True
    response_language: str = "Türkçe"
    theme_mode: str = "dark"  # "dark" (Siyah) | "light" (Beyaz)
    show_floating_hud: bool = True

    def normalized(self) -> "AppSettings":
        """Alanları temizlenmiş ve geçerli varsayılanlarla döndürür."""
        provider = (self.provider or "gemini").strip().lower()
        if provider not in PROVIDER_PRESETS:
            provider = "gemini"
        model = (self.model_name or "gemini-3.5-flash-lite").strip()
        if not model:
            model = "gemini-3.5-flash-lite"
        theme = (self.theme_mode or "dark").strip().lower()
        if theme not in ("dark", "light"):
            theme = "dark"
        custom_model = (self.custom_model or "").strip()
        if provider == "groq" and custom_model in (
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ):
            custom_model = PROVIDER_PRESETS["groq"]["default_model"]
        return AppSettings(
            provider=provider,
            gemini_api_key=(self.gemini_api_key or "").strip(),
            model_name=model,
            custom_api_key=(self.custom_api_key or "").strip(),
            custom_base_url=(self.custom_base_url or "").strip(),
            custom_model=custom_model,
            hotkey_region=(self.hotkey_region or "Ctrl+Shift+S").strip(),
            hotkey_fullscreen=(self.hotkey_fullscreen or "Ctrl+Shift+F").strip(),
            save_screenshots=bool(self.save_screenshots),
            minimize_to_tray=bool(self.minimize_to_tray),
            auto_open_on_verify=bool(self.auto_open_on_verify),
            response_language=(self.response_language or "Türkçe").strip(),
            theme_mode=theme,
            show_floating_hud=bool(self.show_floating_hud),
        )


def ensure_data_dirs(data_dir: Path = DATA_DIR, captures_dir: Path = CAPTURES_DIR) -> None:
    """Veri ve ekran görüntüsü klasörlerini oluşturur."""
    data_dir.mkdir(parents=True, exist_ok=True)
    captures_dir.mkdir(parents=True, exist_ok=True)


def load_settings(
    settings_path: Path = DEFAULT_SETTINGS_PATH,
    env_path: Path | None = None,
) -> AppSettings:
    """Ayarları JSON ve .env / ortam değişkenlerinden yükler."""
    if env_path is None:
        env_path = APP_DIR / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)

    settings = AppSettings()

    if settings_path.exists():
        try:
            raw = json.loads(settings_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for field_name in asdict(settings).keys():
                    if field_name in raw and raw[field_name] is not None:
                        setattr(settings, field_name, raw[field_name])
        except (OSError, json.JSONDecodeError):
            pass

    env_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not settings.gemini_api_key and env_key:
        settings.gemini_api_key = env_key

    env_custom_key = os.getenv("OPENAI_COMPAT_API_KEY", "").strip()
    if not settings.custom_api_key and env_custom_key:
        settings.custom_api_key = env_custom_key

    env_model = os.getenv("GEMINI_MODEL", "").strip()
    if env_model and not settings_path.exists():
        settings.model_name = env_model

    env_region_hk = os.getenv("HOTKEY_REGION", "").strip()
    if env_region_hk and not settings_path.exists():
        settings.hotkey_region = env_region_hk

    env_full_hk = os.getenv("HOTKEY_FULLSCREEN", "").strip()
    if env_full_hk and not settings_path.exists():
        settings.hotkey_fullscreen = env_full_hk

    return settings.normalized()


def save_settings(
    settings: AppSettings,
    settings_path: Path = DEFAULT_SETTINGS_PATH,
) -> AppSettings:
    """Ayarları JSON dosyasına güvenli şekilde kaydeder."""
    clean = settings.normalized()
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    settings_path.write_text(
        json.dumps(asdict(clean), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean
