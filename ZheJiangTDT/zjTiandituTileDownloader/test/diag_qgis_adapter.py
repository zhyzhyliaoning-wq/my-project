# -*- coding: utf-8 -*-
"""Diagnostic: RTTI-safe layer resolution and geometry intersection."""
import sys

from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsPointXY,
)
from qgis.PyQt.QtWidgets import QApplication

from zjTiandituTileDownloader import qgis_adapter

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()

layer = QgsVectorLayer('Polygon?crs=EPSG:4490', 'area', 'memory')
project = QgsProject.instance()
project.clear()
project.addMapLayer(layer)

feature = QgsFeature(layer.fields())
feature.setGeometry(QgsGeometry.fromPolygonXY([[
    QgsPointXY(120.0, 30.0), QgsPointXY(120.1, 30.0),
    QgsPointXY(120.1, 30.1), QgsPointXY(120.0, 30.1), QgsPointXY(120.0, 30.0),
]]))
layer.dataProvider().addFeatures([feature])

checks = []
safe = qgis_adapter.safe_vector_layer(layer.id())
checks.append(('safe_layer', safe is not None and safe.id() == layer.id()))
checks.append(('intersects_true', qgis_adapter.geometry_intersects(
    feature.geometry(), (120.05, 30.05, 120.15, 30.15))))
checks.append(('intersects_false', not qgis_adapter.geometry_intersects(
    feature.geometry(), (121.0, 31.0, 121.1, 31.1))))
layer_ids = qgis_adapter.collect_polygon_layer_ids(project)
checks.append(('polygon_ids', layer.id() in layer_ids and all(isinstance(x, str) for x in layer_ids)))

layer_id = layer.id()
project.removeMapLayer(layer_id)
checks.append(('deleted_layer_none', qgis_adapter.safe_vector_layer(layer_id) is None))

for name, ok in checks:
    print('PASS' if ok else 'FAIL', name)
sys.exit(0 if all(ok for _, ok in checks) else 1)
