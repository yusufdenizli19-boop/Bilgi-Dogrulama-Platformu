"""Google Gemini Vision + Google Search Grounding tabanlı bilgi doğrulama servisi."""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from google import genai
from google.genai import types
from PIL import Image

from src.database import (
    VALID_VERDICTS,
    ClaimBreakdownItem,
    VerificationRecord,
    VerificationSource,
    VisualAnalysis,
)
from src.local_verifier import (
    evaluate_web_hits,
    extract_text_windows_ocr,
    pick_main_claim,
    search_duckduckgo,
    search_google_news_rss,
    search_wikipedia,
)

VERDICT_ALIASES = {
    "DOĞRU": "DOĞRU",
    "DOGRU": "DOĞRU",
    "TRUE": "DOĞRU",
    "GERÇEK": "DOĞRU",
    "YANLIŞ": "YANLIŞ / SAHTE",
    "YANLIS": "YANLIŞ / SAHTE",
    "SAHTE": "YANLIŞ / SAHTE",
    "YANLIŞ / SAHTE": "YANLIŞ / SAHTE",
    "FALSE": "YANLIŞ / SAHTE",
    "FAKE": "YANLIŞ / SAHTE",
    "KISMEN DOĞRU": "KISMEN DOĞRU / YANILTICI",
    "YANILTICI": "KISMEN DOĞRU / YANILTICI",
    "KISMEN DOĞRU / YANILTICI": "KISMEN DOĞRU / YANILTICI",
    "MISLEADING": "KISMEN DOĞRU / YANILTICI",
    "PARTIALLY TRUE": "KISMEN DOĞRU / YANILTICI",
    "DOĞRULANAMADI": "DOĞRULANAMADI",
    "DOGRULANAMADI": "DOĞRULANAMADI",
    "UNVERIFIED": "DOĞRULANAMADI",
    "BELİRSİZ": "DOĞRULANAMADI",
    "BİLGİ NOTU": "BİLGİ NOTU",
    "BILGI NOTU": "BİLGİ NOTU",
    "INFO": "BİLGİ NOTU",
}

RISK_LEVELS = ("YOK", "DÜŞÜK", "ORTA", "YÜKSEK", "BELİRSİZ")

SYSTEM_INSTRUCTION = """Sen FactLens AI adlı uzman bir sahte haber, görsel doğrulama ve bilgi kontrol (fact-checking) asistanısın.
Görevin, kullanıcının bilgisayar ekranından alınan görüntüyü (veya gönderdiği metni) incelemek, ekrandaki haber/iddia/bilgiyi okumak ve Google Arama aracını (google_search) aktif olarak kullanarak internetten gerçek zamanlı doğrulama yapmaktır.

Kurallar:
1. Görüntüdeki tüm önemli metinleri, haber başlıklarını, sosyal medya gönderilerini, rakamları veya görsel iddiaları dikkatlice oku.
2. Mutlaka Google Arama aracını kullanarak güncel ve güvenilir kaynaklardan iddianın doğruluğunu kontrol et.
3. Çoklu İddia Parçalama (claims_breakdown): Ekranda veya metinde birden fazla iddia/madde varsa her birini ayrı ayrı değerlendir ve kendi kararını ver. Tek iddia varsa da 1 maddelik özet olarak ekleyebilirsin.
4. Görsel / Deepfake ve Bağlam Analizi (visual_analysis): Eğer girdi bir ekran görüntüsü veya fotoğraf ise;
   - Yapay zeka (AI) üretimi veya deepfake izleri (anatomik bozukluk, yapay doku, tutarsız ışık/gölge, yazı bozulması),
   - Montaj/ekran görüntüsü sahteciliği (font uyuşmazlığı, piksel/kırpma izleri),
   - Bağlamdan koparma (eski bir fotoğrafın/videonun yeni bir olaymış gibi paylaşılması)
   açısından incele ve risk seviyesini ("YOK", "DÜŞÜK", "ORTA", "YÜKSEK") belirt. Sadece metin doğrulamasıysa visual_analysis alanını null bırak.
5. Yanıtını her zaman kullanıcının istediği dilde (varsayılan Türkçe) ve YALNIZCA geçerli bir JSON bloğu olarak döndür. Başka açıklama metni ekleme.

JSON şeması:
{
  "extracted_text": "Ekranda okunan metin veya görsel içeriğin kısa dökümü",
  "main_claim": "Doğrulanan ana iddia veya haber başlığı (tek cümle)",
  "verdict": "DOĞRU | YANLIŞ / SAHTE | KISMEN DOĞRU / YANILTICI | DOĞRULANAMADI | BİLGİ NOTU",
  "confidence_score": 0-100 arası tam sayı,
  "summary": "1-2 cümlelik net karar özeti",
  "explanation": "İnternet araması bulgularına dayanan detaylı, kanıtlı açıklama",
  "red_flags": ["Varsa clickbait, tarih/bağlam çarpıtması, kaynak eksikliği gibi şüpheli işaretler"],
  "claims_breakdown": [
    {
      "claim": "Alt iddia metni",
      "verdict": "DOĞRU | YANLIŞ / SAHTE | KISMEN DOĞRU / YANILTICI | DOĞRULANAMADI | BİLGİ NOTU",
      "note": "Bu alt iddia için kısa doğrulama notu"
    }
  ],
  "visual_analysis": {
    "manipulation_risk": "YOK | DÜŞÜK | ORTA | YÜKSEK",
    "summary": "Görselin bağlamı, tarih uyumu veya olası AI/deepfake/montaj bulguları",
    "indicators": ["Tespit edilen görsel/bağlamsal bulgu 1"]
  }
}
"""


