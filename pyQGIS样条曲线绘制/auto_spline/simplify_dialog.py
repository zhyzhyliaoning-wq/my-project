# -*- coding: utf-8 -*-
"""auto_spline 简化对话框：仅按距离简化（Douglas-Peucker）。

复刻 QGIS 原生 Simplify Geometries 的布局与统计口径，界面中文化。
"""

from __future__ import annotations

import math
from typing import Optional

from qgis.PyQt.QtCore import QSettings, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QLabel,
)
from qgis.core import QgsGeometry, QgsWkbTypes

from . import config_constants as C
from . import geometry_adapter


class SimplifyDialog(QDialog):
    """绘制完成后的简化参数对话框。

    调整容差时即时计算简化几何与顶点数，并通过 ``preview_changed`` 发出
    简化结果（``None`` 表示结果不可用，应隐藏预览）。

    用法::

        dialog = SimplifyDialog(original_geom, parent)
        dialog.preview_changed.connect(on_preview)
        if dialog.exec_() == QDialog.Accepted:
            geom = dialog.result_geometry()
    """

    preview_changed = pyqtSignal(object)

    def __init__(self, original_geom: QgsGeometry, parent=None, tolerance=None):
        super().__init__(parent)
        self.setWindowTitle(C.SIMPLIFY_DIALOG_TITLE)
        self.setModal(True)
        self.setSizeGripEnabled(False)

        self._settings = QSettings()
        self._original = QgsGeometry(original_geom)
        self._is_polygon = (
            QgsWkbTypes.geometryType(original_geom.wkbType())
            == QgsWkbTypes.PolygonGeometry
        )
        self._result: Optional[QgsGeometry] = None
        self._original_count = geometry_adapter.vertex_count(self._original)

        self._method = QComboBox(self)
        self._method.addItem(C.SIMPLIFY_METHOD_LABEL, "distance")

        self._unit = QComboBox(self)
        self._unit.addItem(C.SIMPLIFY_UNIT_LABEL, "layer")

        self._spin = QDoubleSpinBox(self)
        self._spin.setDecimals(C.SIMPLIFY_TOLERANCE_DECIMALS)
        self._spin.setRange(0.0, C.SIMPLIFY_TOLERANCE_MAX)
        self._spin.setSingleStep(C.SIMPLIFY_TOLERANCE_STEP)
        self._spin.setValue(self._initial_tolerance(tolerance))
        self._spin.valueChanged.connect(self._update)

        self._info = QLabel("", self)
        self._warning = QLabel("", self)
        self._warning.setStyleSheet("color: #b00020;")
        self._warning.setWordWrap(True)
        self._warning.hide()

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self
        )
        self._buttons.button(QDialogButtonBox.Ok).setText("确定")
        self._buttons.button(QDialogButtonBox.Cancel).setText("取消")
        self._buttons.accepted.connect(self._on_accept)
        self._buttons.rejected.connect(self.reject)

        layout = QGridLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setHorizontalSpacing(8)
        layout.setVerticalSpacing(8)
        layout.addWidget(QLabel("方法", self), 0, 0)
        layout.addWidget(self._method, 0, 1)
        layout.addWidget(self._buttons, 0, 2, 1, 2)
        layout.addWidget(QLabel("容差", self), 1, 0)
        layout.addWidget(self._spin, 1, 1)
        layout.addWidget(self._unit, 1, 2)
        layout.addWidget(self._info, 2, 0, 1, 4)
        layout.addWidget(self._warning, 3, 0, 1, 4)
        layout.setColumnStretch(1, 1)

        self._update()

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def tolerance(self) -> float:
        """当前容差（图层单位）。"""
        return self._spin.value()

    def result_geometry(self) -> Optional[QgsGeometry]:
        """当前可用简化几何；不可用时为 None。"""
        return self._result

    def info_text(self) -> str:
        """统计文本（测试/诊断用）。"""
        return self._info.text()

    # ------------------------------------------------------------------
    # 内部逻辑
    # ------------------------------------------------------------------
    def _initial_tolerance(self, explicit) -> float:
        if explicit is not None:
            try:
                value = float(explicit)
            except (TypeError, ValueError):
                return C.DEFAULT_SIMPLIFY_TOLERANCE
            if math.isfinite(value) and value >= 0:
                return min(value, C.SIMPLIFY_TOLERANCE_MAX)
            return C.DEFAULT_SIMPLIFY_TOLERANCE
        try:
            value = float(
                self._settings.value(
                    C.SETTINGS_SIMPLIFY_TOLERANCE,
                    C.DEFAULT_SIMPLIFY_TOLERANCE,
                )
            )
        except (TypeError, ValueError):
            return C.DEFAULT_SIMPLIFY_TOLERANCE
        if not math.isfinite(value) or value < 0:
            return C.DEFAULT_SIMPLIFY_TOLERANCE
        return min(value, C.SIMPLIFY_TOLERANCE_MAX)

    def _update(self):
        simplified = geometry_adapter.simplify_geometry(
            self._original, self._spin.value()
        )
        valid = geometry_adapter.is_valid_for_write(simplified, self._is_polygon)
        simplified_count = geometry_adapter.vertex_count(simplified)
        percent = (
            int(round(100.0 * simplified_count / self._original_count))
            if self._original_count
            else 0
        )
        self._info.setText(
            C.SIMPLIFY_STATS_FORMAT % (self._original_count, simplified_count, percent)
        )

        ok_button = self._buttons.button(QDialogButtonBox.Ok)
        if valid:
            self._warning.hide()
            self._result = simplified
            ok_button.setEnabled(True)
            self.preview_changed.emit(simplified)
        else:
            self._result = None
            self._warning.setText(
                C.MSG_SIMPLIFY_EMPTY
                if simplified is None
                else C.MSG_SIMPLIFY_INVALID
            )
            self._warning.show()
            ok_button.setEnabled(False)
            self.preview_changed.emit(None)

    def _on_accept(self):
        if self._result is None:
            return
        try:
            self._settings.setValue(
                C.SETTINGS_SIMPLIFY_TOLERANCE, self._spin.value()
            )
        except Exception:
            pass
        self.accept()

    def reject(self):
        self.preview_changed.emit(None)
        super().reject()
