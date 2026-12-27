"""Gemini doğrulama yanıtı ayrıştırma ve görsel hazırlama testleri."""

from types import SimpleNamespace

import pytest
from PIL import Image

from src.database import VerificationSource
from src.gemini_verifier import (
    GeminiFactVerifier,
    extract_grounding_info,
    format_friendly_api_error,
    normalize_risk_level,
    normalize_verdict,
    parse_gemini_response,
    prepare_image_bytes,
)


def test_normalize_verdict_variants() -> None:
    assert normalize_verdict("DOĞRU") == "DOĞRU"
    assert normalize_verdict("sahte") == "YANLIŞ / SAHTE"
    assert normalize_verdict("KISMEN DOĞRU") == "KISMEN DOĞRU / YANILTICI"
    assert normalize_verdict("bilinmeyen") == "DOĞRULANAMADI"
    assert normalize_risk_level("yüksek risk") == "YÜKSEK"
    assert normalize_risk_level("yok") == "YOK"


def test_parse_gemini_json_fenced_response() -> None:
    raw = """```json
    {
      "extracted_text": "Örnek ekran metni",
      "main_claim": "Örnek iddia",
      "verdict": "YANLIŞ / SAHTE",
      "confidence_score": 92,
      "summary": "İddia asılsızdır.",
      "explanation": "Resmi açıklamalar iddiayı yalanlamaktadır.",
      "red_flags": ["Kaynak yok", "Clickbait başlık"],
      "claims_breakdown": [
        {"claim": "Alt iddia 1", "verdict": "sahte", "note": "Yanlış"},
        {"claim": "Alt iddia 2", "verdict": "DOĞRU", "note": "Tarih doğru"}
      ],
      "visual_analysis": {
        "manipulation_risk": "ORTA",
        "summary": "Fotoğraf 2019 yılına ait eski bir olaydan alınmış.",
        "indicators": ["Bağlamdan koparılmış eski görsel"]
      }
    }
    ```"""
    sources = [VerificationSource(title="Teyit.org", url="https://teyit.org")]
    result = parse_gemini_response(raw, search_queries=["örnek iddia"], sources=sources)

    assert result.verdict == "YANLIŞ / SAHTE"
    assert result.confidence_score == 92
    assert result.main_claim == "Örnek iddia"
    assert result.red_flags == ["Kaynak yok", "Clickbait başlık"]
    assert len(result.claims_breakdown) == 2
    assert result.claims_breakdown[0].verdict == "YANLIŞ / SAHTE"
    assert result.claims_breakdown[1].verdict == "DOĞRU"
    assert result.visual_analysis is not None
    assert result.visual_analysis.manipulation_risk == "ORTA"
    assert result.search_queries == ["örnek iddia"]
    assert result.sources[0].url == "https://teyit.org"


def test_parse_gemini_plain_text_fallback() -> None:
    raw = "Bu bilgi resmi kaynaklarda doğrulanamadı."
    result = parse_gemini_response(raw)
    assert result.verdict == "DOĞRULANAMADI"
    assert "doğrulanamadı" in result.explanation


def test_extract_grounding_info_deduplicates_urls() -> None:
    fake_response = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                grounding_metadata=SimpleNamespace(
                    web_search_queries=["deprem haberi doğru mu", "deprem haberi doğru mu"],
                    grounding_chunks=[
                        SimpleNamespace(web=SimpleNamespace(title="AFAD", uri="https://afad.gov.tr")),
                        SimpleNamespace(web=SimpleNamespace(title="AFAD Tekrar", uri="https://afad.gov.tr")),
                        SimpleNamespace(web=SimpleNamespace(title="AA", uri="https://aa.com.tr")),
                    ],
                )
            )
        ]
    )
    queries, sources = extract_grounding_info(fake_response)
    assert queries == ["deprem haberi doğru mu"]
    assert [(s.title, s.url) for s in sources] == [
        ("AFAD", "https://afad.gov.tr"),
        ("AA", "https://aa.com.tr"),
    ]


def test_prepare_image_bytes_resizes_large_image() -> None:
    large = Image.new("RGB", (3840, 2160), color=(20, 40, 60))
    data = prepare_image_bytes(large, max_side=1280)
    assert len(data) > 0
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


