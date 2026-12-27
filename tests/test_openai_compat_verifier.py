"""OpenAI-uyumlu sağlayıcı (Groq, OpenRouter, OpenAI, Ollama) testleri."""

from __future__ import annotations

import json
from types import SimpleNamespace

from PIL import Image

from src.openai_compat_verifier import OpenAICompatibleVerifier


def _fake_response(content: str, status_code: int = 200) -> SimpleNamespace:
    return SimpleNamespace(
        status_code=status_code,
        text=content,
        json=lambda: {"choices": [{"message": {"content": content}}]},
    )


def test_openai_compat_verify_text_with_web_grounding(monkeypatch) -> None:
    calls = []

    def fake_post(url, json=None, headers=None, timeout=45):
        calls.append((url, json["model"], headers.get("Authorization")))
        payload = {
            "extracted_text": "Su 100 derecede kaynar",
            "main_claim": "Saf su deniz seviyesinde 100 °C'de kaynar",
            "verdict": "DOĞRU",
            "confidence_score": 96,
            "summary": "Bilimsel olarak doğrudur.",
            "explanation": "Standart atmosfer basıncında suyun kaynama noktası 100 °C'dir.",
            "red_flags": [],
            "claims_breakdown": [
                {"claim": "Saf su 100 °C'de kaynar", "verdict": "DOĞRU", "note": "Fizik sabiti"}
            ],
            "visual_analysis": None,
        }
        return _fake_response("```json\n" + __import__("json").dumps(payload) + "\n```")

    monkeypatch.setattr("src.openai_compat_verifier.requests.post", fake_post)
    monkeypatch.setattr(
        "src.openai_compat_verifier.search_duckduckgo",
        lambda q, max_results=5: [("TÜBİTAK", "https://tubitak.gov.tr", "100 derece kaynar")],
    )
    monkeypatch.setattr(
        "src.openai_compat_verifier.search_wikipedia",
        lambda q, lang="tr", max_results=2: [],
    )

    verifier = OpenAICompatibleVerifier(
        base_url="https://api.groq.com/openai/v1/",
        model_name="llama-3.3-70b-versatile",
        api_key="gsk_test_123",
        provider_label="Groq (Ücretsiz Kota)",
    )
    res = verifier.verify_text("Saf su 100 derecede kaynar")

    assert calls == [
        ("https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile", "Bearer gsk_test_123")
    ]
    assert res.verdict == "DOĞRU"
    assert res.confidence_score == 96
    assert res.sources[0].url == "https://tubitak.gov.tr"
    assert res.used_model == "Groq: llama-3.3-70b-versatile"
    assert len(res.claims_breakdown) == 1


def test_openai_compat_verify_image_vision_fallback_to_ocr(monkeypatch) -> None:
    step = {"count": 0}

    def fake_post(url, json=None, headers=None, timeout=45):
        step["count"] += 1
        if step["count"] == 1:
            return SimpleNamespace(status_code=400, text="image input not supported")
        return _fake_response(
            json_dumps := __import__("json").dumps(
                {
                    "extracted_text": "Mars yarın Ay kadar büyük olacak",
                    "main_claim": "Mars yarın Ay kadar büyük görünecek",
                    "verdict": "YANLIŞ / SAHTE",
                    "confidence_score": 94,
                    "summary": "Bu iddia asılsızdır.",
                    "explanation": "NASA verilerine göre imkansızdır.",
                    "red_flags": ["Viral söylenti"],
                }
            )
        )

    monkeypatch.setattr("src.openai_compat_verifier.requests.post", fake_post)
    monkeypatch.setattr(
        "src.openai_compat_verifier.extract_text_windows_ocr",
        lambda img: "Mars yarın Ay kadar büyük olacak",
    )
    monkeypatch.setattr(
        "src.openai_compat_verifier.search_duckduckgo",
        lambda q, max_results=5: [("NASA", "https://science.nasa.gov", "Hoax")],
    )
    monkeypatch.setattr(
        "src.openai_compat_verifier.search_wikipedia",
        lambda q, lang="tr", max_results=2: [],
    )

    verifier = OpenAICompatibleVerifier(
        base_url="http://localhost:11434/v1",
        model_name="llama3",
        api_key="",
        provider_label="Ollama (Lokal)",
        requires_key=False,
    )
    img = Image.new("RGB", (400, 200), color=(255, 255, 255))
    res = verifier.verify_image(img)

    assert res.verdict == "YANLIŞ / SAHTE"
    assert res.sources[0].url == "https://science.nasa.gov"
    assert "Ollama: llama3" == res.used_model
