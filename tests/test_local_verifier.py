"""Yerel Windows OCR ve Web arama yedek doğrulayıcı testleri."""

from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

from src.local_verifier import (
    evaluate_web_hits,
    extract_text_windows_ocr,
    pick_main_claim,
    search_google_news_rss,
)


def test_windows_ocr_reads_turkish_text() -> None:
    img = Image.new("RGB", (900, 160), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 32)
    draw.text((20, 50), "Mars yarın Ay kadar büyük görünecek!", fill="black", font=font)

    text = extract_text_windows_ocr(img)
    assert "Mars" in text
    assert "görünecek" in text


def test_pick_main_claim_and_evaluate_web_hits() -> None:
    claim = pick_main_claim("Kısa\nMars yarın Ay kadar büyük görünecek iddiası doğru mu?")
    assert "Mars" in claim

    verdict, score, summary, explanation, flags, sources = evaluate_web_hits(
        extracted_text=claim,
        claim=claim,
        web_hits=[
            ("Teyit.org", "https://teyit.org/mars", "Bu iddia yanlıştır ve asılsızdır."),
            ("NASA", "https://science.nasa.gov/mars", "Mars information"),
        ],
    )
    assert verdict == "YANLIŞ / SAHTE"
    assert score >= 65
    assert len(sources) == 2
    assert any("Windows OCR" in f for f in flags)


def test_search_google_news_rss_parses_items(monkeypatch) -> None:
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <item>
          <title>Merkez Bankası faiz kararını açıkladı - AA</title>
          <link>https://www.aa.com.tr/ekonomi/faiz</link>
          <pubDate>Sun, 20 Dec 2026 02:00:00 GMT</pubDate>
          <source url="https://www.aa.com.tr">Anadolu Ajansı</source>
        </item>
      </channel>
    </rss>"""

    monkeypatch.setattr(
        "src.local_verifier.requests.get",
        lambda *a, **kw: SimpleNamespace(raise_for_status=lambda: None, text=rss_xml),
    )

    hits = search_google_news_rss("Merkez Bankası faiz kararı", lang="tr", max_results=3)
    assert len(hits) == 1
    title, url, snippet = hits[0]
    assert "Merkez Bankası" in title
    assert url == "https://www.aa.com.tr/ekonomi/faiz"
    assert "Anadolu Ajansı" in snippet
    assert "20 Dec 2026" in snippet
