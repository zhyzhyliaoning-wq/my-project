# -*- coding: utf-8 -*-
"""主插件类：生命周期、工具栏按钮、菜单项、打开转换对话框。

业务在 e00_to_shp_core（纯 osgeo.ogr）；UI 与后台任务在 e00_to_shp_dialog。
"""

import os

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .config_constants import MENU_NAME, PLUGIN_NAME
from .e00_to_shp_dialog import E00ToShpDialog


class E00ToShpPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self._dialog = None
        self._connections = []  # [(signal, slot)]

    # ── 连接登记：所有连接走这里，unload 才能完整断开 ──
    def _connect(self, signal, slot):
        for existing_signal, existing_slot in self._connections:
            if existing_signal is signal and existing_slot == slot:
                return
        try:
            signal.connect(slot)
            self._connections.append((signal, slot))
        except (TypeError, RuntimeError):
            pass

    def _disconnect_all(self):
        for signal, slot in list(self._connections):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._connections.clear()

    # ── 生命周期 ──
    def initGui(self):
        # 幂等：Plugin Reloader 会重复调用 initGui，先断再建
        self._disconnect_all()
        self._remove_action()

        icon_path = os.path.join(os.path.dirname(__file__), "icon.png")
        self.action = QAction(QIcon(icon_path), PLUGIN_NAME, self.iface.mainWindow())
        self.action.setToolTip("将 ArcInfo E00 交换文件转换为 Shapefile")
        self._connect(self.action.triggered, self._on_action_triggered)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(MENU_NAME, self.action)

    def _remove_action(self):
        if self.action is None:
            return
        try:
            self.iface.removePluginMenu(MENU_NAME, self.action)
        except (TypeError, RuntimeError):
            pass
        try:
            self.iface.removeToolBarIcon(self.action)
        except (TypeError, RuntimeError):
            pass
        self.action = None

    def unload(self):
        self._disconnect_all()
        self._remove_action()
        dialog = self._dialog
        self._dialog = None
        if dialog is not None:
            try:
                dialog.close()
            except (TypeError, RuntimeError):
                pass

    # ── 槽：只做异常兜底，业务放 _do_* ──
    def _on_action_triggered(self, *args):
        try:
            self._do_open_dialog()
        except RuntimeError:
            pass

    def _do_open_dialog(self):
        dialog = self._dialog
        if dialog is not None:
            try:
                if dialog.isVisible():
                    dialog.raise_()
                    dialog.activateWindow()
                    return
            except RuntimeError:
                self._dialog = None
        dialog = E00ToShpDialog(self.iface, self.iface.mainWindow())
        self._dialog = dialog
        try:
            dialog.exec_()
        finally:
            self._dialog = None
