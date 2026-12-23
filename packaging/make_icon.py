"""Writes the logo files the build needs: a multi-size .ico and the installer's corner image."""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from remindme.ui.icon import SIZES, draw_icon  # noqa: E402


def write_icon(path: Path) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - must stay alive
    images = []
    for size in SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        draw_icon(size).save(buffer, "PNG")
        images.append(bytes(buffer.data()))
    offset = 6 + 16 * len(images)
    header = struct.pack("<HHH", 0, 1, len(images))
    for size, image in zip(SIZES, images, strict=True):
        side = size % 256  # 256 is stored as 0
        header += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    path.write_bytes(header + b"".join(images))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    write_icon(folder / "remindme.ico")
    draw_icon(128).save(str(folder / "remindme.png"))
