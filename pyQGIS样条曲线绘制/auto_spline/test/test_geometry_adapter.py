# -*- coding: utf-8 -*-
"""geometry_adapter 回归测试（加载部署目录代码，使用临时内存图层）。"""
import importlib.util
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsField,
    QgsGeometry,
    QgsProject,
    QgsVectorLayer,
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


load("config_constants")
adapter = load("geometry_adapter")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


def make_layer(geom_type, crs="EPSG:3857", extra_dims=False):
    uri = "LineString?crs=" + crs if geom_type == "line" else "Polygon?crs=" + crs
    if extra_dims:
        uri = ("LineStringZ?crs=" + crs) if geom_type == "line" else ("PolygonZ?crs=" + crs)
    layer = QgsVectorLayer(uri, "test_" + geom_type, "memory")
    provider = layer.dataProvider()
    provider.addAttributes([QgsField("name", QVariant.String)])
    layer.updateFields()
    QgsProject.instance().addMapLayer(layer)
    return layer


# 图层校验
line = make_layer("line")
line.startEditing()
ok, reason = adapter.validate_layer(line)
check("projected editable line accepted", ok and reason == "")

poly = make_layer("polygon")
poly.startEditing()
ok, _ = adapter.validate_layer(poly)
check("projected editable polygon accepted", ok)

geo = make_layer("line", crs="EPSG:4326")
ok, _ = adapter.validate_layer(geo)
check("geographic CRS rejected", not ok)

zm = make_layer("line", extra_dims=True)
ok, _ = adapter.validate_layer(zm)
check("Z/M layer rejected", not ok)

line_nonedit = make_layer("line", crs="EPSG:3857")
ok, _ = adapter.validate_layer(line_nonedit)
check("non-editable layer rejected", not ok)

# 几何构建
pts = [(0.0, 0.0), (10.0, 0.0), (20.0, 5.0)]
g = adapter.build_geometry(pts, False)
check("line geometry type", g is not None and g.type() == 1 and not g.isEmpty())
gp = adapter.build_geometry(pts, True)
check("polygon geometry type", gp is not None and gp.type() == 2 and not gp.isEmpty())

# 写入编辑缓冲
feature = adapter.write_feature(line, g)
check("write_feature returns feature", feature is not None)
check("feature geometry valid", feature is not None and feature.geometry().isGeosValid())
check("feature default field", feature is not None and feature.attribute("name") in (None, QVariant()))
check("layer in edit mode after write", line.isEditable())
check("feature count 1", line.featureCount() == 1)

# 无效几何构建（单点）应返回 None
check("single point geometry rejected", adapter.build_geometry([(0.0, 0.0)], False) is None)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
