# -*- coding: utf-8 -*-
"""QDockWidget wrapper for the download panel."""
from qgis.PyQt.QtWidgets import QDockWidget

from .download_panel import DownloadPanel


class DownloadPanelDock(QDockWidget):
    """Dock wrapper so QgisInterface.addDockWidget receives a QDockWidget."""

    def __init__(self, iface, parent=None):
        super().__init__('浙江天地图切片下载器', parent)
        self._panel = DownloadPanel(iface, self)
        self.setWidget(self._panel)

    def __getattr__(self, name):
        # Convenience delegation for compatibility with earlier diagnostics.
        return getattr(self._panel, name)
