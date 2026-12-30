# -*- coding: utf-8 -*-
"""程序化生成 icon.png（64x64）：蓝底 "E00 → SHP" 示意。

注意：不能用 QT_QPA_PLATFORM=offscreen —— QGIS 的 Qt offscreen 插件找不到字体目录，
文字会画不出来。请在 Windows 桌面会话里运行（默认 windows 平台插件）。

运行（QGIS 自带 Python）：
    "C:/Program Files/QGIS 3.40.14/bin/python-qgis-ltr.bat" generate_icons.py
"""

import os
import sys

from qgis.PyQt.QtCore import QPointF, QRectF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPolygonF  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication  # noqa: E402


def build_icon(out_path: str) -> None:
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    img = QImage(64, 64, QImage.Format_ARGB32)
    img.fill(Qt.transparent)

    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing)

    # 背景圆角矩形
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(QColor(25, 118, 210)))
    painter.drawRoundedRect(QRectF(2, 2, 60, 60), 10, 10)

    # 文字 E00 / SHP
    painter.setPen(QPen(QColor(255, 255, 255)))
    font = QFont("Arial", 11, QFont.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(4, 4, 56, 20), Qt.AlignCenter, "E00")
    painter.drawText(QRectF(4, 42, 56, 20), Qt.AlignCenter, "SHP")

    # 中间向下箭头
    painter.setPen(QPen(QColor(255, 235, 59), 3))
    painter.drawLine(QPointF(32, 25), QPointF(32, 35))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QBrush(QColor(255, 235, 59)))
    painter.drawPolygon(
        QPolygonF([QPointF(25, 34), QPointF(39, 34), QPointF(32, 42)])
    )

    painter.end()
    img.save(out_path)


def main() -> int:
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
    build_icon(out_path)
    print("saved:", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
