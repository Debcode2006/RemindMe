"""The RemindMe logo, drawn in code: the tray, the windows, the .exe and the installer use it.

A white bell with an amber dot on a blue rounded square. Small sizes use a larger bell, which stays
readable in the tray.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SMALL = 24  # up to this size the bell is drawn larger


def _bell() -> QPainterPath:
    """The bell body on a 100 x 100 canvas."""
    path = QPainterPath(QPointF(50, 22))
    path.cubicTo(64, 22, 71, 32, 71, 45)
    path.cubicTo(71, 58, 74, 62, 79, 67)
    path.cubicTo(81, 69.5, 80, 72, 77, 72)
    path.lineTo(23, 72)
    path.cubicTo(20, 72, 19, 69.5, 21, 67)
    path.cubicTo(26, 62, 29, 58, 29, 45)
    path.cubicTo(29, 32, 36, 22, 50, 22)
    return path


def draw_icon(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 100, size / 100)
    painter.setPen(Qt.PenStyle.NoPen)

    small = size <= SMALL
    background = QLinearGradient(0, 0, 100, 100)
    background.setColorAt(0, QColor("#4f9dff"))
    background.setColorAt(1, QColor("#3b45d9"))
    painter.setBrush(background)
    margin = 0 if small else 4
    painter.drawRoundedRect(QRectF(margin, margin, 100 - 2 * margin, 100 - 2 * margin), 23, 23)

    if small:
        painter.translate(50, 50)
        painter.scale(1.2, 1.2)
        painter.translate(-50, -51)
    painter.setBrush(QColor("white"))
    painter.drawPath(_bell())
    painter.drawEllipse(QRectF(45.5, 15.5, 9, 11))  # the loop on top
    painter.drawChord(QRectF(40, 67, 20, 18), 180 * 16, 180 * 16)  # the clapper

    # The dot is ringed with the background colour, which separates it from the bell.
    painter.setPen(QPen(QColor("#4574ee"), 5))
    painter.setBrush(QColor("#ffb020"))
    radius = 14 if small else 12
    painter.drawEllipse(QPointF(70, 31), radius, radius)
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(draw_icon(size))
    return icon
