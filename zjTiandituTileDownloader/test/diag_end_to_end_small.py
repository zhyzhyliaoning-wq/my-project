# -*- coding: utf-8 -*-
"""Quick end-to-end smoke test over a tiny area to stay within tool timeouts."""
import csv
import os
import sys
import tempfile

from osgeo import gdal
from qgis.core import QgsApplication, QgsFeature, QgsField, QgsGeometry, QgsPointXY, QgsVectorLayer
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtWidgets import QApplication

from zjTiandituTileDownloader import download_handler

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()

BASE = os.path.dirname(__file__)
CAPS = os.path.join(BASE, 'data', 'imgmap_capabilities_sample.xml')


def main():
    layer = QgsVectorLayer('Polygon?crs=EPSG:4490&field=mingcheng:string', 'tiny', 'memory')
    provider = layer.dataProvider()
    feature = QgsFeature(layer.fields())
    feature.setGeometry(QgsGeometry.fromPolygonXY([[
        QgsPointXY(120.15, 30.0), QgsPointXY(120.153, 30.0),
        QgsPointXY(120.153, 30.003), QgsPointXY(120.15, 30.003),
        QgsPointXY(120.15, 30.0),
    ]]))
    feature.setAttributes(['冒烟测试区'])
    provider.addFeatures([feature])

    with open(CAPS, 'r', encoding='utf-8') as handle:
        caps = handle.read()
    with tempfile.TemporaryDirectory() as tmp:
        handler = download_handler.DownloadHandler(
            options=download_handler.DownloadOptions(timeout_seconds=20.0, retry_count=2, event_pump_interval=20),
            capabilities_xml=caps,
        )
        results = handler.run(
            layer, tmp, 18, lambda *args: None, lambda: False, lambda path: 'overwrite'
        )
        result = results[0]
        checks = [
            ('status', result.status in ('OK', 'PARTIAL')),
            ('tiles', result.tile_count > 0),
            ('tif', bool(result.tif_path) and os.path.isfile(result.tif_path)),
        ]
        if result.tif_path and os.path.isfile(result.tif_path):
            ds = gdal.Open(result.tif_path)
            checks.append(('bands', ds is not None and ds.RasterCount == 3))
            ds = None
        reports = [name for name in os.listdir(tmp) if name.startswith('download_report_')]
        checks.append(('report', len(reports) == 1))
        for name, ok in checks:
            print('PASS' if ok else 'FAIL', name)
        print('SUMMARY', result.status, result.tile_count, result.success_count, result.failed_count)
        return 0 if all(ok for _, ok in checks) else 1


if __name__ == '__main__':
    sys.exit(main())
