# -*- coding: utf-8 -*-
"""QGIS 适配层：图层校验、几何构建与编辑缓冲写入。"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsVectorLayer,
    QgsWkbTypes,
)

from . import config_constants as C

Point = Tuple[float, float]


def validate_layer(layer) -> Tuple[bool, str]:
    """校验图层是否满足样条绘制条件。

    Returns:
        ``(ok, reason)``；``ok`` 为真时 ``reason`` 为空字符串。
    """
    if layer is None:
        return False, C.MSG_NO_ACTIVE_LAYER
    try:
        if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
            return False, C.MSG_LAYER_NOT_VECTOR
        geom_type = layer.geometryType()
        if geom_type not in (QgsWkbTypes.LineGeometry, QgsWkbTypes.PolygonGeometry):
            return False, C.MSG_LAYER_BAD_GEOMETRY
        if not layer.isEditable():
            return False, C.MSG_LAYER_NOT_EDITABLE
        crs = layer.crs()
        if crs is None or crs.isGeographic():
            return False, C.MSG_LAYER_GEOGRAPHIC
        wkb = layer.wkbType()
        if QgsWkbTypes.hasZ(wkb) or QgsWkbTypes.hasM(wkb):
            return False, C.MSG_LAYER_HAS_ZM
    except RuntimeError:
        return False, C.MSG_LAYER_NOT_VECTOR
    return True, ""


def build_geometry(points: Sequence[Point], is_polygon: bool) -> Optional[QgsGeometry]:
    """由点列创建 QgsGeometry；点数不足或无效时返回 None。"""
    if points is None or len(points) < 2:
        return None
    qpoints = [QgsPointXY(float(p[0]), float(p[1])) for p in points]
    if is_polygon:
        if len(qpoints) >= 3 and qpoints[0] == qpoints[-1]:
            qpoints = qpoints[:-1]
        if len(qpoints) < 3:
            return None
        geom = QgsGeometry.fromPolygonXY([qpoints])
    else:
        geom = QgsGeometry.fromPolylineXY(qpoints)
    if geom is None or geom.isNull() or geom.isEmpty() or not geom.isGeosValid():
        return None
    return geom


def simplify_geometry(geom: QgsGeometry, tolerance: float) -> Optional[QgsGeometry]:
    """按距离（Douglas-Peucker）简化几何；0 容差返回原几何副本。

    简化结果为空时返回 None。是否可写入需再调用 ``is_valid_for_write``。
    """
    if geom is None or geom.isNull() or geom.isEmpty():
        return None
    try:
        tol = float(tolerance)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(tol) or tol < 0:
        return None
    if tol == 0.0:
        return QgsGeometry(geom)
    simplified = geom.simplify(tol)
    if simplified is None or simplified.isNull() or simplified.isEmpty():
        return None
    return simplified


def vertex_count(geom: Optional[QgsGeometry]) -> int:
    """返回几何顶点数（与 QGIS 简化对话框的统计口径一致）。"""
    if geom is None or geom.isNull() or geom.isEmpty():
        return 0
    try:
        const_geom = geom.constGet()
        if const_geom is not None:
            return int(const_geom.nCoordinates())
    except Exception:
        pass
    return len(geometry_to_points(geom))


def geometry_to_points(geom: Optional[QgsGeometry]) -> List[Point]:
    """提取单部件线/面的点列；面返回外环（含闭合点）。"""
    if geom is None or geom.isNull() or geom.isEmpty():
        return []
    gtype = QgsWkbTypes.geometryType(geom.wkbType())
    try:
        if gtype == QgsWkbTypes.LineGeometry:
            line = geom.asPolyline()
            if not line and geom.isMultipart():
                parts = geom.asMultiPolyline()
                line = parts[0] if parts else []
            return [(p.x(), p.y()) for p in line]
        if gtype == QgsWkbTypes.PolygonGeometry:
            polys = geom.asPolygon()
            if not polys and geom.isMultipart():
                parts = geom.asMultiPolygon()
                polys = parts[0] if parts else []
            if not polys:
                return []
            return [(p.x(), p.y()) for p in polys[0]]
    except (TypeError, RuntimeError):
        return []
    return []


def is_valid_for_write(geom: Optional[QgsGeometry], is_polygon: bool) -> bool:
    """判断简化结果是否满足写入条件（线至少 2 点；面外环至少 4 点且有效）。"""
    if geom is None or geom.isNull() or geom.isEmpty():
        return False
    try:
        if is_polygon:
            polys = geom.asPolygon()
            if not polys or len(polys[0]) < 4:
                return False
            if geom.area() <= 0:
                return False
        else:
            if len(geometry_to_points(geom)) < 2:
                return False
        return bool(geom.isGeosValid())
    except (TypeError, RuntimeError):
        return False


_PK_FIELD_NAMES = ("fid", "id", "ogc_fid", "objectid", "object_id", "pk")


def _apply_attributes(layer: QgsVectorLayer, feature: QgsFeature, attributes) -> None:
    """把子类属性覆盖到要素上；忽略主键字段与图层中不存在的字段。"""
    if not attributes:
        return
    fields = layer.fields()
    lower_map = {}
    for idx in range(fields.count()):
        lower_map.setdefault(fields.at(idx).name().lower(), idx)
    for name, value in attributes.items():
        if not name or value is None:
            continue
        text = str(name)
        if text.lower() in _PK_FIELD_NAMES:
            continue
        idx = fields.indexOf(text)
        if idx < 0:
            idx = lower_map.get(text.lower(), -1)
        if idx < 0:
            continue
        feature.setAttribute(idx, value)


def write_feature(
    layer: QgsVectorLayer, geom: QgsGeometry, attributes=None
) -> Optional[QgsFeature]:
    """在编辑缓冲中写入一个要素；失败时销毁编辑命令并返回 None。

    ``attributes`` 为可选的 ``{字段名: 值}`` 覆盖映射（用于绘制子类时自动填充属性）；
    未提供时沿用 provider 默认值。调用方必须先确保图层处于编辑模式且几何有效。
    """
    if layer is None or geom is None or not layer.isEditable():
        return None
    provider = layer.dataProvider()
    feature = QgsFeature(layer.fields())
    for idx in range(layer.fields().count()):
        field = layer.fields().at(idx)
        if field.name().lower() in _PK_FIELD_NAMES:
            continue
        default = provider.defaultValue(idx)
        if default is not None and default.isValid():
            feature.setAttribute(idx, default.value())
        else:
            feature.setAttribute(idx, QVariant())
    _apply_attributes(layer, feature, attributes)
    feature.setGeometry(geom)

    layer.beginEditCommand(C.PLUGIN_TITLE + "：写入样条要素")
    try:
        ok = layer.addFeature(feature)
    except Exception:
        ok = False
    if not ok:
        layer.destroyEditCommand()
        return None
    layer.endEditCommand()
    return feature
