# -*- coding: utf-8 -*-
"""重复激活回归测试：关闭工具再启用后草图仍可见、工具状态正确。"""
import importlib.util
import os
import pathlib
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import QgsApplication, QgsWkbTypes, QgsField, QgsProject, QgsVectorLayer
from qgis.gui import QgsMapCanvas
from PyQt5.QtCore import QVariant

app = QgsApplication([], False)
app.initQgis()

DEPLOY = os.path.join(
    os.path.expandvars(r"%APPDATA%"), "QGIS", "QGIS3", "profiles", "default",
    "python", "plugins", "auto_spline",
)
assert os.path.isdir(DEPLOY), "部署目录不存在：%s" % DEPLOY
assert not list(pathlib.Path(DEPLOY).rglob("*.pyd")), "部署目录存在 .pyd"

sys.path.insert(0, os.path.dirname(DEPLOY))
pkg = types.ModuleType("auto_spline")
pkg.__path__ = [DEPLOY]
sys.modules["auto_spline"] = pkg


def load(name):
    full = "auto_spline." + name
    spec = importlib.util.spec_from_file_location(full, os.path.join(DEPLOY, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


load("config_constants")
load("spline_algorithm")
load("geometry_adapter")
load("settings_dialog")
tool_mod = load("spline_map_tool")
main_mod = load("auto_spline")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


class FakeBar:
    def pushWarning(self, *a):
        pass


class FakeIface:
    def __init__(self, canvas, layer):
        self._canvas = canvas
        self._layer = layer
    def mapCanvas(self): return self._canvas
    def mainWindow(self): return None
    def activeLayer(self): return self._layer
    def messageBar(self): return FakeBar()
    def addToolBarIcon(self, a): pass
    def removeToolBarIcon(self, a): pass
    def addPluginToVectorMenu(self, t, a): pass
    def removePluginVectorMenu(self, t, a): pass


canvas = QgsMapCanvas()
layer = QgsVectorLayer("LineString?crs=EPSG:3857", "re", "memory")
layer.dataProvider().addAttributes([QgsField("name", QVariant.String)])
layer.updateFields()
QgsProject.instance().addMapLayer(layer)
layer.startEditing()
iface = FakeIface(canvas, layer)

# --- 地图工具层：deactivate 后再次 addPoint 应恢复到 scene ---
tool = tool_mod.SplineMapTool(canvas, iface)
tool.set_is_polygon(False)
tool._nodes.append((0.0, 0.0))
tool._cursor = (10.0, 0.0)
tool._update_preview()
check("first activation sketch visible", tool._rubber_band_visible() if hasattr(tool, "_rubber_band_visible") else tool._rubber_band.isVisible())
check("first activation sketch in scene", tool._rubber_band.scene() is not None)

tool.deactivate()
check("after deactivate sketch stays in scene but hidden",
      tool._rubber_band.scene() is not None
      and not tool._rubber_band.isVisible()
      and tool._rubber_band.numberOfVertices() == 0)

# 第二次激活：模拟主类只 set_is_polygon + 更新预览
tool.set_is_polygon(False)
tool._nodes.append((0.0, 0.0))
tool._cursor = (20.0, 0.0)
tool._update_preview()
check("second activation sketch visible", tool._rubber_band.isVisible())
check("second activation sketch in scene", tool._rubber_band.scene() is not None)
check("second activation node band in scene", tool._node_band.scene() is not None)

tool.deactivate()

# --- 主类层：重复激活不得覆盖 previous_tool ---
plugin = main_mod.AutoSplinePlugin(iface)
plugin.initGui()
plugin._do_toggle_draw(True)
first_tool = plugin._tool
first_previous = plugin._previous_tool
check("first toggle tool set", plugin._active_tool_key == "draw" and first_tool is not None)
check("first previous tool is not ours", first_previous is not first_tool)

plugin._do_toggle_draw(False)
check("deactivate restores previous", plugin._active_tool_key is None)

plugin._do_toggle_draw(True)
check("second toggle tool set", plugin._active_tool_key == "draw")
check("previous tool not overwritten by ours", plugin._previous_tool is not plugin._tool)
plugin.unload()

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
