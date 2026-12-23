"""The application icon, drawn in code: the tray, the windows and the .exe all use it."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

SIZES = (16, 20, 24, 32, 48, 64, 256)


def draw_icon(size: int) -> QPixmap:
    """A white clock face with blue hands on a blue disc."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 32, size / 32)
    blue = QColor("#2d7ff9")
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(blue)
    painter.drawEllipse(QRectF(1, 1, 30, 30))
    painter.setBrush(QColor("white"))
    painter.drawEllipse(QRectF(5.5, 5.5, 21, 21))
    painter.setPen(QPen(blue, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(QPointF(16, 16), QPointF(16, 9.5))
    painter.drawLine(QPointF(16, 16), QPointF(20.5, 18.5))
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(draw_icon(size))
    return icon
