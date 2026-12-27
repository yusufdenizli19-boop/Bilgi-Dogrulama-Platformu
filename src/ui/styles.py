"""Modern monokrom (Siyah / Beyaz) uygulama teması ve görsel yardımcılar."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap


@dataclass(frozen=True)
class ThemePalette:
    """Siyah veya Beyaz monokrom tema renk paleti."""

    mode: str
    window_bg: str
    header_bg: str
    sidebar_bg: str
    card_bg: str
    surface_alt: str
    surface_hover: str
    selected_bg: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    primary_btn_bg: str
    primary_btn_hover: str
    primary_btn_text: str
    secondary_btn_bg: str
    secondary_btn_hover: str
    secondary_btn_text: str
    input_bg: str
    scrollbar_handle: str
    accent_fill: str


DARK_MONOCHROME = ThemePalette(
    mode="dark",
    window_bg="#09090B",
    header_bg="#09090B",
    sidebar_bg="#0D0D10",
    card_bg="#131317",
    surface_alt="#1A1A20",
    surface_hover="#1D1D24",
    selected_bg="#202027",
    border="#26262C",
    border_strong="#3F3F46",
    text_primary="#FAFAFA",
    text_secondary="#A1A1AA",
    text_muted="#71717A",
    primary_btn_bg="#FFFFFF",
    primary_btn_hover="#E4E4E7",
    primary_btn_text="#09090B",
    secondary_btn_bg="#18181D",
    secondary_btn_hover="#24242B",
    secondary_btn_text="#FAFAFA",
    input_bg="#09090B",
    scrollbar_handle="#2E2E36",
    accent_fill="#FFFFFF",
)

LIGHT_MONOCHROME = ThemePalette(
    mode="light",
    window_bg="#F7F7F8",
    header_bg="#FFFFFF",
    sidebar_bg="#F2F2F4",
    card_bg="#FFFFFF",
    surface_alt="#F4F4F6",
    surface_hover="#ECECEF",
    selected_bg="#E4E4E7",
    border="#E4E4E7",
    border_strong="#A1A1AA",
    text_primary="#09090B",
    text_secondary="#52525B",
    text_muted="#71717A",
    primary_btn_bg="#09090B",
    primary_btn_hover="#27272A",
    primary_btn_text="#FFFFFF",
    secondary_btn_bg="#FFFFFF",
    secondary_btn_hover="#F4F4F5",
    secondary_btn_text="#09090B",
    input_bg="#FFFFFF",
    scrollbar_handle="#D4D4D8",
    accent_fill="#09090B",
)


def get_palette(theme_mode: str = "dark") -> ThemePalette:
    """Seçilen tema moduna göre monokrom paleti döndürür."""
    return LIGHT_MONOCHROME if (theme_mode or "").lower() == "light" else DARK_MONOCHROME


VERDICT_ICONS: Dict[str, str] = {
    "DOĞRU": "✓",
    "YANLIŞ / SAHTE": "✕",
    "KISMEN DOĞRU / YANILTICI": "◐",
    "DOĞRULANAMADI": "?",
    "BİLGİ NOTU": "i",
}


def get_verdict_colors(verdict: str, theme_mode: str = "dark") -> Tuple[str, str, str]:
    """Karar türüne göre monokrom (arka_plan, kenarlık, metin) üçlüsünü döndürür."""
    is_light = (theme_mode or "").lower() == "light"
    if is_light:
        mapping: Dict[str, Tuple[str, str, str]] = {
            "DOĞRU": ("#09090B", "#09090B", "#FFFFFF"),
            "YANLIŞ / SAHTE": ("#FFFFFF", "#09090B", "#09090B"),
            "KISMEN DOĞRU / YANILTICI": ("#E4E4E7", "#52525B", "#18181B"),
            "DOĞRULANAMADI": ("#F4F4F5", "#A1A1AA", "#52525B"),
            "BİLGİ NOTU": ("#F4F4F5", "#27272A", "#18181B"),
        }
        return mapping.get(verdict, mapping["DOĞRULANAMADI"])

    mapping_dark: Dict[str, Tuple[str, str, str]] = {
        "DOĞRU": ("#FAFAFA", "#FAFAFA", "#09090B"),
        "YANLIŞ / SAHTE": ("#09090B", "#FAFAFA", "#FAFAFA"),
        "KISMEN DOĞRU / YANILTICI": ("#27272A", "#71717A", "#E4E4E7"),
        "DOĞRULANAMADI": ("#18181B", "#3F3F46", "#A1A1AA"),
        "BİLGİ NOTU": ("#18181B", "#52525B", "#E4E4E7"),
    }
    return mapping_dark.get(verdict, mapping_dark["DOĞRULANAMADI"])


def format_verdict_label(verdict: str) -> str:
    """Karar metnine monokrom sembol ekler."""
    icon = VERDICT_ICONS.get(verdict, "•")
    return f"{icon}  {verdict}"


def create_app_icon(size: int = 64, theme_mode: str = "dark") -> QIcon:
    """FactLens AI için minimalist siyah-beyaz vektör uygulama ikonu üretir."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    is_light = (theme_mode or "").lower() == "light"
    bg_color = QColor("#FFFFFF") if is_light else QColor("#09090B")
    fg_color = QColor("#09090B") if is_light else QColor("#FFFFFF")
    border_color = QColor("#09090B") if is_light else QColor("#3F3F46")

    margin = max(2, int(size * 0.06))
    painter.setBrush(bg_color)
    painter.setPen(QPen(border_color, max(1.5, size * 0.04)))
    painter.drawRoundedRect(
        margin, margin, size - 2 * margin, size - 2 * margin, size * 0.24, size * 0.24
    )

    pen = QPen(fg_color)
    pen.setWidthF(max(2.0, size * 0.09))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    cx = int(size * 0.44)
    cy = int(size * 0.44)
    r = int(size * 0.20)
    painter.drawEllipse(cx - r, cy - r, r * 2, r * 2)
    painter.drawLine(int(size * 0.59), int(size * 0.59), int(size * 0.75), int(size * 0.75))

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fg_color)
    dot_r = max(2, int(size * 0.055))
    painter.drawEllipse(cx - dot_r, cy - dot_r, dot_r * 2, dot_r * 2)

    painter.end()
    return QIcon(pixmap)


