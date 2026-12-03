"""Render an SVG to a 1024px PNG with Qt (used by install.sh to make the macOS app icon).

    .venv/bin/python scripts/render_icon.py icon.svg out.png
"""
import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import Qt                    # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer            # noqa: E402

app = QGuiApplication([])
img = QImage(1024, 1024, QImage.Format_ARGB32)
img.fill(Qt.transparent)
painter = QPainter(img)
QSvgRenderer(sys.argv[1]).render(painter)
painter.end()
sys.exit(0 if img.save(sys.argv[2]) else 1)