@dataclass
class VerificationResult:
    """Doğrulama sonucu veri modeli."""

    extracted_text: str = ""
    main_claim: str = ""
    verdict: str = "DOĞRULANAMADI"
    confidence_score: int = 0
    summary: str = ""
    explanation: str = ""
    red_flags: List[str] = field(default_factory=list)
    claims_breakdown: List[ClaimBreakdownItem] = field(default_factory=list)
    visual_analysis: Optional[VisualAnalysis] = None
    search_queries: List[str] = field(default_factory=list)
    sources: List[VerificationSource] = field(default_factory=list)
    raw_text: str = ""
    used_model: str = ""

    def to_record(
        self,
        capture_mode: str,
        screenshot_path: str = "",
        model_name: str = "",
        user_note: str = "",
    ) -> VerificationRecord:
        return VerificationRecord(
            capture_mode=capture_mode,
            screenshot_path=screenshot_path,
            extracted_text=self.extracted_text,
            main_claim=self.main_claim,
            verdict=self.verdict,
            confidence_score=self.confidence_score,
            summary=self.summary,
            explanation=self.explanation,
            red_flags=self.red_flags,
            claims_breakdown=self.claims_breakdown,
            visual_analysis=self.visual_analysis,
            search_queries=self.search_queries,
            sources=self.sources,
            model_name=model_name,
            user_note=user_note,
        )


def normalize_verdict(raw_verdict: str) -> str:
    """Model çıktısındaki karar etiketini standart kategorilerden birine eşler."""
    cleaned = (raw_verdict or "").strip().upper()
    if cleaned in VALID_VERDICTS:
        return cleaned
    if cleaned in VERDICT_ALIASES:
        return VERDICT_ALIASES[cleaned]
    for key, mapped in VERDICT_ALIASES.items():
        if key in cleaned:
            return mapped
    return "DOĞRULANAMADI"


def normalize_risk_level(raw_risk: str) -> str:
    """Görsel manipülasyon risk seviyesini standart değerlere eşler."""
    cleaned = (raw_risk or "").strip().upper()
    if cleaned in RISK_LEVELS:
        return cleaned
    if "YÜKSEK" in cleaned or "HIGH" in cleaned:
        return "YÜKSEK"
    if "ORTA" in cleaned or "MEDIUM" in cleaned:
        return "ORTA"
    if "DÜŞÜK" in cleaned or "LOW" in cleaned:
        return "DÜŞÜK"
    if "YOK" in cleaned or "NONE" in cleaned or "TEMİZ" in cleaned:
        return "YOK"
    return "BELİRSİZ"