def build_stylesheet(theme_mode: str = "dark") -> str:
    """Seçilen monokrom tema için modern Qt QSS stil şablonu üretir."""
    p = get_palette(theme_mode)
    return f"""
QMainWindow, QDialog {{
    background-color: {p.window_bg};
    color: {p.text_primary};
    font-family: "Segoe UI Variable", "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

QWidget {{
    color: {p.text_primary};
    font-family: "Segoe UI Variable", "Segoe UI", "Inter", sans-serif;
}}

QFrame#HeaderBar {{
    background-color: {p.header_bg};
    border-bottom: 1px solid {p.border};
}}

QFrame#SidebarPanel {{
    background-color: {p.sidebar_bg};
    border-right: 1px solid {p.border};
}}

QFrame#Card {{
    background-color: {p.card_bg};
    border: 1px solid {p.border};
    border-radius: 14px;
}}

QFrame#SourceCard {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 10px;
}}

QFrame#CommandBar {{
    background-color: {p.card_bg};
    border: 1px solid {p.border_strong};
    border-radius: 14px;
}}

QFrame#StatusBanner {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border_strong};
    border-radius: 12px;
}}

QLabel#BrandTitle {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.3px;
    color: {p.text_primary};
}}

QLabel#BrandSubtitle {{
    font-size: 11px;
    color: {p.text_muted};
}}

QLabel#SectionTitle {{
    font-size: 11px;
    font-weight: 700;
    color: {p.text_muted};
    letter-spacing: 1.0px;
}}

QLabel#ClaimTitle {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: -0.2px;
    color: {p.text_primary};
}}

QPushButton {{
    background-color: {p.secondary_btn_bg};
    color: {p.secondary_btn_text};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p.secondary_btn_hover};
    border-color: {p.border_strong};
}}

QPushButton:pressed {{
    background-color: {p.selected_bg};
}}

QPushButton:disabled {{
    background-color: {p.surface_alt};
    color: {p.text_muted};
    border-color: {p.border};
}}

QPushButton:checked {{
    background-color: {p.primary_btn_bg};
    color: {p.primary_btn_text};
    border: 1px solid {p.primary_btn_bg};
}}

QPushButton#PrimaryButton {{
    background-color: {p.primary_btn_bg};
    color: {p.primary_btn_text};
    border: 1px solid {p.primary_btn_bg};
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 700;
}}

QPushButton#PrimaryButton:hover {{
    background-color: {p.primary_btn_hover};
    border-color: {p.primary_btn_hover};
}}

QPushButton#SecondaryButton {{
    background-color: {p.secondary_btn_bg};
    color: {p.secondary_btn_text};
    border: 1px solid {p.border_strong};
    border-radius: 9px;
    padding: 8px 14px;
    font-weight: 600;
}}

QPushButton#SecondaryButton:hover {{
    background-color: {p.secondary_btn_hover};
}}

QPushButton#GhostButton {{
    background-color: transparent;
    color: {p.text_secondary};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 6px 12px;
    font-weight: 600;
}}

QPushButton#GhostButton:hover {{
    background-color: {p.surface_hover};
    color: {p.text_primary};
    border-color: {p.border_strong};
}}

QPushButton#DangerButton {{
    background-color: transparent;
    color: {p.text_secondary};
    border: 1px solid {p.border};
    border-radius: 9px;
}}

QPushButton#DangerButton:hover {{
    background-color: {p.primary_btn_bg};
    color: {p.primary_btn_text};
    border-color: {p.primary_btn_bg};
}}

QLineEdit, QTextEdit, QComboBox {{
    background-color: {p.input_bg};
    color: {p.text_primary};
    border: 1px solid {p.border};
    border-radius: 9px;
    padding: 7px 11px;
    selection-background-color: {p.primary_btn_bg};
    selection-color: {p.primary_btn_text};
}}

QLineEdit:focus, QTextEdit:focus, QComboBox:focus {{
    border-color: {p.border_strong};
}}

QLineEdit#CommandInput {{
    background-color: transparent;
    border: none;
    padding: 6px 4px;
    font-size: 13px;
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {p.card_bg};
    color: {p.text_primary};
    border: 1px solid {p.border_strong};
    selection-background-color: {p.selected_bg};
    selection-color: {p.text_primary};
}}

QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}

QListWidget::item {{
    background-color: {p.card_bg};
    border: 1px solid {p.border};
    border-radius: 11px;
    padding: 0px;
    margin-bottom: 6px;
}}

QListWidget::item:hover {{
    background-color: {p.surface_hover};
    border-color: {p.border_strong};
}}

QListWidget::item:selected {{
    background-color: {p.selected_bg};
    border: 1px solid {p.text_primary};
}}

QScrollArea, QScrollArea > QWidget > QWidget, QWidget#DetailViewport, QWidget#DetailContainer {{
    border: none;
    background-color: {p.window_bg};
}}

QLabel {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {p.scrollbar_handle};
    border-radius: 4px;
    min-height: 24px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p.border_strong};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QProgressBar {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: 4px;
    text-align: center;
    color: {p.text_primary};
    font-size: 10px;
    font-weight: 700;
    height: 8px;
}}

QProgressBar::chunk {{
    background-color: {p.accent_fill};
    border-radius: 3px;
}}

QSplitter::handle {{
    background-color: {p.border};
}}

QCheckBox {{
    spacing: 8px;
    color: {p.text_primary};
}}
"""


DARK_STYLESHEET = build_stylesheet("dark")
LIGHT_STYLESHEET = build_stylesheet("light")
