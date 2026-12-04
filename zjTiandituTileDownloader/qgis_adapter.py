# -*- coding: utf-8 -*-
"""QGIS adapter: RTTI-safe layer access and geometry intersection helpers."""
from typing import Iterable, List, Optional

from qgis.core import QgsGeometry, QgsMapLayer, QgsProject, QgsRectangle, QgsVectorLayer
from qgis.PyQt import sip

from qgis.core import QgsWkbTypes


def safe_vector_layer(layer_id):
    """Resolve a layer id to a live, valid QgsVectorLayer or None."""
    if not isinstance(layer_id, str) or not layer_id:
        return None
    try:
        layer = QgsProject.instance().mapLayer(layer_id)
    except RuntimeError:
        return None
    if layer is None or not isinstance(layer, QgsMapLayer):
        return None
    try:
        if sip.isdeleted(layer):
            return None
    except RuntimeError:
        return None
    if layer.type() != QgsMapLayer.LayerType.VectorLayer:
        return None
    if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        return None
    return layer


def iter_features(layer):
    """Yield features from a validated vector layer."""
    return layer.getFeatures()


def geometry_intersects(geom, bbox):
    """Return True when geom intersects a (west, south, east, north) bbox."""
    if geom is None or geom.isNull() or geom.isEmpty():
        return False
    rect = QgsRectangle(bbox[0], bbox[1], bbox[2], bbox[3])
    return geom.intersects(rect)


def collect_polygon_layer_ids(project=None):
    """Return ids of valid polygon layers in the project (strings only)."""
    active_project = project or QgsProject.instance()
    result: List[str] = []
    for layer in active_project.mapLayers().values():
        safe = safe_vector_layer(layer.id())
        if safe is None:
            continue
        if QgsWkbTypes.geometryType(safe.wkbType()) == QgsWkbTypes.PolygonGeometry:
            result.append(safe.id())
    return result
