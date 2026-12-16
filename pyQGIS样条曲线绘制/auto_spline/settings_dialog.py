# -*- coding: utf-8 -*-
"""auto_spline 设置对话框：采样模式下拉框 + 数值输入，QSettings 持久化。

三种采样模式：
- 自适应（拐弯加密，默认）：向心 Catmull-Rom 插值型样条（严格过全部点击节点）+ 分弧段弦高容差 tolerance 自适应重采样；
- 每节间固定段数：向心 Catmull-Rom；
- 固定弧长间距（地图单位）：向心 Catmull-Rom。
"""

from qgis.PyQt.QtCore import QSettings, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QComboBox,
    QLabel,
)

from . import config_constants as C

_MODES = (C.MODE_ADAPTIVE, C.MODE_FIXED_COUNT, C.MODE_FIXED_SPACING)


def _read_float(settings, key, default):
    """从 QSettings 读取浮点数；缺失/非法时返回默认值。"""
    try:
        return float(settings.value(key, default))
    except (TypeError, ValueError):
        return default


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
        self._combo.addItem(C.MODE_ADAPTIVE_LABEL, C.MODE_ADAPTIVE)
        self._combo.addItem("每节间固定段数", C.MODE_FIXED_COUNT)
        self._combo.addItem("固定弧长间距（地图单位）", C.MODE_FIXED_SPACING)

        self._spin = QDoubleSpinBox(self)
        self._value_label = QLabel(C.SAMPLE_VALUE_LABEL, self)

        form = QFormLayout(self)
        form.addRow("采样模式", self._combo)
        form.addRow(self._value_label, self._spin)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply,
            self,
        )
        form.addRow(self._buttons)
        self._buttons.accepted.connect(self.accept_and_save)
        self._buttons.rejected.connect(self.reject)
        self._buttons.button(QDialogButtonBox.Apply).clicked.connect(self.apply_settings)

        self._values = {
            C.MODE_ADAPTIVE: C.DEFAULT_ADAPTIVE_TOLERANCE,
            C.MODE_FIXED_COUNT: C.DEFAULT_SAMPLE_VALUE,
            C.MODE_FIXED_SPACING: C.DEFAULT_SAMPLE_VALUE,
        }
        self._current_mode = None
        self._combo.currentIndexChanged.connect(self._on_mode_changed)
        self.load_values()

    @staticmethod
    def get_values():
        """从 QSettings 读取 (mode, value)。"""
        settings = QSettings()
        mode = settings.value(C.SETTINGS_MODE, C.DEFAULT_MODE, type=str)
        if mode not in _MODES:
            # 非法模式：回退到默认自适应模式与默认容差
            return C.DEFAULT_MODE, C.DEFAULT_ADAPTIVE_TOLERANCE
        if mode == C.MODE_ADAPTIVE:
            value = _read_float(
                settings, C.SETTINGS_VALUE, C.DEFAULT_ADAPTIVE_TOLERANCE
            )
            if not (
                C.MIN_ADAPTIVE_TOLERANCE <= value <= C.MAX_ADAPTIVE_TOLERANCE
            ):
                value = C.DEFAULT_ADAPTIVE_TOLERANCE
            return mode, value
        value = _read_float(settings, C.SETTINGS_VALUE, C.DEFAULT_SAMPLE_VALUE)
        if not (C.MIN_SAMPLE_VALUE <= value <= C.MAX_FIXED_COUNT):
            value = C.DEFAULT_SAMPLE_VALUE
        return mode, value

    def load_values(self):
        """加载设置值到控件。"""
        mode, value = self.get_values()
        self._values = {
            C.MODE_ADAPTIVE: C.DEFAULT_ADAPTIVE_TOLERANCE,
            C.MODE_FIXED_COUNT: C.DEFAULT_SAMPLE_VALUE,
            C.MODE_FIXED_SPACING: C.DEFAULT_SAMPLE_VALUE,
        }
        self._values[mode] = value
        self._current_mode = mode
        self._combo.blockSignals(True)
        index = self._combo.findData(mode)
        self._combo.setCurrentIndex(max(0, index))
        self._combo.blockSignals(False)
        self._configure_spin(mode)
        self._spin.setValue(value)

    def _configure_spin(self, mode):
        """按当前模式配置数值控件的范围、小数位与标签。"""
        if mode == C.MODE_ADAPTIVE:
            self._value_label.setText(C.ADAPTIVE_TOLERANCE_LABEL)
            self._spin.setDecimals(C.ADAPTIVE_TOLERANCE_DECIMALS)
            self._spin.setRange(
                C.MIN_ADAPTIVE_TOLERANCE, C.MAX_ADAPTIVE_TOLERANCE
            )
            self._spin.setSingleStep(C.ADAPTIVE_TOLERANCE_STEP)
        else:
            self._value_label.setText(C.SAMPLE_VALUE_LABEL)
            self._spin.setDecimals(3)
            self._spin.setRange(C.MIN_SAMPLE_VALUE, float(C.MAX_FIXED_COUNT))
            self._spin.setSingleStep(1.0)

    def _on_mode_changed(self, index):
        """切换采样模式：记住旧模式数值，按新模式重设控件并恢复其数值。"""
        new_mode = self._combo.itemData(index) or C.DEFAULT_MODE
        if self._current_mode is not None:
            self._values[self._current_mode] = self._spin.value()
        self._current_mode = new_mode
        self._configure_spin(new_mode)
        self._spin.setValue(self._values.get(new_mode, C.DEFAULT_SAMPLE_VALUE))

    def apply_settings(self):
        """保存当前控件值并发射变更信号。"""
        mode = self._combo.currentData() or C.DEFAULT_MODE
        value = self._spin.value()
        self._settings.setValue(C.SETTINGS_MODE, mode)
        self._settings.setValue(C.SETTINGS_VALUE, value)
        self._values[mode] = value
        self.settings_changed.emit()

    def accept_and_save(self):
        self.apply_settings()
        self.accept()
