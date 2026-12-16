# -*- coding: utf-8 -*-
"""插件加载/卸载与地图工具状态机冒烟测试（加载部署目录代码）。"""
import importlib.util
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from PyQt5.QtCore import Qt, QVariant, QEvent
from PyQt5.QtGui import QMouseEvent, QKeyEvent
from PyQt5.QtWidgets import QApplication

app = QgsApplication([], False)
app.initQgis()

DEPLOY = os.path.join(
    os.path.expandvars(r"%APPDATA%"), "QGIS", "QGIS3", "profiles", "default",
    "python", "plugins", "auto_spline",
)
assert os.path.isdir(DEPLOY), "部署目录不存在：%s" % DEPLOY
assert not list(__import__("pathlib").Path(DEPLOY).rglob("*.pyd")), "部署目录存在 .pyd"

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
load("simplify_dialog")
tool_mod = load("spline_map_tool")
main_mod = load("auto_spline")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


# 1. 所有模块可加载
check("main class exists", hasattr(main_mod, "AutoSplinePlugin"))
check("map tool class exists", hasattr(tool_mod, "SplineMapTool"))

# 2. 构造模拟 iface / canvas
from qgis.gui import QgsMapCanvas

canvas = QgsMapCanvas()


class FakeMessageBar:
    def pushWarning(self, title, msg):
        self.last = (title, msg)


class FakeIface:
    def __init__(self):
        self._canvas = canvas
        self._bar = FakeMessageBar()
        self._layer = None

    def mapCanvas(self):
        return self._canvas

    def mainWindow(self):
        return None

    def activeLayer(self):
        return self._layer

    def messageBar(self):
        return self._bar

    def addToolBarIcon(self, action):
        pass

    def removeToolBarIcon(self, action):
        pass

    def addPluginToVectorMenu(self, title, action):
        pass

    def removePluginVectorMenu(self, title, action):
        pass


iface = FakeIface()
plugin = main_mod.AutoSplinePlugin(iface)
plugin.initGui()
check("initGui creates action", plugin._action is not None)
plugin.initGui()
check("initGui idempotent", plugin._action is not None)
plugin.unload()
check("unload clears action", plugin._action is None)

# 3. 地图工具状态机（直接操作内部状态，避免复杂 Qt 事件构造）
from qgis.core import QgsField

layer = QgsVectorLayer("LineString?crs=EPSG:3857", "smoke", "memory")
layer.dataProvider().addAttributes([QgsField("name", QVariant.String)])
layer.updateFields()
QgsProject.instance().addMapLayer(layer)
layer.startEditing()

tool = tool_mod.SplineMapTool(canvas, iface)
tool.set_is_polygon(False)
tool._nodes.append((0.0, 0.0))
tool._nodes.append((10.0, 0.0))
tool._nodes.append((20.0, 5.0))
check("nodes collected", len(tool._nodes) == 3)

# Backspace 语义
tool.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Backspace, Qt.NoModifier))
check("backspace pops node", len(tool._nodes) == 2)

# 右键完成写入（测试跳过模态简化对话框，直接使用原始几何）
check("layer editable before finish", layer.isEditable())
tool._ask_simplify = lambda geom: geom
tool._finish(layer)
check("finish writes feature", layer.featureCount() == 1)
check("finish resets state", len(tool._nodes) == 0)

# Esc 清空
tool._nodes.extend([(1.0, 1.0), (2.0, 2.0)])
tool.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
check("escape clears nodes", len(tool._nodes) == 0)

tool.deactivate()
check("deactivate no crash", True)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