def _extract_json_dict(raw_text: str) -> Optional[Dict[str, Any]]:
    """Metin içerisindeki JSON nesnesini güvenli şekilde ayıklar."""
    if not raw_text:
        return None

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw_text, re.DOTALL | re.IGNORECASE)
    candidates: List[str] = []
    if fenced:
        candidates.append(fenced.group(1))

    first_brace = raw_text.find("{")
    last_brace = raw_text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(raw_text[first_brace : last_brace + 1])

    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            continue
    return None


def extract_grounding_info(response: Any) -> Tuple[List[str], List[VerificationSource]]:
    """Gemini response içindeki Google Search sorgularını ve kaynak URL'lerini çıkarır."""
    queries: List[str] = []
    sources: List[VerificationSource] = []
    seen_urls = set()

    candidates = getattr(response, "candidates", None) or []
    for candidate in candidates:
        meta = getattr(candidate, "grounding_metadata", None)
        if not meta:
            continue

        raw_queries = getattr(meta, "web_search_queries", None) or []
        for q in raw_queries:
            q_str = str(q).strip()
            if q_str and q_str not in queries:
                queries.append(q_str)

        chunks = getattr(meta, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            if not web:
                continue
            url = str(getattr(web, "uri", "") or "").strip()
            title = str(getattr(web, "title", "") or getattr(web, "domain", "") or url).strip()
            if url and url not in seen_urls:
                seen_urls.add(url)
                sources.append(VerificationSource(title=title or url, url=url))

    return queries, sources


def _parse_claims_breakdown(raw_claims: Any) -> List[ClaimBreakdownItem]:
    if not isinstance(raw_claims, list):
        return []
    items: List[ClaimBreakdownItem] = []
    for entry in raw_claims:
        if not isinstance(entry, dict):
            continue
        claim_text = str(entry.get("claim") or "").strip()
        if not claim_text:
            continue
        items.append(
            ClaimBreakdownItem(
                claim=claim_text,
                verdict=normalize_verdict(str(entry.get("verdict") or "")),
                note=str(entry.get("note") or "").strip(),
            )
        )
    return items


def _parse_visual_analysis(raw_visual: Any) -> Optional[VisualAnalysis]:
    if not isinstance(raw_visual, dict) or not raw_visual:
        return None
    risk = normalize_risk_level(str(raw_visual.get("manipulation_risk") or ""))
    summary = str(raw_visual.get("summary") or "").strip()
    raw_ind = raw_visual.get("indicators") or []
    if isinstance(raw_ind, str):
        indicators = [raw_ind.strip()] if raw_ind.strip() else []
    elif isinstance(raw_ind, list):
        indicators = [str(x).strip() for x in raw_ind if str(x).strip()]
    else:
        indicators = []

    if not summary and not indicators and risk == "BELİRSİZ":
        return None
    return VisualAnalysis(
        manipulation_risk=risk,
        summary=summary,
        indicators=indicators,
    )


def parse_gemini_response(
    raw_text: str,
    search_queries: Optional[List[str]] = None,
    sources: Optional[List[VerificationSource]] = None,
) -> VerificationResult:
    """Ham Gemini metnini ve grounding verisini VerificationResult nesnesine dönüştürür."""
    parsed = _extract_json_dict(raw_text)
    queries = list(search_queries or [])
    src_list = list(sources or [])

    if parsed:
        verdict = normalize_verdict(str(parsed.get("verdict") or ""))
        try:
            confidence = int(parsed.get("confidence_score", 50))
        except (TypeError, ValueError):
            confidence = 50
        confidence = max(0, min(100, confidence))

        raw_flags = parsed.get("red_flags") or []
        if isinstance(raw_flags, str):
            red_flags = [raw_flags] if raw_flags.strip() else []
        elif isinstance(raw_flags, list):
            red_flags = [str(item).strip() for item in raw_flags if str(item).strip()]
        else:
            red_flags = []

        claims_breakdown = _parse_claims_breakdown(parsed.get("claims_breakdown"))
        visual_analysis = _parse_visual_analysis(parsed.get("visual_analysis"))

        return VerificationResult(
            extracted_text=str(parsed.get("extracted_text") or "").strip(),
            main_claim=str(parsed.get("main_claim") or "").strip(),
            verdict=verdict,
            confidence_score=confidence,
            summary=str(parsed.get("summary") or "").strip(),
            explanation=str(parsed.get("explanation") or "").strip(),
            red_flags=red_flags,
            claims_breakdown=claims_breakdown,
            visual_analysis=visual_analysis,
            search_queries=queries,
            sources=src_list,
            raw_text=raw_text,
        )

    cleaned = (raw_text or "").strip()
    first_line = cleaned.splitlines()[0] if cleaned else "Sonuç alınamadı"
    return VerificationResult(
        extracted_text="",
        main_claim=first_line[:180],
        verdict="DOĞRULANAMADI",
        confidence_score=50 if cleaned else 0,
        summary=first_line[:240],
        explanation=cleaned,
        red_flags=[],
        claims_breakdown=[],
        visual_analysis=None,
        search_queries=queries,
        sources=src_list,
        raw_text=raw_text,
    )


def format_friendly_api_error(exc: Exception) -> str:
    """Gemini API hatalarını kullanıcı dostu Türkçe mesaja çevirir."""
    raw = str(exc)
    upper = raw.upper()
    if "401" in upper or "API_KEY_INVALID" in upper or "INVALID API KEY" in upper:
        return (
            "Gemini API anahtarınız geçersiz veya süresi dolmuş. "
            "Ayarlar'dan https://aistudio.google.com/apikey üzerinden yeni bir anahtar girin.\n\n"
            f"Detay: {raw}"
        )
    if "429" in upper or "RESOURCE_EXHAUSTED" in upper or "QUOTA" in upper:
        return (
            "Gemini API kota/istek sınırı aşıldı (429 RESOURCE_EXHAUSTED). "
            "Bir süre bekleyin veya https://aistudio.google.com üzerinden farklı bir API anahtarı/model seçin.\n\n"
            f"Detay: {raw}"
        )
    if "404" in upper or "NOT_FOUND" in upper or "NO LONGER AVAILABLE" in upper:
        return (
            "Seçili Gemini modeli artık kullanılamıyor (404 NOT_FOUND). "
            "Ayarlar'dan 'gemini-3.5-flash-lite' modelini seçip tekrar deneyin.\n\n"
            f"Detay: {raw}"
        )
    return raw


def _is_quota_error(exc: Exception) -> bool:
    upper = str(exc).upper()
    return "429" in upper or "RESOURCE_EXHAUSTED" in upper or "QUOTA" in upper


def _is_model_unavailable_error(exc: Exception) -> bool:
    upper = str(exc).upper()
    return "404" in upper or "NOT_FOUND" in upper or "NO LONGER AVAILABLE" in upper


def prepare_image_bytes(image: Image.Image, max_side: int = 1920) -> bytes:
    """Görseli API gönderimi için uygun boyuta getirip PNG baytlarına çevirir."""
    work = image.convert("RGB")
    width, height = work.size
    longest = max(width, height)
    if longest > max_side:
        scale = max_side / float(longest)
        new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
        work = work.resize(new_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    work.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


class GeminiFactVerifier:
    """Gemini Vision + Google Search Grounding kullanarak doğrulama yapar."""

    FALLBACK_MODELS = (
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-3.6-flash",
    )

    def __init__(
        self,
        api_key: str,
        model_name: str = "gemini-3.5-flash-lite",
        auto_local_fallback: bool = True,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model_name = (model_name or "gemini-3.5-flash-lite").strip()
        self.auto_local_fallback = bool(auto_local_fallback)

    def _create_client(self) -> genai.Client:
        if not self.api_key:
            raise ValueError(
                "Gemini API anahtarı tanımlı değil. Ayarlar'dan ücretsiz Google AI Studio API anahtarınızı girin."
            )
        return genai.Client(api_key=self.api_key)

    def _model_candidates(self) -> List[str]:
        candidates = [self.model_name]
        for m in self.FALLBACK_MODELS:
            if m not in candidates:
                candidates.append(m)
        return candidates

    def verify_image(
        self,
        image: Image.Image,
        user_question: str = "",
        language: str = "Türkçe",
    ) -> VerificationResult:
        """Ekran görüntüsündeki bilgiyi okur ve internetten doğrular."""
        if self.model_name == "local-ocr-web" or (not self.api_key and self.auto_local_fallback):
            return self._verify_image_locally(image, user_question)

        client = self._create_client()
        img_bytes = prepare_image_bytes(image)

        prompt_parts = [
            f"Yanıt dili: {language}.",
            (
                "Bu ekran görüntüsündeki haber, sosyal medya gönderisi, başlık veya bilgiyi oku; "
                "Google Arama ile doğruluğunu kontrol et, varsa alt iddiaları parçala ve görselde "
                "AI/deepfake/montaj veya bağlamdan koparma olup olmadığını analiz et."
            ),
        ]
        if user_question.strip():
            prompt_parts.append(f"Kullanıcının ek sorusu/notu: {user_question.strip()}")

        contents = [
            types.Part.from_bytes(data=img_bytes, mime_type="image/png"),
            "\n".join(prompt_parts),
        ]

        try:
            return self._execute_verification(client, contents)
        except Exception as exc:
            if (_is_quota_error(exc) or _is_model_unavailable_error(exc)) and self.auto_local_fallback:
                return self._verify_image_locally(image, user_question)
            raise

    def verify_text(
        self,
        claim_text: str,
        language: str = "Türkçe",
    ) -> VerificationResult:
        """Metin olarak girilen iddiayı internetten doğrular."""
        text = (claim_text or "").strip()
        if not text:
            raise ValueError("Doğrulanacak metin boş olamaz.")

        if self.model_name == "local-ocr-web" or (not self.api_key and self.auto_local_fallback):
            return self._verify_text_locally(text)

        client = self._create_client()
        prompt = (
            f"Yanıt dili: {language}.\n"
            "Aşağıdaki haber başlığını / iddiayı / bilgiyi Google Arama ile internetten doğrula "
            "ve birden fazla iddia içeriyorsa alt iddialara ayır:\n\n"
            f"{text}"
        )
        try:
            return self._execute_verification(client, [prompt])
        except Exception as exc:
            if (_is_quota_error(exc) or _is_model_unavailable_error(exc)) and self.auto_local_fallback:
                return self._verify_text_locally(text)
            raise

    def _execute_verification(
        self, client: genai.Client, contents: List[Any]
    ) -> VerificationResult:
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )

        last_exc: Optional[Exception] = None
        quota_exc: Optional[Exception] = None
        for model in self._model_candidates():
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                raw_text = getattr(response, "text", "") or ""
                queries, sources = extract_grounding_info(response)
                result = parse_gemini_response(
                    raw_text, search_queries=queries, sources=sources
                )
                result.used_model = model
                return result
            except Exception as exc:
                last_exc = exc
                if _is_quota_error(exc):
                    if quota_exc is None:
                        quota_exc = exc
                    continue
                if _is_model_unavailable_error(exc):
                    continue
                raise RuntimeError(format_friendly_api_error(exc)) from exc

        final_exc = quota_exc or last_exc
        assert final_exc is not None
        raise RuntimeError(format_friendly_api_error(final_exc)) from final_exc

    def _verify_image_locally(
        self, image: Image.Image, user_question: str = ""
    ) -> VerificationResult:
        extracted = extract_text_windows_ocr(image)
        claim = pick_main_claim(user_question or extracted) or "Ekrandan metin okunamadı"
        return self._build_local_result(extracted, claim)

    def _verify_text_locally(self, text: str) -> VerificationResult:
        claim = pick_main_claim(text) or text[:160]
        return self._build_local_result(text, claim)

    def _build_local_result(self, extracted: str, claim: str) -> VerificationResult:
        news_hits = search_google_news_rss(claim, lang="tr", max_results=4)
        ddg_hits = search_duckduckgo(claim, max_results=4)
        wiki_hits = search_wikipedia(claim, lang="tr", max_results=2)
        all_hits = news_hits + ddg_hits + wiki_hits
        verdict, confidence, summary, explanation, flags, sources = evaluate_web_hits(
            extracted, claim, all_hits
        )
        return VerificationResult(
            extracted_text=extracted,
            main_claim=claim,
            verdict=verdict,
            confidence_score=confidence,
            summary=summary,
            explanation=explanation,
            red_flags=flags,
            search_queries=[claim] if claim else [],
            sources=sources,
            used_model="Windows OCR + Web Arama (Yedek Mod)",
        )
