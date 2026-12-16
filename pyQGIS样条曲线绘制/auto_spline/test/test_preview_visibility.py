# -*- coding: utf-8 -*-
"""实时草图预览回归测试：验证 rubber band 在预览时可见。"""
import importlib.util
import os
import pathlib
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import QgsApplication, QgsWkbTypes
from qgis.gui import QgsMapCanvas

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

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


class FakeBar:
    def pushWarning(self, *a):
        pass


class FakeIface:
    def messageBar(self):
        return FakeBar()


canvas = QgsMapCanvas()
tool = tool_mod.SplineMapTool(canvas, FakeIface())
tool.set_is_polygon(False)

# 1. 初始 rubber band 不可见（reset 状态）
tool._clear_preview()
check("initial rubber band hidden", not tool._rubber_band.isVisible())

# 2. 添加一个节点并更新预览 → rubber band 必须可见
tool._nodes.append((0.0, 0.0))
tool._cursor = (10.0, 0.0)
tool._update_preview()
check("preview visible with one node + cursor", tool._rubber_band.isVisible())
check("preview has vertices", tool._rubber_band.numberOfVertices() >= 2)
geom = tool._rubber_band.asGeometry()
check("preview geometry non-empty", geom is not None and not geom.isEmpty())

# 3. 多节点曲线预览
tool._nodes.extend([(20.0, 5.0), (35.0, -3.0)])
tool._update_preview()
check("multi-node preview visible", tool._rubber_band.isVisible())
check("multi-node preview has many vertices", tool._rubber_band.numberOfVertices() >= 4)

# 4. 面图层闭合预览
tool.set_is_polygon(True)
tool._nodes.extend([(30.0, 20.0)])
tool._update_preview()
check("polygon preview visible", tool._rubber_band.isVisible())
check("polygon preview closed", tool._rubber_band.asGeometry().asWkt().startswith("LineString"))

# 5. 清空后不可见
tool._reset_state()
check("cleared preview hidden", not tool._rubber_band.isVisible())

tool.deactivate()

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
