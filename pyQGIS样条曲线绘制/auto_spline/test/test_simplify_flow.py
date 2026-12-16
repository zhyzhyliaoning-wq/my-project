# -*- coding: utf-8 -*-
"""绘制完成→简化→写入 流程回归测试（加载部署目录代码）。"""
import importlib.util
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsField,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from PyQt5.QtCore import QVariant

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


const = load("config_constants")
spline = load("spline_algorithm")
adapter = load("geometry_adapter")
load("settings_dialog")
load("simplify_dialog")
tool_mod = load("spline_map_tool")

from qgis.gui import QgsMapCanvas

canvas = QgsMapCanvas()


class FakeMessageBar:
    def __init__(self):
        self.last = None

    def pushWarning(self, title, msg):
        self.last = (title, msg)


class FakeIface:
    def __init__(self):
        self._bar = FakeMessageBar()

    def mainWindow(self):
        return None

    def messageBar(self):
        return self._bar


iface = FakeIface()
results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


def make_layer(geom_uri, name):
    layer = QgsVectorLayer(geom_uri, name, "memory")
    layer.dataProvider().addAttributes([QgsField("name", QVariant.String)])
    layer.updateFields()
    QgsProject.instance().addMapLayer(layer)
    layer.startEditing()
    return layer


def original_vertex_count(nodes, closed):
    from auto_spline.settings_dialog import SettingsDialog
    mode, value = SettingsDialog.get_values()
    pts = spline.interpolate_nodes(nodes, mode, value, closed)
    geom = adapter.build_geometry(pts, closed)
    return adapter.vertex_count(geom)


# 1. 线：接受简化后写入
line_layer = make_layer("LineString?crs=EPSG:3857", "flow_line")
line_nodes = [(0.0, 0.0), (10.0, 6.0), (20.0, -4.0), (30.0, 3.0), (40.0, 0.0)]
line_n0 = original_vertex_count(line_nodes, False)
tool = tool_mod.SplineMapTool(canvas, iface)
tool._nodes = list(line_nodes)
tool._ask_simplify = lambda geom: adapter.simplify_geometry(geom, 2.0)
tool._finish(line_layer)
check("line feature written", line_layer.featureCount() == 1)
feature = next(line_layer.getFeatures())
line_n1 = adapter.vertex_count(feature.geometry())
check("line simplified on write", line_n1 < line_n0)
check("line geometry valid", feature.geometry().isGeosValid())
check("line state reset", len(tool._nodes) == 0)

# 2. 线：取消不写入并保留节点
tool2 = tool_mod.SplineMapTool(canvas, iface)
tool2._nodes = list(line_nodes)
tool2._ask_simplify = lambda geom: None
before = line_layer.featureCount()
tool2._finish(line_layer)
check("cancel writes nothing", line_layer.featureCount() == before)
check("cancel keeps nodes", len(tool2._nodes) == len(line_nodes))

# 3. 线：容差 0 原样写入
tool3 = tool_mod.SplineMapTool(canvas, iface)
tool3._nodes = list(line_nodes)
tool3._ask_simplify = lambda geom: adapter.simplify_geometry(geom, 0.0)
tool3._finish(line_layer)
feature0 = next(f for f in line_layer.getFeatures() if f.id() != feature.id())
check("zero tolerance writes", line_layer.featureCount() == before + 1)
check("zero tolerance keeps count",
      adapter.vertex_count(feature0.geometry()) == line_n0)

# 4. 面：简化后写入
poly_layer = make_layer("Polygon?crs=EPSG:3857", "flow_poly")
poly_nodes = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
poly_n0 = original_vertex_count(poly_nodes, True)
poly_tool = tool_mod.SplineMapTool(canvas, iface)
poly_tool.set_is_polygon(True)
poly_tool._nodes = list(poly_nodes)
poly_tool._ask_simplify = lambda geom: adapter.simplify_geometry(geom, 0.5)
poly_tool._finish(poly_layer)
check("polygon feature written", poly_layer.featureCount() == 1)
poly_feature = next(poly_layer.getFeatures())
poly_n1 = adapter.vertex_count(poly_feature.geometry())
check("polygon simplified on write", poly_n1 < poly_n0)
check("polygon geometry valid", poly_feature.geometry().isGeosValid())
check("polygon state reset", len(poly_tool._nodes) == 0)

# 5. 面：简化结果无效时拒绝写入
poly_tool2 = tool_mod.SplineMapTool(canvas, iface)
poly_tool2.set_is_polygon(True)
poly_tool2._nodes = list(poly_nodes)

invalid_wkt = "Polygon((0 0, 10 10, 10 0, 0 10, 0 0))"
poly_tool2._ask_simplify = lambda geom: QgsGeometry.fromWkt(invalid_wkt)
before_poly = poly_layer.featureCount()
iface._bar.last = None
poly_tool2._finish(poly_layer)
check("invalid simplified not written", poly_layer.featureCount() == before_poly)
check("invalid simplified keeps nodes", len(poly_tool2._nodes) == len(poly_nodes))
check("invalid simplified warns",
      iface._bar.last is not None and "无效" in iface._bar.last[1])

# 6. 点数上限消息存在且简化后检查
check("simplify limit message config", "上限" in const.MSG_SIMPLIFY_POINT_LIMIT)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
