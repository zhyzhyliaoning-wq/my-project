# -*- coding: utf-8 -*-
"""UI panel for the Zhejiang Tianditu tile downloader."""
import os

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from qgis.core import QgsMessageLog

from . import qgis_adapter
from .config_constants import Config


class DownloadPanel(QWidget):
    run_requested = pyqtSignal()
    cancel_requested = pyqtSignal()

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self._syncing = False
        self.cancelled = False
        self.layer_combo = QComboBox()
        self.output_edit = QLineEdit()
        self.zoom_spin = QSpinBox()
        self.referer_edit = QLineEdit()
        self.ua_edit = QLineEdit()
        self.timeout_spin = QDoubleSpinBox()
        self.retry_spin = QSpinBox()
        self.event_spin = QSpinBox()
        self.skip_existing_check = QCheckBox()
        self.progress = QProgressBar()
        self.status_label = QLabel()
        self.run_button = QPushButton()
        self.cancel_button = QPushButton()
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        self.layer_combo = QComboBox()
        layout.addWidget(QLabel('面要素图层（含 mingcheng 字段）'))
        layout.addWidget(self.layer_combo)

        output_row = QHBoxLayout()
        browse = QPushButton('选择输出目录')
        browse.clicked.connect(self._on_browse_output)
        output_row.addWidget(self.output_edit)
        output_row.addWidget(browse)
        layout.addLayout(output_row)

        self.zoom_spin.setRange(0, 20)
        self.zoom_spin.setValue(Config.DEFAULT_ZOOM)
        layout.addWidget(QLabel('切片层级（矩阵集固定 default028mm）'))
        layout.addWidget(self.zoom_spin)

        advanced = QGroupBox('高级设置')
        adv_layout = QVBoxLayout(advanced)
        self.referer_edit.setText(Config.DEFAULT_REFERER)
        self.ua_edit.setText(Config.DEFAULT_USER_AGENT)
        self.timeout_spin.setRange(1.0, 120.0)
        self.timeout_spin.setValue(Config.DEFAULT_TIMEOUT_SECONDS)
        self.retry_spin.setRange(1, 20)
        self.retry_spin.setValue(Config.DEFAULT_RETRY_COUNT)
        self.event_spin.setRange(1, 10000)
        self.event_spin.setValue(Config.DEFAULT_EVENT_PUMP_INTERVAL)
        self.skip_existing_check.setText('已有切片则跳过')
        self.skip_existing_check.setChecked(Config.DEFAULT_SKIP_EXISTING_TILES)
        for label, widget in [
            ('Referer', self.referer_edit),
            ('User-Agent', self.ua_edit),
            ('超时（秒）', self.timeout_spin),
            ('尝试次数', self.retry_spin),
            ('事件泵间隔（片）', self.event_spin),
        ]:
            adv_layout.addWidget(QLabel(label))
            adv_layout.addWidget(widget)
        adv_layout.addWidget(self.skip_existing_check)
        layout.addWidget(advanced)

        buttons = QHBoxLayout()
        self.run_button.setText('开始下载')
        self.cancel_button.setText('取消')
        self.cancel_button.setEnabled(False)
        self.run_button.clicked.connect(self._on_run)
        self.cancel_button.clicked.connect(self._on_cancel)
        buttons.addWidget(self.run_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)

        layout.addWidget(self.progress)
        self.status_label.setText('就绪')
        layout.addWidget(self.status_label)

    def refresh_layers(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            current = self.layer_combo.currentData()
            self.layer_combo.clear()
            for layer_id in qgis_adapter.collect_polygon_layer_ids():
                layer = qgis_adapter.safe_vector_layer(layer_id)
                if layer is None or 'mingcheng' not in layer.fields().names():
                    continue
                self.layer_combo.addItem(layer.name(), layer.id())
            if current:
                index = self.layer_combo.findData(current)
                if index >= 0:
                    self.layer_combo.setCurrentIndex(index)
        finally:
            self._syncing = False

    def selected_layer_id(self):
        return self.layer_combo.currentData()

    def output_root(self):
        return self.output_edit.text().strip()

    def zoom(self):
        return int(self.zoom_spin.value())

    def options_values(self):
        return {
            'referer': self.referer_edit.text().strip(),
            'user_agent': self.ua_edit.text().strip(),
            'timeout_seconds': float(self.timeout_spin.value()),
            'retry_count': int(self.retry_spin.value()),
            'event_pump_interval': int(self.event_spin.value()),
            'skip_existing_tiles': self.skip_existing_check.isChecked(),
        }

    def set_running(self, running):
        self.cancelled = False
        self.run_button.setEnabled(not running)
        self.cancel_button.setEnabled(running)
        if not running:
            self.progress.setValue(0)

    def set_progress(self, done, total, message=''):
        if total > 0:
            self.progress.setMaximum(total)
            self.progress.setValue(done)
        if message:
            self.status_label.setText(message)
            QgsMessageLog.logMessage(message, Config.LOG_CATEGORY)

    def _on_browse_output(self):
        path = QFileDialog.getExistingDirectory(self, '选择输出根目录', self.output_edit.text())
        if path:
            self.output_edit.setText(path)

    def _on_run(self):
        self.run_requested.emit()

    def _on_cancel(self):
        self.cancelled = True
        self.cancel_requested.emit()
