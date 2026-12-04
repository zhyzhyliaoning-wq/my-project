# -*- coding: utf-8 -*-
"""Batch orchestration for downloading and mosaicking tiles per feature."""
import csv
import datetime
import os
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from qgis.core import Qgis, QgsMessageLog
from qgis.PyQt.QtWidgets import QApplication

from . import gdal_mosaic, network_downloader, tile_grid, utils
from .config_constants import Config


@dataclass
class DownloadOptions:
    referer: str = Config.DEFAULT_REFERER
    user_agent: str = Config.DEFAULT_USER_AGENT
    timeout_seconds: float = Config.DEFAULT_TIMEOUT_SECONDS
    retry_count: int = Config.DEFAULT_RETRY_COUNT
    event_pump_interval: int = Config.DEFAULT_EVENT_PUMP_INTERVAL
    skip_existing_tiles: bool = Config.DEFAULT_SKIP_EXISTING_TILES


@dataclass
class DownloadResult:
    ok: bool
    reason: str = ''


@dataclass
class FeatureResult:
    fid: int
    original_name: str
    final_name: str
    tile_count: int
    success_count: int
    failed_count: int
    tif_path: str
    tile_dir: str
    failure_log_path: str
    status: str
    message: str = ''


class DownloadHandler:
    """Run a batch job without touching UI widgets."""

    def __init__(
        self,
        options=None,
        capabilities_xml='',
        download_fn=None,
        intersects_fn=None,
        build_vrt_fn=None,
        translate_fn=None,
    ):
        self.options = options or DownloadOptions()
        self.capabilities_xml = capabilities_xml
        self._download_fn = download_fn or network_downloader.download_tile
        self._intersects_fn = intersects_fn
        self._build_vrt_fn = build_vrt_fn or gdal_mosaic.build_vrt
        self._translate_fn = translate_fn or gdal_mosaic.translate_to_geotiff
        self._cancelled = False

    def validate_layer(self, layer):
        """Return (ok, message) for layer-level validation."""
        try:
            geometry_type = layer.wkbType()
        except Exception:
            geometry_type = None
        from qgis.core import QgsWkbTypes
        if geometry_type is None or QgsWkbTypes.geometryType(geometry_type) != QgsWkbTypes.PolygonGeometry:
            return False, '输入图层必须是面图层'
        try:
            crs = layer.crs().authid()
        except Exception:
            crs = ''
        if crs.upper() != 'EPSG:4490':
            return False, '输入图层坐标系必须为 EPSG:4490'
        if 'mingcheng' not in layer.fields().names():
            return False, '输入图层缺少 mingcheng 字段'
        return True, ''

    def run(self, layer, output_root, zoom, progress_callback, cancel_check, overwrite_decision):
        """Process all features and return one FeatureResult per feature."""
        if not os.path.isdir(output_root):
            os.makedirs(output_root, exist_ok=True)
        test_file = os.path.join(output_root, '.write_test')
        with open(test_file, 'w', encoding='utf-8') as handle:
            handle.write('ok')
        os.remove(test_file)

        matrices = tile_grid.parse_capabilities(self.capabilities_xml, Config.TILE_MATRIX_SET)
        matrix = matrices[int(zoom)]
        features = list(layer.getFeatures())
        raw_names = [self._feature_name(feature) for feature in features]
        final_names = [
            name if name else ''
            for name in utils.dedupe_names([name or f'unnamed_{i}' for i, name in enumerate(raw_names)])
        ]
        for i, raw in enumerate(raw_names):
            if not raw:
                final_names[i] = ''

        results = []
        overwrite_choice = None
        for feature, final_name in zip(features, final_names):
            if cancel_check():
                results.append(FeatureResult(
                    int(feature.id()), raw_names[len(results)], final_name,
                    0, 0, 0, '', '', '', 'CANCELLED', '用户取消',
                ))
                break
            result = self._process_feature(
                feature, final_name, matrix, int(zoom), output_root,
                overwrite_choice, overwrite_decision,
            )
            if result.status == 'OVERWRITE_SKIPPED':
                overwrite_choice = 'skip'
                result.status = 'SKIPPED'
            elif overwrite_choice is None:
                overwrite_choice = 'overwrite'
            results.append(result)
            progress_callback(len(results), len(features), result.status)

        self._write_report(output_root, results)
        return results

    def _feature_name(self, feature):
        try:
            raw = feature['mingcheng']
        except Exception:
            raw = ''
        if raw is None or not str(raw).strip():
            return ''
        return utils.sanitize_name(raw, f'feature_{feature.id()}')

    def _feature_geometry(self, feature):
        geom = feature.geometry()
        if geom is None or geom.isNull() or geom.isEmpty() or not geom.isGeosValid():
            return None
        return geom

    def _bbox(self, geom):
        box = geom.boundingBox()
        return box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()

    def _process_feature(self, feature, final_name, matrix, zoom, output_root, overwrite_choice, overwrite_decision):
        fid = int(feature.id())
        original_name = self._feature_name(feature)
        geom = self._feature_geometry(feature)
        if not original_name:
            return FeatureResult(fid, '', final_name, 0, 0, 0, '', '', '', 'SKIPPED', 'mingcheng 为空')
        if geom is None:
            return FeatureResult(fid, original_name, final_name, 0, 0, 0, '', '', '', 'SKIPPED', '几何无效')

        bbox = self._bbox(geom)
        min_row, max_row, min_col, max_col = tile_grid.candidate_range(matrix, bbox)
        tile_dir = os.path.join(output_root, final_name)
        os.makedirs(tile_dir, exist_ok=True)

        tiles = {}
        failures = []
        tile_refs = []
        for row in range(min_row, max_row + 1):
            for col in range(min_col, max_col + 1):
                tile_bbox = tile_grid.tile_bbox(matrix, row, col)
                intersects = self._intersects_fn(geom, tile_bbox) if self._intersects_fn else True
                if not intersects:
                    continue
                tile_refs.append(tile_grid.TileRef(row, col, *tile_bbox))

        for index, ref in enumerate(tile_refs, start=1):
            if self._is_cancelled():
                break
            path = os.path.join(tile_dir, f'{zoom}_{ref.row}_{ref.col}.jpg')
            if self.options.skip_existing_tiles and os.path.isfile(path) and os.path.getsize(path) > 0:
                tiles[(ref.row, ref.col)] = path
                continue
            url = tile_grid.build_tile_url(zoom, ref.row, ref.col)
            result = self._download_fn(url, path, self.options)
            if result.ok:
                tiles[(ref.row, ref.col)] = path
            else:
                failures.append((ref.row, ref.col, result.reason))
            if self.options.event_pump_interval and index % self.options.event_pump_interval == 0:
                QApplication.processEvents()

        tif_name = final_name + ('_partial' if failures else '') + '.tif'
        tif_path = os.path.join(output_root, tif_name)
        failure_log = os.path.join(tile_dir, f'{final_name}_failed_tiles.csv')

        if failures:
            self._write_failures(failure_log, failures)
            QgsMessageLog.logMessage(
                f'{final_name}: {len(failures)}/{len(tile_refs)} tiles failed; first={failures[0]}',
                Config.LOG_CATEGORY,
                Qgis.Warning,
            )
        if self._is_cancelled():
            return FeatureResult(
                fid, original_name, final_name, len(tile_refs), len(tiles), len(failures),
                '', tile_dir, failure_log if failures else '', 'CANCELLED', '用户取消',
            )

        if os.path.exists(tif_path):
            choice = overwrite_choice or overwrite_decision(tif_path)
            if choice == 'skip':
                return FeatureResult(
                    fid, original_name, final_name, len(tile_refs), len(tiles), len(failures),
                    tif_path, tile_dir, failure_log if failures else '', 'SKIPPED', 'TIF 已存在，跳过',
                )
            if choice == 'cancel':
                return FeatureResult(
                    fid, original_name, final_name, len(tile_refs), len(tiles), len(failures),
                    '', tile_dir, failure_log if failures else '', 'CANCELLED', '用户取消覆盖',
                )

        if tiles:
            vrt_path = os.path.join(tile_dir, f'{final_name}.vrt')
            self._build_vrt_fn(vrt_path, tiles, matrix, min_row, max_row, min_col, max_col)
            self._translate_fn(vrt_path, tif_path)

        status = 'PARTIAL' if failures else 'OK'
        return FeatureResult(
            fid, original_name, final_name, len(tile_refs), len(tiles), len(failures),
            tif_path if tiles else '', tile_dir, failure_log if failures else '', status,
        )

    def _is_cancelled(self):
        return bool(self._cancelled)

    def _write_failures(self, path, failures):
        with open(path, 'w', encoding='utf-8-sig', newline='') as handle:
            writer = csv.writer(handle)
            writer.writerow(['row', 'col', 'reason'])
            writer.writerows(failures)

    def _write_report(self, output_root, results):
        timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        path = os.path.join(output_root, f'download_report_{timestamp}.csv')
        rows = []
        for result in results:
            rows.append({
                'fid': result.fid,
                'original_name': result.original_name,
                'final_name': result.final_name,
                'status': result.status,
                'tile_count': result.tile_count,
                'success_count': result.success_count,
                'failed_count': result.failed_count,
                'tile_dir': result.tile_dir,
                'tif_path': result.tif_path,
                'failure_log_path': result.failure_log_path,
                'message': result.message,
            })
        utils.write_csv_report(path, rows)
