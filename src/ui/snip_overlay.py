"""Ekranın bir bölgesini sürükleyip seçmek için yarı saydam kırpma katmanı."""

from __future__ import annotations

from typing import Optional

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap
from PySide6.QtWidgets import QWidget


def pil_to_qpixmap(image: Image.Image) -> QPixmap:
    """PIL Image nesnesini QPixmap'e dönüştürür."""
    rgb = image.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


class SnippingOverlay(QWidget):
    """Gemini ekran taratma deneyimi sunan tam ekran bölge seçim arayüzü."""

    region_captured = Signal(object)  # PIL.Image.Image
    cancelled = Signal()

    def __init__(self, full_image: Image.Image) -> None:
        super().__init__(None)
        self._full_image = full_image
        self._bg_pixmap = pil_to_qpixmap(full_image)
        self._origin: Optional[QPoint] = None
        self._current: Optional[QPoint] = None
        self._is_selecting = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.virtualGeometry())

    def start(self) -> None:
        """Katmanı tam ekran olarak açar ve klavye odağı alır."""
        self.show()
        self.raise_()
        self.activateWindow()

    def _selection_rect(self) -> QRect:
        if self._origin is None or self._current is None:
            return QRect()
        return QRect(self._origin, self._current).normalized()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        full_rect = self.rect()
        # Dondurulmuş ekran görüntüsünü çiz
        painter.drawPixmap(full_rect, self._bg_pixmap)
        # Monokrom mat karartma katmanı
        painter.fillRect(full_rect, QColor(0, 0, 0, 165))

        sel = self._selection_rect()
        if sel.width() > 2 and sel.height() > 2:
            # Seçili alanı orijinal parlaklıkta göster
            sx = sel.x() / max(1, full_rect.width())
            sy = sel.y() / max(1, full_rect.height())
            sw = sel.width() / max(1, full_rect.width())
            sh = sel.height() / max(1, full_rect.height())

            src_rect = QRect(
                int(sx * self._bg_pixmap.width()),
                int(sy * self._bg_pixmap.height()),
                max(1, int(sw * self._bg_pixmap.width())),
                max(1, int(sh * self._bg_pixmap.height())),
            )
            painter.drawPixmap(sel, self._bg_pixmap, src_rect)

            # Keskin beyaz monokrom çerçeve
            pen = QPen(QColor("#FFFFFF"))
            pen.setWidthF(1.5)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(sel)

            # Köşe L-vurguları (vizör hissi)
            corner_pen = QPen(QColor("#FFFFFF"))
            corner_pen.setWidth(3)
            painter.setPen(corner_pen)
            clen = min(14, sel.width() // 3, sel.height() // 3)
            l, t, r, b = sel.left(), sel.top(), sel.right(), sel.bottom()
            painter.drawLine(l, t, l + clen, t)
            painter.drawLine(l, t, l, t + clen)
            painter.drawLine(r - clen, t, r, t)
            painter.drawLine(r, t, r, t + clen)
            painter.drawLine(l, b - clen, l, b)
            painter.drawLine(l, b, l + clen, b)
            painter.drawLine(r - clen, b, r, b)
            painter.drawLine(r, b - clen, r, b)

            # Siyah-beyaz boyut etiketi
            dim_text = f"{sel.width()} × {sel.height()}"
            badge_y = max(14, sel.top() - 32)
            badge_rect = QRect(sel.left(), badge_y, 108, 24)
            painter.setPen(QPen(QColor("#3F3F46"), 1))
            painter.setBrush(QColor(9, 9, 11, 235))
            painter.drawRoundedRect(badge_rect, 6, 6)
            painter.setPen(QColor("#FAFAFA"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, dim_text)

        # Üst monokrom kapsül bilgilendirme çubuğu
        banner_w = min(620, full_rect.width() - 40)
        banner_x = (full_rect.width() - banner_w) // 2
        banner_rect = QRect(banner_x, 20, banner_w, 38)
        painter.setPen(QPen(QColor("#3F3F46"), 1))
        painter.setBrush(QColor(9, 9, 11, 235))
        painter.drawRoundedRect(banner_rect, 19, 19)
        painter.setPen(QColor("#FAFAFA"))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
        painter.drawText(
            banner_rect,
            Qt.AlignmentFlag.AlignCenter,
            "FactLens AI  •  Alan seçin  |  Tüm ekran: Enter  |  İptal: ESC",
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._current = self._origin
            self._is_selecting = True
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._is_selecting:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._is_selecting:
            return
        self._is_selecting = False
        self._current = event.position().toPoint()
        sel = self._selection_rect()

        if sel.width() < 12 or sel.height() < 12:
            # Çok küçük tıklama -> seçimi sıfırla
            self._origin = None
            self._current = None
            self.update()
            return

        cropped = self._crop_proportional(sel)
        self.close()
        self.region_captured.emit(cropped)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            full = self._full_image.copy()
            self.close()
            self.region_captured.emit(full)

    def _crop_proportional(self, sel: QRect) -> Image.Image:
        """Widget mantıksal koordinatlarını oransal olarak PIL görseline eşler (DPI güvenli)."""
        w = max(1, self.width())
        h = max(1, self.height())
        img_w, img_h = self._full_image.size

        left = max(0, min(img_w - 1, int((sel.x() / w) * img_w)))
        top = max(0, min(img_h - 1, int((sel.y() / h) * img_h)))
        right = max(left + 1, min(img_w, int(((sel.x() + sel.width()) / w) * img_w)))
        bottom = max(top + 1, min(img_h, int(((sel.y() + sel.height()) / h) * img_h)))
        return self._full_image.crop((left, top, right, bottom))

    def _cancel(self) -> None:
        self.close()
        self.cancelled.emit()
