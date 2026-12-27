"""Ekran tarama sonrası kompakt yüzen önizleme penceresi (Floating HUD)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.database import VerificationRecord
from src.ui.styles import format_verdict_label, get_palette, get_verdict_colors


class FloatingHud(QWidget):
    """Ana pencereyi açmadan ekran tarama durumunu ve sonucunu gösteren monokrom HUD."""

    open_details_requested = Signal(int)  # record_id
    closed = Signal()

    def __init__(self, theme_mode: str = "dark", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme_mode = theme_mode
        self._record_id: Optional[int] = None
        self._drag_offset: Optional[QPoint] = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)

        self._card = QFrame()
        self._card.setObjectName("HudCard")
        self._card_layout = QVBoxLayout(self._card)
        self._card_layout.setContentsMargins(16, 14, 16, 14)
        self._card_layout.setSpacing(10)
        outer.addWidget(self._card)

    def _clear_card(self) -> None:
        while self._card_layout.count():
            child = self._card_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()
            elif child.layout() is not None:
                self._clear_sub_layout(child.layout())

    def _clear_sub_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
            elif item.layout() is not None:
                self._clear_sub_layout(item.layout())

    def _apply_card_style(self, theme_mode: str) -> None:
        self._theme_mode = theme_mode
        pal = get_palette(theme_mode)
        self._card.setStyleSheet(
            f"QFrame#HudCard {{"
            f" background-color: {pal.card_bg};"
            f" border: 1px solid {pal.border_strong};"
            f" border-radius: 14px;"
            f"}}"
        )

    def _create_close_button(self, pal) -> QPushButton:
        """Üst sağ köşe için belirgin monokrom kapatma butonu oluşturur."""
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.setToolTip("Kapat (ESC)")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(
            f"QPushButton {{"
            f" background-color: {pal.surface_alt}; color: {pal.text_primary};"
            f" border: 1px solid {pal.border_strong}; border-radius: 14px;"
            f" font-size: 12px; font-weight: 700; padding: 0px;"
            f"}}"
            f"QPushButton:hover {{"
            f" background-color: {pal.primary_btn_bg}; color: {pal.primary_btn_text};"
            f" border-color: {pal.primary_btn_bg};"
            f"}}"
        )
        close_btn.clicked.connect(self._dismiss)
        return close_btn

    def _create_dismiss_text_button(self, pal) -> QPushButton:
        """Alt satır için açık 'Kapat' butonu oluşturur."""
        btn = QPushButton("Kapat")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            f"QPushButton {{"
            f" background-color: {pal.surface_alt}; color: {pal.text_primary};"
            f" border: 1px solid {pal.border_strong}; border-radius: 8px;"
            f" padding: 6px 12px; font-size: 12px; font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{"
            f" background-color: {pal.surface_hover};"
            f"}}"
        )
        btn.clicked.connect(self._dismiss)
        return btn

    def _position_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        self.adjustSize()
        x = avail.right() - self.width() - 22
        y = avail.bottom() - self.height() - 22
        self.move(max(avail.left() + 12, x), max(avail.top() + 12, y))

    def show_loading(self, theme_mode: str = "dark", message: str = "") -> None:
        """Doğrulama sürerken kompakt yükleniyor kapsülü gösterir."""
        self._record_id = None
        self._clear_card()
        self._apply_card_style(theme_mode)
        pal = get_palette(theme_mode)
        self.setFixedWidth(370)

        top = QHBoxLayout()
        title = QLabel("FactLens AI")
        title.setStyleSheet(f"color: {pal.text_primary}; font-size: 13px; font-weight: 800;")
        top.addWidget(title)
        top.addStretch()

        top.addWidget(self._create_close_button(pal))
        self._card_layout.addLayout(top)

        msg_lbl = QLabel(message or "Ekran okunuyor ve internetten doğrulanıyor...")
        msg_lbl.setWordWrap(True)
        msg_lbl.setStyleSheet(f"color: {pal.text_secondary}; font-size: 12px;")
        self._card_layout.addWidget(msg_lbl)

        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setFixedHeight(6)
        self._card_layout.addWidget(bar)

        self._position_bottom_right()
        self.show()
        self.raise_()

    def show_result(self, rec: VerificationRecord, theme_mode: str = "dark") -> None:
        """Doğrulama tamamlanınca mini özet kartını gösterir."""
        self._record_id = rec.id
        self._clear_card()
        self._apply_card_style(theme_mode)
        pal = get_palette(theme_mode)
        bg, border, fg = get_verdict_colors(rec.verdict, theme_mode)
        self.setFixedWidth(410)

        # Üst satır: Karar rozeti + Güven + Kapat
        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel(format_verdict_label(rec.verdict))
        badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1.5px solid {border};"
            " padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 800;"
        )
        top.addWidget(badge)

        score_lbl = QLabel(f"%{rec.confidence_score}")
        score_lbl.setStyleSheet(
            f"color: {pal.text_primary}; font-size: 12px; font-weight: 700;"
        )
        top.addWidget(score_lbl)
        top.addStretch()

        top.addWidget(self._create_close_button(pal))
        self._card_layout.addLayout(top)

        # İddia başlığı
        claim_text = (rec.main_claim or "Doğrulanan İçerik").strip()
        if len(claim_text) > 120:
            claim_text = claim_text[:117] + "..."
        claim_lbl = QLabel(claim_text)
        claim_lbl.setWordWrap(True)
        claim_lbl.setStyleSheet(
            f"color: {pal.text_primary}; font-size: 13px; font-weight: 700;"
        )
        self._card_layout.addWidget(claim_lbl)

        # Özet
        if rec.summary:
            sum_text = rec.summary.strip()
            if len(sum_text) > 180:
                sum_text = sum_text[:177] + "..."
            sum_lbl = QLabel(sum_text)
            sum_lbl.setWordWrap(True)
            sum_lbl.setStyleSheet(f"color: {pal.text_secondary}; font-size: 12px;")
            self._card_layout.addWidget(sum_lbl)

        # Bilgi etiketleri + Detaylar butonu
        bottom = QHBoxLayout()
        bottom.setSpacing(6)

        chips = []
        if rec.claims_breakdown:
            chips.append(f"{len(rec.claims_breakdown)} iddia")
        if rec.sources:
            chips.append(f"{len(rec.sources)} kaynak")
        if rec.visual_analysis and rec.visual_analysis.manipulation_risk in ("ORTA", "YÜKSEK"):
            chips.append(f"Görsel Risk: {rec.visual_analysis.manipulation_risk}")

        if chips:
            meta_lbl = QLabel(" • ".join(chips))
            meta_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px;")
            bottom.addWidget(meta_lbl)

        bottom.addStretch()

        bottom.addWidget(self._create_dismiss_text_button(pal))

        open_btn = QPushButton("Detayları Aç →")
        open_btn.setStyleSheet(
            f"background-color: {pal.primary_btn_bg}; color: {pal.primary_btn_text};"
            " border: none; border-radius: 8px; padding: 6px 12px; font-size: 12px; font-weight: 700;"
        )
        open_btn.clicked.connect(self._on_open_details)
        bottom.addWidget(open_btn)
        self._card_layout.addLayout(bottom)

        self._position_bottom_right()
        self.show()
        self.raise_()

    def show_error(self, message: str, theme_mode: str = "dark") -> None:
        """Hata mesajını kompakt HUD içinde gösterir."""
        self._record_id = None
        self._clear_card()
        self._apply_card_style(theme_mode)
        pal = get_palette(theme_mode)
        self.setFixedWidth(370)

        top = QHBoxLayout()
        title = QLabel("FactLens AI • Hata")
        title.setStyleSheet(f"color: {pal.text_primary}; font-size: 13px; font-weight: 800;")
        top.addWidget(title)
        top.addStretch()

        top.addWidget(self._create_close_button(pal))
        self._card_layout.addLayout(top)

        err_lbl = QLabel(message[:220])
        err_lbl.setWordWrap(True)
        err_lbl.setStyleSheet(f"color: {pal.text_secondary}; font-size: 12px;")
        self._card_layout.addWidget(err_lbl)

        err_bottom = QHBoxLayout()
        err_bottom.addStretch()
        err_bottom.addWidget(self._create_dismiss_text_button(pal))
        self._card_layout.addLayout(err_bottom)

        self._position_bottom_right()
        self.show()
        self.raise_()

    def _on_open_details(self) -> None:
        rid = self._record_id
        self.hide()
        if rid is not None:
            self.open_details_requested.emit(rid)

    def _dismiss(self) -> None:
        self.hide()
        self.closed.emit()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._dismiss()
            return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_offset = None
