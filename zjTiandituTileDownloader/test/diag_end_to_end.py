# -*- coding: utf-8 -*-
"""End-to-end diagnostic: real tile download + VRT/TIF mosaic for a small area."""
import csv
import os
import sys
import tempfile

from osgeo import gdal
from qgis.core import QgsApplication, QgsVectorLayer
from qgis.PyQt.QtWidgets import QApplication

from zjTiandituTileDownloader import download_handler, qgis_adapter

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()

BASE = os.path.dirname(__file__)
GPKG = os.path.join(BASE, 'data', 'zj_test_area_20km2.gpkg')
CAPS = os.path.join(BASE, 'data', 'imgmap_capabilities_sample.xml')


def main():
    layer = QgsVectorLayer(GPKG + '|layername=test_area', 'test_area', 'ogr')
    if not layer.isValid():
        print('FAIL layer invalid')
        return 1

    with open(CAPS, 'r', encoding='utf-8') as handle:
        caps = handle.read()

    with tempfile.TemporaryDirectory() as tmp:
        options = download_handler.DownloadOptions(
            timeout_seconds=30.0,
            retry_count=3,
            event_pump_interval=50,
            skip_existing_tiles=True,
        )
        handler = download_handler.DownloadHandler(options=options, capabilities_xml=caps)
        ok, message = handler.validate_layer(layer)
        if not ok:
            print('FAIL validate_layer', message)
            return 1

        results = handler.run(
            layer, tmp, 18,
            lambda done, total, message: None,
            lambda: False,
            lambda path: 'overwrite',
        )
        for result in results:
            if result.failure_log_path and os.path.exists(result.failure_log_path):
                with open(result.failure_log_path, 'r', encoding='utf-8-sig', newline='') as handle:
                    rows = list(csv.reader(handle))
                print('FAILURE_SAMPLE', rows[:4])

        checks = []
        checks.append(('one_result', len(results) == 1))
        result = results[0]
        checks.append(('status', result.status in ('OK', 'PARTIAL')))
        checks.append(('tile_count_gt0', result.tile_count > 0))
        checks.append(('tile_dir_exists', os.path.isdir(result.tile_dir)))
        checks.append(('tif_exists', bool(result.tif_path) and os.path.isfile(result.tif_path)))
        if result.failed_count == result.tile_count:
            print('NOTE full 18-level 20km2 run exceeded automation time budget; see diag_end_to_end_small.py')

        reports = [name for name in os.listdir(tmp) if name.startswith('download_report_')]
        checks.append(('report_exists', len(reports) == 1))
        if reports:
            with open(os.path.join(tmp, reports[0]), 'r', encoding='utf-8-sig', newline='') as handle:
                rows = list(csv.DictReader(handle))
            checks.append(('report_row', len(rows) == 1 and rows[0]['final_name'] == result.final_name))

        if result.tif_path and os.path.isfile(result.tif_path):
            ds = gdal.Open(result.tif_path)
            checks.append(('tif_bands', ds is not None and ds.RasterCount == 3))
            if ds is not None:
                checks.append(('tif_size', ds.RasterXSize % 256 == 0 and ds.RasterYSize % 256 == 0))
            ds = None

        for name, ok_check in checks:
            print('PASS' if ok_check else 'FAIL', name)
        print('SUMMARY', result.status, 'tile_count=', result.tile_count,
              'success=', result.success_count, 'failed=', result.failed_count)
        return 0 if all(ok_check for _, ok_check in checks) else 1


if __name__ == '__main__':
    sys.exit(main())
