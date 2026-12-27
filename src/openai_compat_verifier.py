"""OpenAI-uyumlu API'ler (Groq, OpenRouter, OpenAI, Ollama) + Web Arama doğrulama servisi."""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import requests
from PIL import Image

from src.database import VerificationSource
from src.gemini_verifier import (
    VerificationResult,
    _extract_json_dict,
    parse_gemini_response,
    prepare_image_bytes,
)

OPENAI_COMPAT_SYSTEM_INSTRUCTION = """Sen FactLens AI adlı uzman bir sahte haber, görsel doğrulama ve bilgi kontrol (fact-checking) asistanısın.
Görevin, sana verilen metni/gözlemi ve 'İnternet Arama Bulguları' bölümündeki güncel web sonuçlarını analiz ederek iddianın doğruluğunu değerlendirmektir.

Kurallar:
1. Hiçbir araç veya fonksiyon çağrısı (tool/function call) yapma; doğrulama için yalnızca sana sağlanan metni ve 'İnternet Arama Bulguları'nı kullan.
2. Çoklu İddia Parçalama (claims_breakdown): Birden fazla iddia/madde varsa her birini ayrı değerlendir.
3. Görsel / Deepfake ve Bağlam Analizi (visual_analysis): Eğer görsel ön gözlem varsa risk seviyesini ("YOK", "DÜŞÜK", "ORTA", "YÜKSEK") belirt; sadece metin doğrulamasıysa null bırak.
4. Yanıtını her zaman kullanıcının istediği dilde (varsayılan Türkçe) ve YALNIZCA geçerli bir JSON nesnesi olarak döndür. Başka açıklama ekleme.

JSON şeması:
{
  "extracted_text": "Ekranda okunan metin veya görsel içeriğin kısa dökümü",
  "main_claim": "Doğrulanan ana iddia veya haber başlığı (tek cümle)",
  "verdict": "DOĞRU | YANLIŞ / SAHTE | KISMEN DOĞRU / YANILTICI | DOĞRULANAMADI | BİLGİ NOTU",
  "confidence_score": 0-100 arası tam sayı,
  "summary": "1-2 cümlelik net karar özeti",
  "explanation": "Sağlanan arama bulgularına dayanan detaylı, kanıtlı açıklama",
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
    "summary": "Görselin bağlamı veya olası manipülasyon bulguları",
    "indicators": ["Tespit edilen bulgu"]
  }
}
"""
from src.local_verifier import (
    extract_text_windows_ocr,
    pick_main_claim,
    search_duckduckgo,
    search_google_news_rss,
    search_wikipedia,
)


