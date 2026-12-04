# -*- coding: utf-8 -*-
"""Main plugin class: lifecycle only, no business logic."""
import os

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QMessageBox
from qgis.core import QgsMessageLog, Qgis

from . import qgis_adapter
from .config_constants import Config
from .download_handler import DownloadHandler, DownloadOptions
from .panel_dock import DownloadPanelDock


class ZjTiandituTileDownloaderPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.action = None
        self.panel = None
        self._connections = []
        self._overwrite_choice = None

    def _connect(self, signal, slot):
        try:
            signal.connect(slot)
            self._connections.append((signal, slot))
        except (TypeError, RuntimeError):
            pass

    def _disconnect_all(self):
        for signal, slot in self._connections:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._connections.clear()

    def initGui(self):
        self._disconnect_all()
        icon_path = os.path.join(os.path.dirname(__file__), 'icon.png')
        self.action = QAction(QIcon(icon_path) if os.path.exists(icon_path) else QIcon(),
                              '浙江天地图切片下载器', self.iface.mainWindow())
        self.action.triggered.connect(self._on_action)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu('浙江天地图切片下载器', self.action)

        from qgis.core import QgsProject
        project = QgsProject.instance()
        self._connect(project.layersAdded, self._on_layers_changed)
        self._connect(project.layersRemoved, self._on_layers_changed)
        self._connect(project.cleared, self._on_project_cleared)

    def unload(self):
        self._disconnect_all()
        if self.action is not None:
            try:
                self.iface.removePluginMenu('浙江天地图切片下载器', self.action)
                self.iface.removeToolBarIcon(self.action)
            except (TypeError, RuntimeError):
                pass
            self.action = None
        if self.panel is not None:
            try:
                self.iface.removeDockWidget(self.panel)
            except (TypeError, RuntimeError):
                pass
            self.panel = None
        self._overwrite_choice = None

    def _ensure_panel(self):
        if self.panel is None:
            from qgis.PyQt.QtCore import Qt
            self.panel = DownloadPanelDock(self.iface)
            self.panel.setObjectName('ZjTiandituTileDownloaderPanel')
            self.iface.addDockWidget(Qt.RightDockWidgetArea, self.panel)
            self._connect(self.panel.run_requested, self._on_run)
            self._connect(self.panel.cancel_requested, self._on_cancel)
            self.panel.refresh_layers()
        return self.panel

    def _on_action(self):
        panel = self._ensure_panel()
        panel.show()
        panel.raise_()

    def _on_layers_changed(self, *args):
        if self.panel is not None:
            self.panel.refresh_layers()

    def _on_project_cleared(self):
        if self.panel is not None:
            self.panel.refresh_layers()

    def _on_cancel(self):
        if self.panel is not None:
            self.panel.set_progress(0, 0, '正在取消...')

    def _overwrite_decision(self, path):
        if self._overwrite_choice in ('overwrite', 'skip'):
            return self._overwrite_choice
        box = QMessageBox(self.iface.mainWindow())
        box.setWindowTitle('TIF 已存在')
        box.setText(f'文件已存在：\n{path}\n\n请选择后续同名 TIF 的处理方式。')
        overwrite = box.addButton('全部覆盖', QMessageBox.ActionRole)
        skip = box.addButton('全部跳过', QMessageBox.ActionRole)
        cancel = box.addButton('取消整批', QMessageBox.RejectRole)
        box.exec_()
        clicked = box.clickedButton()
        if clicked is overwrite:
            self._overwrite_choice = 'overwrite'
        elif clicked is skip:
            self._overwrite_choice = 'skip'
        else:
            self._overwrite_choice = 'cancel'
        return self._overwrite_choice

    def _on_run(self):
        panel = self._ensure_panel()
        layer_id = panel.selected_layer_id()
        output_root = panel.output_root()
        if not layer_id:
            QMessageBox.warning(panel, '错误', '请选择面要素图层')
            return
        if not output_root:
            QMessageBox.warning(panel, '错误', '请选择输出根目录')
            return
        layer = qgis_adapter.safe_vector_layer(layer_id)
        if layer is None:
            QMessageBox.warning(panel, '错误', '图层已失效')
            return

        handler = DownloadHandler(options=DownloadOptions(**panel.options_values()))
        ok, message = handler.validate_layer(layer)
        if not ok:
            QMessageBox.critical(panel, '图层级错误', message)
            return

        caps_path = os.path.join(os.path.dirname(__file__), 'test', 'data', 'imgmap_capabilities_sample.xml')
        try:
            with open(caps_path, 'r', encoding='utf-8') as handle:
                handler.capabilities_xml = handle.read()
        except OSError as exc:
            QMessageBox.critical(panel, '错误', f'无法读取 WMTS Capabilities：{exc}')
            return

        self._overwrite_choice = None
        panel.set_running(True)
        try:
            results = handler.run(
                layer,
                output_root,
                panel.zoom(),
                lambda done, total, message: panel.set_progress(done, total, message),
                lambda: panel.cancelled,
                self._overwrite_decision,
            )
            counts = {}
            for result in results:
                counts[result.status] = counts.get(result.status, 0) + 1
            summary = '，'.join(f'{key}:{value}' for key, value in counts.items()) or '无结果'
            panel.set_progress(len(results), len(results), f'完成：{summary}')
            QgsMessageLog.logMessage(f'批处理完成：{summary}', Config.LOG_CATEGORY, Qgis.Info)
        except Exception as exc:
            QMessageBox.critical(panel, '运行失败', str(exc))
            QgsMessageLog.logMessage(f'批处理失败：{exc}', Config.LOG_CATEGORY, Qgis.Critical)
        finally:
            panel.set_running(False)
