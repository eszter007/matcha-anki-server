"""The server's card code on Anki's open collection, with Qt decoding the pictures."""
from __future__ import annotations

from aqt.qt import QColor, QImage, QImageReader, QPainter, Qt

from .matcha_anki_server.api import Api


class DeskApi(Api):
    def __init__(self, col):
        super().__init__(col.path, None, col=col)

    def _image_size(self, path: str) -> tuple[int, int]:
        reader = QImageReader(path)
        reader.setDecideFormatFromContent(True)
        size = reader.size()
        if not size.isValid():
            size = reader.read().size()
        if size.width() <= 0 or size.height() <= 0:
            raise ValueError(f"unreadable picture: {path}")
        return size.width(), size.height()

    def _gray(self, path: str, w: int, h: int) -> bytes:
        reader = QImageReader(path)
        reader.setDecideFormatFromContent(True)
        picture = reader.read()
        if picture.isNull():
            raise ValueError(f"unreadable picture: {path}")
        # Transparent parts on white.
        page = QImage(picture.size(), QImage.Format.Format_RGB32)
        page.fill(QColor("white"))
        painter = QPainter(page)
        painter.drawImage(0, 0, picture)
        painter.end()
        page = page.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        gray = page.convertToFormat(QImage.Format.Format_Grayscale8)
        bits = gray.constBits().asstring(gray.sizeInBytes())
        line = gray.bytesPerLine()
        return b"".join(bits[y * line:y * line + w] for y in range(h))
