"""Gemini kotası dolduğunda veya API anahtarı yokken çalışan ücretsiz yerel OCR + Web doğrulama modülü."""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Tuple
from urllib.parse import parse_qs, unquote, urlparse

import requests
from PIL import Image

from src.database import VerificationSource

_POWERSHELL_OCR_SCRIPT = r"""
param([string]$ImagePath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$bytes = [System.IO.File]::ReadAllBytes($ImagePath)
$ibuf = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($bytes)
$stream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$writeOp = $stream.WriteAsync($ibuf)
$asTaskUInt = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperationWithProgress`2'
})[0]
$wTask = $asTaskUInt.MakeGenericMethod([uint32], [uint32]).Invoke($null, @($writeOp))
$wTask.Wait(-1) | Out-Null
$stream.Seek(0)

$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])

$engine = $null
try {
    $lang = New-Object Windows.Globalization.Language('tr')
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
} catch {}
if (-not $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if (-not $engine) {
    throw 'Windows OCR motoru başlatılamadı.'
}

$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Write-Output $result.Text
"""

_DEBUNK_KEYWORDS = (
    "yanlış",
    "asılsız",
    "sahte",
    "yalan",
    "uydurma",
    "doğru değil",
    "gerçeği yansıtmıyor",
    "iddiası doğru değil",
    "montaj",
    "manipülasyon",
    "false",
    "fake",
    "hoax",
    "debunk",
    "misleading",
)

_CONFIRM_KEYWORDS = (
    "doğrulandı",
    "resmi açıklama",
    "onaylandı",
    "doğru",
    "gerçek",
    "confirmed",
    "official",
)


def extract_text_windows_ocr(image: Image.Image) -> str:
    """Windows 10/11 yerleşik OCR motoruyla görseldeki metni okur (API gerektirmez)."""
    if sys.platform != "win32":
        return ""

    # Küçük kırpmalarda OCR doğruluğu için görseli en az 600px genişliğe ölçekle
    work = image.convert("RGB")
    if work.width < 600:
        scale = 600 / max(1, work.width)
        work = work.resize(
            (max(1, int(work.width * scale)), max(1, int(work.height * scale))),
            Image.Resampling.LANCZOS,
        )

    tmp_img = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp_ps1 = tempfile.NamedTemporaryFile(suffix=".ps1", delete=False, mode="w", encoding="utf-8")
    try:
        work.save(tmp_img.name, format="PNG")
        tmp_img.close()
        tmp_ps1.write(_POWERSHELL_OCR_SCRIPT)
        tmp_ps1.close()

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                tmp_ps1.name,
                "-ImagePath",
                tmp_img.name,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=creationflags,
        )
        if proc.returncode != 0:
            return ""
        return (proc.stdout or "").strip()
    except Exception:
        return ""
    finally:
        for path_str in (tmp_img.name, tmp_ps1.name):
            try:
                os.unlink(path_str)
            except OSError:
                pass


def search_duckduckgo(query: str, max_results: int = 5) -> List[Tuple[str, str, str]]:
    """DuckDuckGo HTML üzerinden API anahtarsız web araması yapar."""
    q = (query or "").strip()
    if not q:
        return []

    results: List[Tuple[str, str, str]] = []
    try:
        resp = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": q},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) FactLensAI/1.0"},
            timeout=10,
        )
        resp.raise_for_status()
        body = resp.text

        link_matches = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            body,
            re.DOTALL | re.IGNORECASE,
        )
        snippet_matches = re.findall(
            r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
            body,
            re.DOTALL | re.IGNORECASE,
        )

        for idx, (raw_href, raw_title) in enumerate(link_matches[:max_results]):
            title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
            snippet = ""
            if idx < len(snippet_matches):
                snippet = html.unescape(re.sub(r"<[^>]+>", "", snippet_matches[idx])).strip()

            href = html.unescape(raw_href).strip()
            if "uddg=" in href:
                parsed = urlparse(href)
                qs = parse_qs(parsed.query)
                if "uddg" in qs and qs["uddg"]:
                    href = unquote(qs["uddg"][0])
            if href.startswith("//"):
                href = "https:" + href

            if href.startswith("http") and title:
                results.append((title, href, snippet))
    except Exception:
        return []

    return results


def search_wikipedia(query: str, lang: str = "tr", max_results: int = 3) -> List[Tuple[str, str, str]]:
    """Wikipedia API üzerinden ansiklopedik doğrulama araması yapar."""
    q = (query or "").strip()
    if not q:
        return []

    results: List[Tuple[str, str, str]] = []
    try:
        resp = requests.get(
            f"https://{lang}.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": q,
                "srlimit": max_results,
                "format": "json",
                "utf8": 1,
            },
            headers={"User-Agent": "FactLensAI/1.0"},
            timeout=8,
        )
        resp.raise_for_status()
        items = resp.json().get("query", {}).get("search", [])
        for item in items:
            title = str(item.get("title") or "").strip()
            snippet = html.unescape(re.sub(r"<[^>]+>", "", str(item.get("snippet") or ""))).strip()
            if title:
                url = f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}"
                results.append((f"Wikipedia: {title}", url, snippet))
    except Exception:
        return []
    return results


