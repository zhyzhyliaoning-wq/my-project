# -*- coding: utf-8 -*-
"""简化对话框回归测试（加载部署目录代码）。"""
import importlib.util
import math
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsGeometry,
    QgsPointXY,
    QgsWkbTypes,
)
from PyQt5.QtWidgets import QDialog, QDialogButtonBox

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
adapter = load("geometry_adapter")
dialog_mod = load("simplify_dialog")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


def wavy_line(points=101, length=100.0):
    pts = []
    for i in range(points):
        x = length * i / (points - 1)
        pts.append(QgsPointXY(x, math.sin(x / 4.0) * 10.0))
    return QgsGeometry.fromPolylineXY(pts)


def dense_square(side=20.0, per_side=20):
    pts = []
    corners = [
        (0.0, 0.0), (side, 0.0), (side, side), (0.0, side), (0.0, 0.0)
    ]
    for idx in range(4):
        x0, y0 = corners[idx]
        x1, y1 = corners[idx + 1]
        for j in range(per_side):
            t = j / per_side
            pts.append(QgsPointXY(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    pts.append(QgsPointXY(*corners[0]))
    return QgsGeometry.fromPolygonXY([pts])


# 1. 线几何：默认值、控件、统计
line = wavy_line()
n0 = adapter.vertex_count(line)
check("line vertex count", n0 == 101)
dialog = dialog_mod.SimplifyDialog(line, tolerance=0.05)
check("dialog title", dialog.windowTitle() == const.SIMPLIFY_DIALOG_TITLE)
check("method single item", dialog._method.count() == 1)
check("method chinese label", dialog._method.itemText(0) == const.SIMPLIFY_METHOD_LABEL)
check("unit single item", dialog._unit.count() == 1)
check("unit chinese label", dialog._unit.itemText(0) == const.SIMPLIFY_UNIT_LABEL)
check("tolerance decimals", dialog._spin.decimals() == 6)
check("default tolerance", abs(dialog.tolerance() - 0.05) < 1e-9)
check("info starts with chinese", dialog.info_text().startswith("1 个要素："))
check("info contains arrow", "→" in dialog.info_text())
check("ok enabled by default",
      dialog._buttons.button(QDialogButtonBox.Ok).isEnabled())

# 2. 容差变化：统计下降、预览信号、结果几何
signals = []
dialog.preview_changed.connect(lambda g: signals.append(g))
dialog._spin.setValue(5.0)
n1 = adapter.vertex_count(dialog.result_geometry())
check("tolerance reduces vertices", n1 < n0)
check("preview emitted geometry", bool(signals) and signals[-1] is not None)
check("info contains simplified count", str(n1) in dialog.info_text())
check("result is valid line", dialog.result_geometry() is not None
      and dialog.result_geometry().isGeosValid())

# 3. 容差 0：原样返回
dialog._spin.setValue(0.0)
check("zero tolerance keeps vertices",
      adapter.vertex_count(dialog.result_geometry()) == n0)

# 4. 取消：预览清空、返回 Rejected
dialog.reject()
check("cancel returns rejected", dialog.result() == QDialog.Rejected)
check("cancel clears preview", signals[-1] is None)

# 5. 接受：记忆容差
old_setting = dialog._settings.value(const.SETTINGS_SIMPLIFY_TOLERANCE, None)
ok_dialog = dialog_mod.SimplifyDialog(line, tolerance=2.5)
ok_dialog._on_accept()
check("accept returns accepted", ok_dialog.result() == QDialog.Accepted)
saved = ok_dialog._settings.value(const.SETTINGS_SIMPLIFY_TOLERANCE)
check("accept remembers tolerance", abs(float(saved) - 2.5) < 1e-9)
if old_setting is None:
    ok_dialog._settings.remove(const.SETTINGS_SIMPLIFY_TOLERANCE)
else:
    ok_dialog._settings.setValue(const.SETTINGS_SIMPLIFY_TOLERANCE, old_setting)

# 6. 面：简化结果无效时禁用确定并提示（注入无效结果，避免依赖 GEOS 边界行为）
small_poly = QgsGeometry.fromPolygonXY([[
    QgsPointXY(0, 0), QgsPointXY(1, 0), QgsPointXY(0, 1), QgsPointXY(0, 0)
]])
original_simplify = adapter.simplify_geometry
adapter.simplify_geometry = lambda geom, tol: QgsGeometry.fromWkt(
    "Polygon((0 0, 10 10, 10 0, 0 10, 0 0))"
)
poly_dialog = dialog_mod.SimplifyDialog(small_poly, tolerance=100.0)
check("invalid simplified disables ok",
      not poly_dialog._buttons.button(QDialogButtonBox.Ok).isEnabled())
check("invalid simplified shows warning", not poly_dialog._warning.isHidden())
check("invalid simplified warns chinese", "无效" in poly_dialog._warning.text())
check("invalid simplified no result", poly_dialog.result_geometry() is None)

# 6b. 简化结果为空时同样禁用确定
adapter.simplify_geometry = lambda geom, tol: None
empty_dialog = dialog_mod.SimplifyDialog(small_poly, tolerance=100.0)
check("empty simplified disables ok",
      not empty_dialog._buttons.button(QDialogButtonBox.Ok).isEnabled())
check("empty simplified warns chinese", "顶点" in empty_dialog._warning.text())
adapter.simplify_geometry = original_simplify

# 7. 面：正常简化保持有效
square = dense_square()
sq0 = adapter.vertex_count(square)
poly_ok = dialog_mod.SimplifyDialog(square, tolerance=0.5)
sq1 = adapter.vertex_count(poly_ok.result_geometry())
check("polygon simplified", sq1 < sq0)
check("polygon remains valid",
      poly_ok.result_geometry() is not None
      and poly_ok.result_geometry().isGeosValid())
check("polygon info arrow", "→" in poly_ok.info_text())

# 8. 面点列外环闭合
ring_pts = adapter.geometry_to_points(square)
check("polygon ring closed", len(ring_pts) >= 4 and ring_pts[0] == ring_pts[-1])

# 9. 非法容差防御
check("negative tolerance rejected", adapter.simplify_geometry(line, -1.0) is None)
check("invalid geometry rejected", adapter.simplify_geometry(None, 1.0) is None)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
