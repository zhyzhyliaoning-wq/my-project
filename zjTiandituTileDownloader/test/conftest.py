# -*- coding: utf-8 -*-
"""Prevent direct-run QGIS diagnostics from being collected by pytest."""
collect_ignore = [
    'diag_tile_grid_sample.py',
    'diag_gdal_mosaic.py',
    'diag_qgis_adapter.py',
    'diag_plugin_lifecycle.py',
    'diag_end_to_end.py',
    'diag_end_to_end_small.py',
    'data/make_test_area.py',
]