class OpenAICompatibleVerifier:
    """Groq, OpenRouter, OpenAI, Ollama veya özel OpenAI-uyumlu uç noktalarla doğrulama yapar."""

    def __init__(
        self,
        base_url: str,
        model_name: str,
        api_key: str = "",
        provider_label: str = "OpenAI-Uyumlu",
        requires_key: bool = True,
        timeout: int = 45,
    ) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.model_name = (model_name or "").strip()
        self.api_key = (api_key or "").strip()
        self.provider_label = provider_label
        self.requires_key = requires_key
        self.timeout = timeout

    def _validate_config(self) -> None:
        if not self.base_url:
            raise ValueError(f"{self.provider_label} için Base URL tanımlı değil.")
        if not self.model_name:
            raise ValueError(f"{self.provider_label} için model adı tanımlı değil.")
        if self.requires_key and not self.api_key:
            raise ValueError(
                f"{self.provider_label} API anahtarı tanımlı değil. Ayarlar'dan anahtarınızı girin."
            )

    def _chat(self, messages: List[Dict[str, Any]], temperature: float = 0.2) -> str:
        url = f"{self.base_url}/chat/completions"
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model_name,
            "messages": messages,
            "temperature": temperature,
        }

        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
        except requests.ConnectionError as exc:
            raise RuntimeError(
                f"{self.provider_label} sunucusuna bağlanılamadı ({self.base_url}). "
                "İnternet bağlantınızı veya Ollama kullanıyorsanız uygulamanın açık olduğunu kontrol edin."
            ) from exc
        except requests.RequestException as exc:
            raise RuntimeError(f"{self.provider_label} bağlantı hatası: {exc}") from exc

        if resp.status_code in (401, 403):
            raise RuntimeError(
                f"{self.provider_label} API anahtarı geçersiz veya yetkisiz ({resp.status_code})."
            )
        if resp.status_code == 429:
            raise RuntimeError(
                f"{self.provider_label} istek/kota sınırı aşıldı (429). Kısa süre sonra tekrar deneyin."
            )
        if resp.status_code >= 400:
            detail = resp.text[:300]
            raise RuntimeError(
                f"{self.provider_label} API hatası ({resp.status_code}): {detail}"
            )

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"{self.provider_label} boş yanıt döndürdü.")
        content = choices[0].get("message", {}).get("content", "")
        return str(content or "").strip()

    def verify_image(
        self,
        image: Image.Image,
        user_question: str = "",
        language: str = "Türkçe",
    ) -> VerificationResult:
        """Görseli okur (Vision veya Windows OCR), internetten arar ve LLM ile doğrular."""
        self._validate_config()
        extracted_text = ""
        main_claim = ""
        visual_note = ""

        # 1) Önce Vision ile görseli okumayı dene; model Vision desteklemiyorsa Windows OCR'a düş
        img_bytes = prepare_image_bytes(image, max_side=1600)
        b64 = base64.b64encode(img_bytes).decode("ascii")
        vision_prompt = (
            "Bu ekran görüntüsündeki tüm okunabilir metni, ana iddiayı, arama sorgusunu ve "
            "varsa görsel manipülasyon/bağlam gözlemlerini YALNIZCA JSON olarak çıkar:\n"
            '{"extracted_text": "...", "main_claim": "...", "search_query": "...", "visual_note": "..."}'
        )
        if user_question.strip():
            vision_prompt += f"\nKullanıcı sorusu: {user_question.strip()}"

        try:
            raw_vision = self._chat(
                [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": vision_prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{b64}"},
                            },
                        ],
                    }
                ],
                temperature=0.1,
            )
            parsed_v = _extract_json_dict(raw_vision) or {}
            extracted_text = str(parsed_v.get("extracted_text") or raw_vision).strip()
            main_claim = str(parsed_v.get("main_claim") or "").strip()
            search_query = str(parsed_v.get("search_query") or main_claim).strip()
            visual_note = str(parsed_v.get("visual_note") or "").strip()
        except RuntimeError as exc:
            # Sadece metin modellerinde (400/404/422 vision unsupported) Windows OCR ile devam et
            msg_up = str(exc).upper()
            if any(code in msg_up for code in ("(400)", "(404)", "(422)", "IMAGE", "VISION")):
                extracted_text = extract_text_windows_ocr(image)
                main_claim = pick_main_claim(user_question or extracted_text)
                search_query = main_claim
            else:
                raise

        if not main_claim:
            main_claim = pick_main_claim(user_question or extracted_text) or "Ekrandan metin okunamadı"
        if not search_query:
            search_query = main_claim

        return self._verify_with_web_search(
            extracted_text=extracted_text,
            claim=main_claim,
            search_query=search_query,
            user_question=user_question,
            visual_note=visual_note,
            language=language,
            is_image=True,
        )

    def verify_text(
        self,
        claim_text: str,
        language: str = "Türkçe",
    ) -> VerificationResult:
        """Metin iddiasını internet araması + seçili LLM ile doğrular."""
        self._validate_config()
        text = (claim_text or "").strip()
        if not text:
            raise ValueError("Doğrulanacak metin boş olamaz.")

        claim = pick_main_claim(text) or text[:160]
        return self._verify_with_web_search(
            extracted_text=text,
            claim=claim,
            search_query=claim,
            user_question="",
            visual_note="",
            language=language,
            is_image=False,
        )

    def _verify_with_web_search(
        self,
        extracted_text: str,
        claim: str,
        search_query: str,
        user_question: str,
        visual_note: str,
        language: str,
        is_image: bool,
    ) -> VerificationResult:
        news_hits = search_google_news_rss(search_query, lang="tr", max_results=4)
        ddg_hits = search_duckduckgo(search_query, max_results=4)
        wiki_hits = search_wikipedia(search_query, lang="tr", max_results=2)
        all_hits = news_hits + ddg_hits + wiki_hits

        sources: List[VerificationSource] = []
        seen_urls = set()
        evidence_lines: List[str] = []
        for idx, (title, url, snippet) in enumerate(all_hits, start=1):
            if url not in seen_urls:
                seen_urls.add(url)
                sources.append(VerificationSource(title=title, url=url))
            evidence_lines.append(f"[{idx}] {title} ({url}): {snippet}")

        evidence_block = (
            "\n".join(evidence_lines)
            if evidence_lines
            else "İnternet aramasında doğrudan eşleşen sonuç bulunamadı."
        )

        today_str = datetime.now().strftime("%Y-%m-%d")
        user_prompt = (
            f"Bugünün tarihi: {today_str}.\n"
            f"Yanıt dili: {language}.\n"
            f"Ekrandan okunan metin:\n{extracted_text}\n\n"
            f"Ana iddia: {claim}\n"
        )
        if user_question.strip():
            user_prompt += f"Kullanıcı sorusu: {user_question.strip()}\n"
        if visual_note:
            user_prompt += f"Görsel ön gözlem: {visual_note}\n"
        if not is_image:
            user_prompt += "Not: Bu bir metin doğrulamasıdır, visual_analysis alanını null bırak.\n"
        user_prompt += (
            f"\nİnternet Arama Bulguları (DuckDuckGo & Wikipedia):\n{evidence_block}\n\n"
            "Yukarıdaki arama bulgularına dayanarak JSON formatında doğrulama raporunu üret."
        )

        raw_llm = self._chat(
            [
                {"role": "system", "content": OPENAI_COMPAT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )

        result = parse_gemini_response(
            raw_llm,
            search_queries=[search_query] if search_query else [],
            sources=sources,
        )
        if not result.extracted_text and extracted_text:
            result.extracted_text = extracted_text
        if not result.main_claim and claim:
            result.main_claim = claim
        result.used_model = f"{self.provider_label.split('(')[0].strip()}: {self.model_name}"
        return result
