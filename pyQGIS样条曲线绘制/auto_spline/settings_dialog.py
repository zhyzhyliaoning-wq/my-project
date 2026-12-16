# -*- coding: utf-8 -*-
"""auto_spline 设置对话框：采样模式下拉框 + 数值输入，QSettings 持久化。"""

from qgis.PyQt.QtCore import QSettings, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QComboBox,
)

from . import config_constants as C


class SettingsDialog(QDialog):
    """采样参数模态设置对话框。

    信号 ``settings_changed()`` 在用户点击 OK/Apply 且值发生变化时发出。
    """

    settings_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(C.PLUGIN_TITLE + " - 设置")
        self._settings = QSettings()

        self._combo = QComboBox(self)
        self._combo.addItem("每节间固定段数", C.MODE_FIXED_COUNT)
        self._combo.addItem("固定弧长间距（地图单位）", C.MODE_FIXED_SPACING)

        self._spin = QDoubleSpinBox(self)
        self._spin.setDecimals(3)
        self._spin.setMinimum(C.MIN_SAMPLE_VALUE)
        self._spin.setMaximum(float(C.MAX_FIXED_COUNT))

        form = QFormLayout(self)
        form.addRow("采样模式", self._combo)
        form.addRow("采样数值", self._spin)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply,
            self,
        )
        form.addRow(self._buttons)
        self._buttons.accepted.connect(self.accept_and_save)
        self._buttons.rejected.connect(self.reject)
        self._buttons.button(QDialogButtonBox.Apply).clicked.connect(self.apply_settings)

        self.load_values()

    @staticmethod
    def get_values():
        """从 QSettings 读取 (mode, value)。"""
        settings = QSettings()
        mode = settings.value(C.SETTINGS_MODE, C.DEFAULT_MODE, type=str)
        if mode not in (C.MODE_FIXED_COUNT, C.MODE_FIXED_SPACING):
            mode = C.DEFAULT_MODE
        try:
            value = float(settings.value(C.SETTINGS_VALUE, C.DEFAULT_SAMPLE_VALUE))
        except (TypeError, ValueError):
            value = C.DEFAULT_SAMPLE_VALUE
        if not (C.MIN_SAMPLE_VALUE <= value <= C.MAX_FIXED_COUNT):
            value = C.DEFAULT_SAMPLE_VALUE
        return mode, value

    def load_values(self):
        """加载设置值到控件。"""
        mode, value = self.get_values()
        index = self._combo.findData(mode)
        self._combo.setCurrentIndex(max(0, index))
        self._spin.setValue(value)

    def apply_settings(self):
        """保存当前控件值并发射变更信号。"""
        mode = self._combo.currentData() or C.DEFAULT_MODE
        value = self._spin.value()
        self._settings.setValue(C.SETTINGS_MODE, mode)
        self._settings.setValue(C.SETTINGS_VALUE, value)
        self.settings_changed.emit()

    def accept_and_save(self):
        self.apply_settings()
        self.accept()