def test_model_fallback_on_429_quota_error(monkeypatch) -> None:
    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-2.5-pro":
                raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")
            return SimpleNamespace(
                text='{"extracted_text":"x","main_claim":"Test","verdict":"DOĞRU","confidence_score":95,"summary":"Ok","explanation":"Detay","red_flags":[]}',
                candidates=[],
            )

    verifier = GeminiFactVerifier(api_key="fake-key", model_name="gemini-2.5-pro")
    monkeypatch.setattr(verifier, "_create_client", lambda: SimpleNamespace(models=FakeModels()))

    result = verifier.verify_text("Test iddiası")
    assert calls[0] == "gemini-2.5-pro"
    assert calls[1] == "gemini-3.5-flash-lite"
    assert result.verdict == "DOĞRU"
    assert result.used_model == "gemini-3.5-flash-lite"


def test_friendly_429_message_when_all_models_exhausted(monkeypatch) -> None:
    class Always429Models:
        def generate_content(self, model, contents, config):
            raise RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota")

    verifier = GeminiFactVerifier(
        api_key="fake-key",
        model_name="gemini-2.5-flash",
        auto_local_fallback=False,
    )
    monkeypatch.setattr(verifier, "_create_client", lambda: SimpleNamespace(models=Always429Models()))

    with pytest.raises(RuntimeError) as exc_info:
        verifier.verify_text("Test iddiası")

    msg = str(exc_info.value)
    assert "429 RESOURCE_EXHAUSTED" in msg
    assert "aistudio.google.com" in msg


def test_auto_local_fallback_when_all_models_hit_429(monkeypatch) -> None:
    class Always429Models:
        def generate_content(self, model, contents, config):
            raise RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota")

    verifier = GeminiFactVerifier(
        api_key="fake-key",
        model_name="gemini-3.5-flash-lite",
        auto_local_fallback=True,
    )
    monkeypatch.setattr(verifier, "_create_client", lambda: SimpleNamespace(models=Always429Models()))
    monkeypatch.setattr(
        "src.gemini_verifier.search_duckduckgo",
        lambda q, max_results=5: [("Teyit.org", "https://teyit.org/test", "Bu iddia yanlıştır.")],
    )
    monkeypatch.setattr("src.gemini_verifier.search_wikipedia", lambda q, lang="tr", max_results=2: [])

    result = verifier.verify_text("Mars yarın Ay kadar büyük görünecek")
    assert result.verdict == "YANLIŞ / SAHTE"
    assert "Windows OCR" in result.used_model
    assert result.sources[0].url == "https://teyit.org/test"


def test_format_friendly_api_error_401() -> None:
    msg = format_friendly_api_error(RuntimeError("401 API_KEY_INVALID"))
    assert "geçersiz" in msg.lower()


def test_model_fallback_on_404_not_found(monkeypatch) -> None:
    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-2.5-flash":
                raise RuntimeError("404 NOT_FOUND. This model models/gemini-2.5-flash is no longer available")
            return SimpleNamespace(
                text='{"extracted_text":"x","main_claim":"Test","verdict":"DOĞRU","confidence_score":90,"summary":"Ok","explanation":"Detay","red_flags":[]}',
                candidates=[],
            )

    verifier = GeminiFactVerifier(api_key="fake-key", model_name="gemini-2.5-flash")
    monkeypatch.setattr(verifier, "_create_client", lambda: SimpleNamespace(models=FakeModels()))

    result = verifier.verify_text("Test iddiası")
    assert calls == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]
    assert result.verdict == "DOĞRU"
    assert result.used_model == "gemini-3.5-flash-lite"


def test_quota_preserved_when_later_fallback_hits_404(monkeypatch) -> None:
    class MixedModels:
        def generate_content(self, model, contents, config):
            if model == "gemini-3.5-flash-lite":
                raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")
            raise RuntimeError("404 NOT_FOUND model unavailable")

    verifier = GeminiFactVerifier(
        api_key="fake-key",
        model_name="gemini-3.5-flash-lite",
        auto_local_fallback=False,
    )
    monkeypatch.setattr(verifier, "_create_client", lambda: SimpleNamespace(models=MixedModels()))

    with pytest.raises(RuntimeError) as exc_info:
        verifier.verify_text("Test iddiası")
    assert "429" in str(exc_info.value)

