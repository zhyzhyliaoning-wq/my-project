# -*- coding: utf-8 -*-
"""Diagnostic: plugin lifecycle, RTTI-safe layer list and signal cleanup."""
import os
import sys

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtWidgets import QApplication, QDockWidget, QMainWindow

from zjTiandituTileDownloader import download_panel, zj_tianditu_tile_downloader

app = QApplication.instance() or QApplication([])
qgs = QgsApplication.instance()
if qgs is None:
    qgs = QgsApplication([], False)
    qgs.initQgis()

layer = QgsVectorLayer('Polygon?crs=EPSG:4490&field=mingcheng:string', 'area', 'memory')
layer.dataProvider().addAttributes([])
layer.updateFields()
project = QgsProject.instance()
project.clear()
project.addMapLayer(layer)


class MessageBar:
    def pushInfo(self, *args, **kwargs): pass
    def pushSuccess(self, *args, **kwargs): pass
    def pushWarning(self, *args, **kwargs): pass
    def pushCritical(self, *args, **kwargs): pass


class FakeIface:
    def __init__(self, main):
        self._main = main
        self._bar = MessageBar()
        self._actions = []
        self._menus = []
        self._docks = []

    def mainWindow(self): return self._main
    def mapCanvas(self): return None
    def messageBar(self): return self._bar
    def addToolBarIcon(self, action): self._actions.append(action)
    def removeToolBarIcon(self, action): self._actions.remove(action)
    def addPluginToMenu(self, name, action): self._menus.append((name, action))
    def removePluginMenu(self, name, action): self._menus.remove((name, action))
    def addDockWidget(self, area, dock):
        if not isinstance(dock, QDockWidget):
            raise TypeError("argument 2 has unexpected type '{0}'".format(type(dock).__name__))
        self._docks.append(dock)
    def removeDockWidget(self, dock):
        if dock in self._docks:
            self._docks.remove(dock)


main = QMainWindow()
iface = FakeIface(main)
plugin = zj_tianditu_tile_downloader.ZjTiandituTileDownloaderPlugin(iface)
checks = []
try:
    plugin.initGui()
    checks.append(('action_added', len(iface._actions) == 1 and len(iface._menus) == 1))
    panel = plugin._ensure_panel()
    checks.append(('panel_is_dockwidget', isinstance(panel, QDockWidget)))
    widget = getattr(panel, 'widget', lambda: None)()
    widget = widget() if callable(widget) else widget
    panel.refresh_layers()
    combo_data = [widget.layer_combo.itemData(i) for i in range(widget.layer_combo.count())]
    checks.append(('layer_id_only', layer.id() in combo_data and all(isinstance(x, str) for x in combo_data)))
    project.clear()
    panel.refresh_layers()
    checks.append(('cleared_combo', widget.layer_combo.count() == 0))
    plugin.unload()
    plugin.unload()
    checks.append(('unload_clean', len(iface._actions) == 0 and len(iface._menus) == 0))
except Exception as exc:
    print('EXCEPTION', repr(exc))
    checks.append(('exception', False))

for name, ok in checks:
    print('PASS' if ok else 'FAIL', name)
sys.exit(0 if all(ok for _, ok in checks) else 1)
