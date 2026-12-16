# -*- coding: utf-8 -*-
"""auto_spline 主插件类：生命周期、工具栏与调度。"""

from __future__ import annotations

from qgis.PyQt.QtWidgets import QAction
from qgis.core import QgsWkbTypes

from . import config_constants as C
from . import geometry_adapter
from . import subtype_resolver
from .settings_dialog import SettingsDialog
from .spline_map_tool import SplineMapTool


class AutoSplinePlugin:
    """自动样条绘制插件主类。

    只负责：initGui/unload、工具栏 action、设置对话框与地图工具的生命周期、
    信号连接与断开。不写几何算法、不直接写图层。
    """

    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self._action = None
        self._settings_action = None
        self._tool = None
        self._dialog = None
        self._previous_tool = None
        self._active_tool_key = None
        self._connected = False

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def initGui(self):
        """注册工具栏按钮与设置入口（幂等）。"""
        if self._action is not None:
            return
        icon_path = C.PLUGIN_NAME  # 由 QGIS 通过 metadata icon 处理；按钮用文字即可
        self._action = QAction(C.PLUGIN_TITLE, self.iface.mainWindow())
        self._action.setCheckable(True)
        self._action.setObjectName("autoSplineDrawAction")
        self._action.triggered.connect(self._on_draw_toggled)
        self.iface.addToolBarIcon(self._action)

        self._settings_action = QAction(C.PLUGIN_TITLE + " 设置", self.iface.mainWindow())
        self._settings_action.setObjectName("autoSplineSettingsAction")
        self._settings_action.triggered.connect(self._on_open_settings)
        self.iface.addPluginToVectorMenu(C.PLUGIN_TITLE, self._settings_action)

        self._connect()

    def unload(self):
        """移除 action、断开信号、销毁工具与对话框。"""
        self._active_tool_key = None
        self._disconnect()
        try:
            self.iface.removeToolBarIcon(self._action)
        except Exception:
            pass
        try:
            self.iface.removePluginVectorMenu(C.PLUGIN_TITLE, self._settings_action)
        except Exception:
            pass
        if self._tool is not None:
            try:
                if self._previous_tool is not None and self.canvas.mapTool() == self._tool:
                    self.canvas.setMapTool(self._previous_tool)
            except (TypeError, RuntimeError):
                pass
            try:
                self._tool.deactivate()
            except RuntimeError:
                pass
        self._action = None
        self._settings_action = None
        self._tool = None
        self._dialog = None

    def _connect(self):
        if self._connected:
            return
        try:
            self.canvas.mapToolSet.connect(self._on_map_tool_set)
            self._connected = True
        except (TypeError, RuntimeError):
            pass

    def _disconnect(self):
        if not self._connected:
            return
        try:
            self.canvas.mapToolSet.disconnect(self._on_map_tool_set)
        except (TypeError, RuntimeError):
            pass
        self._connected = False

    # ------------------------------------------------------------------
    # 槽函数
    # ------------------------------------------------------------------
    def _on_draw_toggled(self, checked):
        self._do_toggle_draw(checked)

    def _do_toggle_draw(self, checked):
        if checked:
            layer = self.iface.activeLayer()
            ok, reason = geometry_adapter.validate_layer(layer)
            if not ok:
                self._warn(reason)
                self._action.setChecked(False)
                return
            is_polygon = layer.geometryType() == QgsWkbTypes.PolygonGeometry
            subtype = subtype_resolver.resolve_selected_subtype(self.iface, layer)
            # 只记录第一次激活前的工具；重复激活时不能被自己的工具覆盖，
            # 否则"恢复上一工具"会变成恢复自己（no-op）。
            current = self.canvas.mapTool()
            if self._previous_tool is None or current is not self._tool:
                if current is not self._tool:
                    self._previous_tool = current
            if self._tool is None:
                self._tool = SplineMapTool(self.canvas, self.iface)
            self._tool.set_is_polygon(is_polygon)
            self._tool.set_subtype(subtype)
            if subtype is not None:
                attrs = subtype.get("attributes") or {}
                if attrs:
                    self._info_subtype(subtype)
                else:
                    self._warn(C.MSG_SUBTYPE_UNRESOLVED)
            self._active_tool_key = "draw"
            self.canvas.setMapTool(self._tool)
        else:
            self._active_tool_key = None
            self._restore_previous_tool()

    def _on_map_tool_set(self, new_tool, old_tool):
        """当 QGIS 切换到别的工具时，取消按钮勾选。"""
        if self._active_tool_key is None:
            return
        if new_tool is not self._tool:
            self._active_tool_key = None
            try:
                self._action.setChecked(False)
            except RuntimeError:
                pass

    def _on_open_settings(self):
        if self._dialog is None:
            self._dialog = SettingsDialog(self.iface.mainWindow())
            self._dialog.settings_changed.connect(self._on_settings_changed)
        self._dialog.show()
        self._dialog.raise_()

    def _on_settings_changed(self):
        if self._tool is not None:
            try:
                self._tool.refresh()
            except RuntimeError:
                pass

    def _restore_previous_tool(self):
        try:
            if self._previous_tool is not None and self.canvas.mapTool() == self._tool:
                self.canvas.setMapTool(self._previous_tool)
        except (TypeError, RuntimeError):
            pass

    def _info_subtype(self, subtype):
        """在消息栏提示当前绘制的子类及自动填充的属性。"""
        label = subtype.get("label") or C.MSG_SUBTYPE_NO_LABEL
        attrs = subtype.get("attributes") or {}
        pairs = "，".join("%s=%s" % (k, v) for k, v in attrs.items())
        message = C.MSG_SUBTYPE_INFO_FORMAT % (label, pairs)
        try:
            from qgis.core import Qgis
            level = Qgis.Info
        except Exception:
            level = 0
        try:
            self.iface.messageBar().pushMessage(C.PLUGIN_TITLE, message, level, 5)
        except Exception:
            pass
        try:
            from qgis.core import QgsMessageLog
            QgsMessageLog.logMessage(message, C.PLUGIN_NAME)
        except Exception:
            pass

    def _warn(self, message):
        try:
            self.iface.messageBar().pushWarning(C.PLUGIN_TITLE, message)
        except Exception:
            pass
        try:
            from qgis.core import QgsMessageLog
            QgsMessageLog.logMessage(message, C.PLUGIN_NAME)
        except Exception:
            pass
