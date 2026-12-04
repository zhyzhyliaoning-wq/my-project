# -*- coding: utf-8 -*-
"""QGIS plugin package for Zhejiang Tianditu tile downloading."""


def classFactory(iface):
    """Create the plugin instance. Kept thin by design."""
    from .zj_tianditu_tile_downloader import ZjTiandituTileDownloaderPlugin
    return ZjTiandituTileDownloaderPlugin(iface)
