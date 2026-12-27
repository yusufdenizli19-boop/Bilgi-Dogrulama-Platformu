"""Çoklu monitör destekli ekran görüntüsü yakalama ve kaydetme yardımcıları."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Tuple

import mss
from PIL import Image


def capture_virtual_screen() -> Tuple[Image.Image, Tuple[int, int, int, int]]:
    """Tüm monitörleri kapsayan sanal masaüstü görüntüsünü ve (left, top, width, height) döndürür."""
    with mss.mss() as sct:
        monitor = sct.monitors[0]  # 0 = birleşik tüm monitörler
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        bounds = (
            int(monitor["left"]),
            int(monitor["top"]),
            int(monitor["width"]),
            int(monitor["height"]),
        )
        return img, bounds


def crop_screen_region(
    full_image: Image.Image,
    virtual_bounds: Tuple[int, int, int, int],
    global_rect: Tuple[int, int, int, int],
) -> Image.Image:
    """Global ekran koordinatlarındaki (x, y, w, h) dikdörtgenini sanal ekran görüntüsünden kırpar."""
    v_left, v_top, v_width, v_height = virtual_bounds
    gx, gy, gw, gh = global_rect

    left = max(0, gx - v_left)
    top = max(0, gy - v_top)
    right = min(v_width, left + gw)
    bottom = min(v_height, top + gh)

    if right <= left or bottom <= top:
        raise ValueError("Seçilen alan geçersiz veya çok küçük.")

    return full_image.crop((left, top, right, bottom))


def save_capture_image(image: Image.Image, captures_dir: Path, prefix: str = "scan") -> Path:
    """Yakalanan ekran görüntüsünü zaman damgasıyla PNG olarak kaydeder."""
    captures_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    out_path = captures_dir / f"{prefix}_{stamp}.png"
    image.save(out_path, format="PNG")
    return out_path
