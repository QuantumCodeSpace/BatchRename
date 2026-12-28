from pathlib import Path

from PIL import Image
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

base = Path(__file__).parent / "assets"
im = QImage(512, 512, QImage.Format.Format_ARGB32_Premultiplied)
im.fill(0)
p = QPainter(im)
QSvgRenderer(str(base / "mark.svg")).render(p)
p.end()
im.save(str(base / "mark.png"))
Image.open(base / "mark.png").save(
    base / "BatchRename.ico",
    sizes=[(x, x) for x in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)],
)
