# -*- coding: utf-8 -*-
import os
import tempfile
import unittest
from dataclasses import dataclass

from qgis.core import QgsApplication
from qgis.PyQt.QtWidgets import QApplication

from zjTiandituTileDownloader import download_handler, tile_grid

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()


@dataclass
class FakeFeature:
    fid: int
    name: str
    bbox: tuple
    geom: object = 'geom'

    def id(self):
        return self.fid

    def __getitem__(self, key):
        if key == 'mingcheng':
            return self.name
        raise KeyError(key)

    def geometry(self):
        return self.geom


class FakeLayer:
    def __init__(self, features, crs='EPSG:4490', fields=('mingcheng',), polygon=True):
        self.features = features
        self.crs_value = crs
        self.field_names = fields
        self.polygon = polygon

    def crs(self):
        class Crs:
            def authid(self_inner):
                return self.crs_value
        return Crs()

    def wkbType(self):
        from qgis.core import QgsWkbTypes
        return QgsWkbTypes.Polygon if self.polygon else QgsWkbTypes.Point

    def fields(self):
        class Fields:
            def names(self_inner):
                return list(self.field_names)
        return Fields()

    def getFeatures(self):
        for feature in self.features:
            yield feature


def fake_geometry(ok=True):
    class G:
        def isNull(self):
            return not ok

        def isEmpty(self):
            return not ok

        def isGeosValid(self):
            return ok

        def boundingBox(self):
            class B:
                def xMinimum(self_inner): return 120.0
                def yMinimum(self_inner): return 30.0
                def xMaximum(self_inner): return 120.01
                def yMaximum(self_inner): return 30.01
            return B()
    return G()


class TestDownloadHandler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(__file__), 'data', 'imgmap_capabilities_sample.xml')
        with open(path, 'r', encoding='utf-8') as handle:
            cls.matrices = tile_grid.parse_capabilities(handle.read(), 'default028mm')
        cls.matrix = cls.matrices[18]

    def make_handler(self, tmp, download_results=None, intersects=None):
        def fake_download(url, path, options, opener=None):
            result = download_results.pop(0) if download_results else download_handler.DownloadResult(True, '')
            if result.ok:
                with open(path, 'wb') as fh:
                    fh.write(b'\xff\xd8fake')
            return result

        def fake_intersects(geom, bbox):
            return True if intersects is None else intersects(geom, bbox)

        def fake_build_vrt(vrt_path, tiles, matrix, min_row, max_row, min_col, max_col):
            with open(vrt_path, 'w', encoding='utf-8') as fh:
                fh.write('VRT')
            return vrt_path

        def fake_translate(vrt_path, tif_path):
            with open(tif_path, 'wb') as fh:
                fh.write(b'TIF')
            return tif_path

        options = download_handler.DownloadOptions()
        return download_handler.DownloadHandler(
            options=options,
            capabilities_xml=self._caps_xml(),
            download_fn=fake_download,
            intersects_fn=fake_intersects,
            build_vrt_fn=fake_build_vrt,
            translate_fn=fake_translate,
        )

    def _caps_xml(self):
        path = os.path.join(os.path.dirname(__file__), 'data', 'imgmap_capabilities_sample.xml')
        with open(path, 'r', encoding='utf-8') as handle:
            return handle.read()

    def test_validate_layer_terminates_on_layer_level_errors(self):
        handler = self.make_handler('unused')
        ok, message = handler.validate_layer(FakeLayer([], crs='EPSG:4326'))
        self.assertFalse(ok)
        self.assertIn('4490', message)
        ok, message = handler.validate_layer(FakeLayer([], fields=('name',)))
        self.assertFalse(ok)
        self.assertIn('mingcheng', message)

    def test_feature_level_errors_are_skipped_and_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            features = [
                FakeFeature(1, '', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry()),
                FakeFeature(2, '有效', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry(False)),
            ]
            layer = FakeLayer(features)
            handler = self.make_handler(tmp)
            results = handler.run(layer, tmp, 18, lambda *args: None, lambda: False, lambda path: 'overwrite')
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0].status, 'SKIPPED')
            self.assertIn('mingcheng', results[0].message)
            self.assertEqual(results[1].status, 'SKIPPED')

    def test_duplicate_names_are_deduped_within_one_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            features = [
                FakeFeature(1, '测试区', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry()),
                FakeFeature(2, '测试区', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry()),
            ]
            handler = self.make_handler(tmp)
            results = handler.run(
                FakeLayer(features), tmp, 18,
                lambda *args: None, lambda: False, lambda path: 'overwrite',
            )
            self.assertEqual([r.final_name for r in results], ['测试区', '测试区_1'])

    def test_only_intersecting_tiles_are_downloaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            feature = FakeFeature(1, '测试', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry())
            calls = []

            def intersects(geom, bbox):
                calls.append(bbox)
                return bbox[1] < 30.005

            handler = self.make_handler(tmp, intersects=intersects)
            results = handler.run(
                FakeLayer([feature]), tmp, 18,
                lambda *args: None, lambda: False, lambda path: 'overwrite',
            )
            self.assertGreater(len(calls), 0)
            self.assertEqual(results[0].status, 'OK')

    def test_partial_failure_marks_partial_and_suffixes_tif(self):
        with tempfile.TemporaryDirectory() as tmp:
            feature = FakeFeature(1, '测试', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry())
            handler = self.make_handler(tmp, download_results=[download_handler.DownloadResult(False, 'HTTP 404')])
            results = handler.run(
                FakeLayer([feature]), tmp, 18,
                lambda *args: None, lambda: False, lambda path: 'overwrite',
            )
            self.assertEqual(results[0].status, 'PARTIAL')
            self.assertIn('_partial', os.path.basename(results[0].tif_path))

    def test_cancel_keeps_outputs_and_writes_partial_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            feature = FakeFeature(1, '测试', (120.0, 30.0, 120.01, 30.01), geom=fake_geometry())

            def cancel_immediately():
                return True

            handler = self.make_handler(tmp)
            results = handler.run(
                FakeLayer([feature]), tmp, 18,
                lambda *args: None, cancel_immediately, lambda path: 'overwrite',
            )
            self.assertEqual(results[0].status, 'CANCELLED')
            reports = [name for name in os.listdir(tmp) if name.startswith('download_report_')]
            self.assertEqual(len(reports), 1)


if __name__ == '__main__':
    unittest.main()
