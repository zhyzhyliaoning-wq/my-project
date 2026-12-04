# -*- coding: utf-8 -*-
"""Create a small ~20 km2 CGCS2000 polygon for end-to-end verification."""
import math
import os
import sys

from qgis.core import QgsApplication, QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsProject, QgsVectorFileWriter, QgsVectorLayer
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()

OUT_DIR = os.path.dirname(__file__)
OUT_PATH = os.path.join(OUT_DIR, 'zj_test_area_20km2.gpkg')


def main():
    lat = 30.0
    lon = 120.15
    meters_per_degree_lat = 111320.0
    meters_per_degree_lon = 111320.0 * math.cos(math.radians(lat))
    side_m = math.sqrt(20_000_000.0)
    half_lat = side_m / 2.0 / meters_per_degree_lat
    half_lon = side_m / 2.0 / meters_per_degree_lon

    layer = QgsVectorLayer('Polygon?crs=EPSG:4490', 'test_area', 'memory')
    provider = layer.dataProvider()
    provider.addAttributes([QgsField('mingcheng', QVariant.String)])
    layer.updateFields()
    feature = QgsFeature(layer.fields())
    feature.setGeometry(QgsGeometry.fromPolygonXY([[
        QgsPointXY(lon - half_lon, lat - half_lat),
        QgsPointXY(lon + half_lon, lat - half_lat),
        QgsPointXY(lon + half_lon, lat + half_lat),
        QgsPointXY(lon - half_lon, lat + half_lat),
        QgsPointXY(lon - half_lon, lat - half_lat),
    ]]))
    feature.setAttributes(['浙江天地图测试区'])
    provider.addFeatures([feature])

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = 'GPKG'
    options.layerName = 'test_area'
    error = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer, OUT_PATH, QgsProject.instance().transformContext(), options
    )
    ok = error[0] == QgsVectorFileWriter.NoError
    print('PASS' if ok else 'FAIL', OUT_PATH, error)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