def search_google_news_rss(
    query: str, lang: str = "tr", max_results: int = 5
) -> List[Tuple[str, str, str]]:
    """Google News RSS üzerinden güncel son dakika haberlerini arar (API anahtarı gerektirmez)."""
    q = (query or "").strip()
    if not q:
        return []

    hl = "tr" if lang == "tr" else "en-US"
    gl = "TR" if lang == "tr" else "US"
    ceid = "TR:tr" if lang == "tr" else "US:en"

    results: List[Tuple[str, str, str]] = []
    try:
        resp = requests.get(
            "https://news.google.com/rss/search",
            params={"q": q, "hl": hl, "gl": gl, "ceid": ceid},
            headers={"User-Agent": "FactLensAI/1.0"},
            timeout=8,
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)
        for item in root.findall("./channel/item"):
            title = html.unescape((item.findtext("title") or "").strip())
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source_name = (source_el.text or "").strip() if source_el is not None else ""
            if not title or not link:
                continue
            meta_parts = [p for p in (source_name, pub_date) if p]
            snippet = " • ".join(meta_parts) if meta_parts else "Google News güncel haber kaydı"
            results.append((f"Haber: {title}", link, snippet))
            if len(results) >= max_results:
                break
    except Exception:
        return []
    return results


def pick_main_claim(text: str) -> str:
    """OCR veya metin içinden aranabilir en anlamlı ana cümleyi/başlığı seçer."""
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    # İlk anlamlı cümleyi veya en fazla 160 karakterlik kısmı al
    parts = re.split(r"(?<=[.!?])\s+|\n+", cleaned)
    for part in parts:
        p = part.strip()
        if len(p) >= 12:
            return p[:160]
    return cleaned[:160]


def evaluate_web_hits(
    extracted_text: str,
    claim: str,
    web_hits: List[Tuple[str, str, str]],
) -> Tuple[str, int, str, str, List[str], List[VerificationSource]]:
    """Web arama sonuçlarından karar, güven skoru, özet, açıklama ve kaynakları üretir."""
    sources: List[VerificationSource] = []
    seen_urls = set()
    debunk_score = 0
    confirm_score = 0
    bullets: List[str] = []

    for title, url, snippet in web_hits:
        if url not in seen_urls:
            seen_urls.add(url)
            sources.append(VerificationSource(title=title, url=url))

        combined = f"{title} {snippet}".lower()
        if any(kw in combined for kw in _DEBUNK_KEYWORDS):
            debunk_score += 2 if any(fc in url.lower() for fc in ("teyit", "dogrulukpayi", "snopes")) else 1
        if any(kw in combined for kw in _CONFIRM_KEYWORDS):
            confirm_score += 1

        if snippet:
            bullets.append(f"• {title}: {snippet}")
        else:
            bullets.append(f"• {title}")

    if not web_hits:
        verdict = "DOĞRULANAMADI"
        confidence = 25
        summary = "İnternet aramasından bu iddiayı doğrulayacak sonuç alınamadı."
        explanation = (
            "Ekrandan metin okundu ancak internet aramasında eşleşen yeterli kaynak bulunamadı. "
            "İddiayı daha kısa veya anahtar kelimelerle aramayı deneyebilirsiniz."
        )
    elif debunk_score > confirm_score and debunk_score >= 1:
        verdict = "YANLIŞ / SAHTE"
        confidence = min(85, 55 + debunk_score * 10)
        summary = "Web arama sonuçlarında iddianın yanlış veya yanıltıcı olduğuna dair bulgular var."
        explanation = "İnternet araması bulguları:\n" + "\n".join(bullets)
    elif confirm_score > 0 and debunk_score == 0:
        verdict = "DOĞRU"
        confidence = min(80, 50 + confirm_score * 10)
        summary = "Web arama sonuçları iddiayı destekleyen kayıtlar içeriyor; kaynakları inceleyin."
        explanation = "İnternet araması bulguları:\n" + "\n".join(bullets)
    else:
        verdict = "BİLGİ NOTU"
        confidence = 50
        summary = "İlgili web ve ansiklopedi kaynakları bulundu; kesin karar için kaynak özetlerini inceleyin."
        explanation = "İnternet araması bulguları:\n" + "\n".join(bullets)

    flags = [
        "Ücretsiz Yedek Mod (Windows OCR + Web Arama) ile doğrulandı (Gemini API kotası dolu veya kapalı)."
    ]
    return verdict, confidence, summary, explanation, flags, sources
