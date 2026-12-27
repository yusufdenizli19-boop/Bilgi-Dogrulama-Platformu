"""Seçilen sağlayıcı ve modelin kullanılabilirliğini test eden yardımcı modül."""

from __future__ import annotations

from typing import Tuple

import requests
from google import genai
from google.genai import types

from src.config import PROVIDER_PRESETS


def check_model_availability(
    provider: str,
    model_name: str,
    api_key: str = "",
    base_url: str = "",
    timeout: int = 12,
) -> Tuple[bool, str]:
    """Girilen sağlayıcı ve modelin şu anda kullanılabilir olup olmadığını kontrol eder."""
    prov = (provider or "gemini").strip().lower()
    model = (model_name or "").strip()
    key = (api_key or "").strip()
    url = (base_url or "").strip().rstrip("/")

    if prov == "local":
        return True, "Yerel mod hazır (Windows OCR + DuckDuckGo/Wikipedia, API gerektirmez)."

    if prov == "gemini":
        if not key:
            return False, "Gemini API anahtarı girilmedi."
        if not model:
            return False, "Model adı boş olamaz."
        try:
            client = genai.Client(api_key=key)
            client.models.generate_content(
                model=model,
                contents="ping",
                config=types.GenerateContentConfig(max_output_tokens=4),
            )
            return True, f"'{model}' modeli kullanılabilir ve yanıt veriyor."
        except Exception as exc:
            msg = str(exc)
            up = msg.upper()
            if "404" in up or "NOT_FOUND" in up or "NO LONGER AVAILABLE" in up:
                return False, f"'{model}' kullanılamıyor (404 NOT_FOUND). 'gemini-3.5-flash-lite' deneyin."
            if "429" in up or "RESOURCE_EXHAUSTED" in up or "QUOTA" in up:
                return False, f"'{model}' mevcut ancak API kotası dolu (429 RESOURCE_EXHAUSTED)."
            if "401" in up or "API_KEY_INVALID" in up:
                return False, "Gemini API anahtarı geçersiz (401)."
            return False, f"Test hatası: {msg[:180]}"

    # Ollama için /api/tags kontrolü
    if prov == "ollama":
        root = url[:-3] if url.endswith("/v1") else (url or "http://localhost:11434")
        try:
            resp = requests.get(f"{root}/api/tags", timeout=timeout)
            resp.raise_for_status()
            models_data = resp.json().get("models") or []
            installed = [str(m.get("name") or "") for m in models_data if m.get("name")]
            if not installed:
                return (
                    False,
                    f"Ollama çalışıyor ancak hiç model indirilmemiş. Kurmak için: ollama pull {model or 'qwen2.5vl'}",
                )
            base_matches = any(
                m == model or m.split(":")[0] == model.split(":")[0] for m in installed
            )
            if base_matches:
                return True, f"Ollama çalışıyor ve '{model}' kurulu ({len(installed)} model mevcut)."
            return (
                False,
                f"Ollama çalışıyor ancak '{model}' kurulu değil. Kurulu modeller: {', '.join(installed[:5])}. "
                f"İndirmek için: ollama pull {model}",
            )
        except requests.RequestException:
            return (
                False,
                f"Ollama sunucusuna bağlanılamadı ({root}). Ollama uygulamasını başlatın.",
            )

    # Groq, OpenRouter, OpenAI, Custom
    preset = PROVIDER_PRESETS.get(prov, PROVIDER_PRESETS["custom"])
    target_base = url or preset["base_url"]
    if not target_base:
        return False, "Base URL boş olamaz."
    if preset["requires_key"] and not key:
        return False, f"{preset['label']} için API anahtarı girilmedi."
    if not model:
        return False, "Model adı boş olamaz."

    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    try:
        resp = requests.post(
            f"{target_base}/chat/completions",
            json={
                "model": model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 4,
            },
            headers=headers,
            timeout=timeout,
        )
        if resp.status_code == 200:
            return True, f"'{model}' modeli kullanılabilir ve yanıt veriyor."
        if resp.status_code in (401, 403):
            return False, f"API anahtarı geçersiz veya yetkisiz ({resp.status_code})."
        if resp.status_code == 404:
            available_hint = ""
            try:
                models_resp = requests.get(f"{target_base}/models", headers=headers, timeout=timeout)
                if models_resp.status_code == 200:
                    ids = [
                        str(m.get("id") or "")
                        for m in (models_resp.json().get("data") or [])
                        if m.get("id")
                    ]
                    if ids:
                        available_hint = f" Mevcut modeller: {', '.join(ids[:6])}"
            except requests.RequestException:
                pass
            return False, f"'{model}' modeli bulunamadı (404).{available_hint}"
        if resp.status_code == 429:
            return False, f"'{model}' mevcut ancak istek/kota sınırı dolu (429)."
        return False, f"API yanıtı ({resp.status_code}): {resp.text[:160]}"
    except requests.RequestException as exc:
        return False, f"Bağlantı hatası: {exc}"
