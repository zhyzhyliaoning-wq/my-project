# -*- coding: utf-8 -*-
"""auto_spline 地图工具：节点采集、实时曲线预览与要素写入。"""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QDialog
from qgis.core import (
    QgsPointXY,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsMapTool, QgsRubberBand, QgsVertexMarker

from . import config_constants as C
from . import geometry_adapter
from . import spline_algorithm
from .settings_dialog import SettingsDialog
from .simplify_dialog import SimplifyDialog

Point = Tuple[float, float]


class SplineMapTool(QgsMapTool):
    """点击节点自动绘制样条的地图工具。"""

    def __init__(self, canvas, iface):
        super().__init__(canvas)
        self.canvas = canvas
        self.iface = iface
        self._nodes: List[Point] = []
        self._cursor: Optional[Point] = None
        self._is_polygon = False
        self._rubber_band = QgsRubberBand(canvas, QgsWkbTypes.LineGeometry)
        self._rubber_band.setColor(QColor(*C.PREVIEW_COLOR))
        self._rubber_band.setWidth(C.PREVIEW_WIDTH)
        self._rubber_band.setZValue(C.PREVIEW_Z_VALUE)
        self._node_band = QgsRubberBand(canvas, QgsWkbTypes.PointGeometry)
        self._node_band.setColor(QColor(*C.NODE_MARKER_COLOR))
        self._node_band.setIcon(QgsRubberBand.ICON_CIRCLE)
        self._node_band.setIconSize(C.NODE_MARKER_SIZE)
        self._node_band.setZValue(C.PREVIEW_Z_VALUE + 1)
        self._snap_marker = QgsVertexMarker(canvas)
        self._snap_marker.setColor(QColor(*C.NODE_MARKER_COLOR))
        self._snap_marker.setIconSize(C.NODE_MARKER_SIZE)
        self._snap_marker.setIconType(QgsVertexMarker.ICON_BOX)
        self._snap_marker.setPenWidth(C.NODE_MARKER_WIDTH)
        self._snap_marker.hide()
        self._simplify_band = QgsRubberBand(canvas, QgsWkbTypes.LineGeometry)
        self._simplify_band.setColor(QColor(*C.SIMPLIFY_PREVIEW_COLOR))
        self._simplify_band.setWidth(C.SIMPLIFY_PREVIEW_WIDTH)
        self._simplify_band.setLineStyle(Qt.DashLine)
        self._simplify_band.setZValue(C.PREVIEW_Z_VALUE + 2)
        self._pending_preview = False
        self._dialog_open = False
        self._subtype = None

    # ------------------------------------------------------------------
    # 状态管理
    # ------------------------------------------------------------------
    def _current_layer(self) -> Optional[QgsVectorLayer]:
        return self.canvas.currentLayer()

    def _reset_state(self):
        self._nodes = []
        self._cursor = None
        self._clear_preview()
        self._clear_simplify_preview()
        try:
            if self._snap_marker is not None:
                self._snap_marker.hide()
        except RuntimeError:
            pass

    def _clear_preview(self):
        try:
            self._rubber_band.reset(QgsWkbTypes.LineGeometry)
        except RuntimeError:
            pass
        try:
            self._node_band.reset(QgsWkbTypes.PointGeometry)
        except RuntimeError:
            pass

    def _clear_simplify_preview(self):
        try:
            self._simplify_band.reset(QgsWkbTypes.LineGeometry)
        except RuntimeError:
            pass

    def _settings(self):
        return self.iface  # 设置由主类在 refresh 时注入

    def set_is_polygon(self, is_polygon: bool):
        self._is_polygon = bool(is_polygon)
        self._clear_preview()

    def set_subtype(self, subtype):
        """注入当前选中的子类信息（dict 或 None）；None 表示按默认值写入。"""
        self._subtype = subtype if isinstance(subtype, dict) else None

    def refresh(self):
        """设置变更后重绘预览。"""
        self._update_preview()

    # ------------------------------------------------------------------
    # 画布事件
    # ------------------------------------------------------------------
    def canvasMoveEvent(self, event):
        point = self.toMapCoordinates(event.pos())
        point = self._snap(point)
        self._cursor = (point.x(), point.y())
        try:
            self._snap_marker.setCenter(point)
            self._snap_marker.show()
        except RuntimeError:
            pass
        self._schedule_preview()

    def canvasReleaseEvent(self, event):
        layer = self._current_layer()
        ok, reason = geometry_adapter.validate_layer(layer)
        if not ok:
            self._warn(reason)
            return

        if event.button() == Qt.LeftButton:
            point = self.toMapCoordinates(event.pos())
            point = self._snap(point)
            node = (point.x(), point.y())
            if not self._nodes or math.hypot(
                node[0] - self._nodes[-1][0], node[1] - self._nodes[-1][1]
            ) > C.DUPLICATE_NODE_EPS:
                self._nodes.append(node)
                self._update_preview()
            return

        if event.button() == Qt.RightButton:
            self._finish(layer)
            return

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._reset_state()
            self.canvas.refresh()
            event.ignore()
            return
        if event.key() == Qt.Key_Backspace:
            if self._nodes:
                self._nodes.pop()
            self._update_preview()
            self.canvas.refresh()
            # 按 QGIS 惯例忽略 Backspace，避免触发"删除选中要素"
            event.ignore()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # 核心操作
    # ------------------------------------------------------------------
    def _snap(self, point: QgsPointXY) -> QgsPointXY:
        try:
            result = self.canvas.snappingUtils().snapToMap(point)
            if result.isValid():
                return result.point()
        except Exception:
            pass
        return point

    def _schedule_preview(self):
        if self._pending_preview:
            return
        self._pending_preview = True
        QTimer.singleShot(0, self._do_preview)

    def _do_preview(self):
        self._pending_preview = False
        self._update_preview()

    def _update_preview(self):
        self._clear_preview()
        if not self._nodes:
            return

        # 绘制已确认节点的标记点（点 rubber band 的最后一个点 update=True 令其可见）
        for i, node in enumerate(self._nodes):
            self._node_band.addPoint(QgsPointXY(*node), i == len(self._nodes) - 1)
        self._node_band.setVisible(True)

        preview_nodes = list(self._nodes)
        if self._cursor is not None and len(preview_nodes) >= 1:
            preview_nodes.append(self._cursor)
        if len(preview_nodes) < 2:
            return
        try:
            mode, value = SettingsDialog.get_values()
            closed = self._is_polygon and len(self._nodes) >= 3
            points = spline_algorithm.interpolate_nodes(preview_nodes, mode, value, closed)
        except Exception:
            points = preview_nodes

        # 关键：最后一个点必须用 update=True，QgsRubberBand 才会显示（默认 isVisible()=False）
        for i, p in enumerate(points):
            self._rubber_band.addPoint(QgsPointXY(p[0], p[1]), i == len(points) - 1)
        self._rubber_band.setVisible(True)
        self.canvas.refresh()

    def _finish(self, layer):
        min_nodes = 3 if self._is_polygon else 2
        if len(self._nodes) < min_nodes:
            msg = C.MSG_NOT_ENOUGH_NODES_POLYGON if self._is_polygon else C.MSG_NOT_ENOUGH_NODES_LINE
            self._warn(msg)
            return
        try:
            mode, value = SettingsDialog.get_values()
            points = spline_algorithm.interpolate_nodes(
                self._nodes, mode, value, self._is_polygon
            )
        except Exception as exc:
            self._warn("样条计算失败：%s" % exc)
            return
        geom = geometry_adapter.build_geometry(points, self._is_polygon)
        if geom is None:
            self._warn(C.MSG_INVALID_GEOMETRY)
            return

        simplified = self._ask_simplify(geom)
        if simplified is None:
            # 取消简化：不写入，保留节点并恢复样条预览，等待继续编辑。
            self._update_preview()
            return
        if not geometry_adapter.is_valid_for_write(simplified, self._is_polygon):
            self._warn(C.MSG_SIMPLIFY_INVALID)
            self._update_preview()
            return
        if geometry_adapter.vertex_count(simplified) > C.MAX_TOTAL_POINTS:
            self._warn(C.MSG_SIMPLIFY_POINT_LIMIT)
            self._update_preview()
            return
        attributes = None
        if self._subtype:
            attributes = self._subtype.get("attributes") or None
        feature = geometry_adapter.write_feature(layer, simplified, attributes)
        if feature is None:
            self._warn(C.MSG_WRITE_FAILED)
            self._update_preview()
            return
        self._reset_state()
        self.canvas.refresh()

    def _ask_simplify(self, geom):
        """弹出简化对话框；接受返回简化几何，取消返回 None。

        独立成方法便于测试替换模态对话框。
        """
        if self._dialog_open:
            return None
        self._dialog_open = True
        dialog = None
        try:
            parent = None
            try:
                parent = self.iface.mainWindow()
            except Exception:
                pass
            dialog = SimplifyDialog(geom, parent)
            dialog.preview_changed.connect(self._on_simplify_preview)
            if dialog.exec_() == QDialog.Accepted:
                return dialog.result_geometry()
            return None
        finally:
            if dialog is not None:
                try:
                    dialog.preview_changed.disconnect(self._on_simplify_preview)
                except (TypeError, RuntimeError):
                    pass
                dialog.deleteLater()
            self._clear_simplify_preview()
            self._dialog_open = False

    def _on_simplify_preview(self, geom):
        self._clear_simplify_preview()
        if geom is None:
            return
        points = geometry_adapter.geometry_to_points(geom)
        if len(points) < 2:
            return
        for i, p in enumerate(points):
            self._simplify_band.addPoint(
                QgsPointXY(p[0], p[1]), i == len(points) - 1
            )
        self._simplify_band.setVisible(True)
        self.canvas.refresh()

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

    def deactivate(self):
        # 只清空/隐藏，不从 scene 移除：rubber band 一旦被 scene.removeItem()，
        # 再次 addPoint() 不会重新挂回 scene，导致第二次激活时草图不可见。
        self._reset_state()
        self._subtype = None
        self._rubber_band.hide()
        self._node_band.hide()
        self._simplify_band.hide()
        try:
            if self._snap_marker is not None:
                self._snap_marker.hide()
        except RuntimeError:
            pass
        super().deactivate()


