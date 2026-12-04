# -*- coding: utf-8 -*-
"""Configuration constants for the Zhejiang Tianditu tile downloader plugin."""


class Config:
    """Plugin-wide constants with no QGIS dependency."""

    DEFAULT_ZOOM = 18
    TILE_MATRIX_SET = 'default028mm'
    WMTS_BASE_URL = (
        'https://ditu.zjzwfw.gov.cn/services/wmts/imgmap/default/oss'
        '?layer=imgmap&style=default&tilematrixset=default028mm'
        '&Service=WMTS&Request=GetTile&Version=1.0.0&Format=image%2Fjpgpng'
    )
    DEFAULT_REFERER = 'https://zhejiang.tianditu.gov.cn/map'
    DEFAULT_USER_AGENT = (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/124.0.0.0 Safari/537.36'
    )
    DEFAULT_TIMEOUT_SECONDS = 20.0
    DEFAULT_RETRY_COUNT = 3
    DEFAULT_EVENT_PUMP_INTERVAL = 50
    DEFAULT_SKIP_EXISTING_TILES = True
    CAPABILITIES_URL = (
        'https://ditu.zjzwfw.gov.cn/services/wmts/imgmap/default/oss'
        '?Service=WMTS&Request=GetCapabilities&Version=1.0.0'
    )
    LOG_CATEGORY = 'ZJTDT Tile Downloader'
    REPORT_FIELDS = (
        'fid',
        'original_name',
        'final_name',
        'status',
        'tile_count',
        'success_count',
        'failed_count',
        'tile_dir',
        'tif_path',
        'failure_log_path',
        'message',
    )
