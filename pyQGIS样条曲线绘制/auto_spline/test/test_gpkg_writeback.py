# -*- coding: utf-8 -*-
"""真实 GPKG 写入回归测试（部署目录代码，线+面，撤销与保存语义）。"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsField,
    QgsProject,
    QgsVectorFileWriter,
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
adapter = load("geometry_adapter")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


tmpdir = tempfile.mkdtemp(prefix="autospline_gpkg_")
gpkg = os.path.join(tmpdir, "spline_test.gpkg")

# 创建真实 GPKG 线层与面层
for geom_name, uri in (
    ("line", "LineString?crs=EPSG=EPSG:3857&field=name:string"),
    ("polygon", "Polygon?crs=EPSG:3857&field=name:string"),
):
    mem = QgsVectorLayer(uri, geom_name, "memory")
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = geom_name
    opts.fileEncoding = "UTF-8"
    opts.actionOnExistingFile = (
        QgsVectorFileWriter.CreateOrOverwriteFile if geom_name == "line"
        else QgsVectorFileWriter.CreateOrOverwriteLayer
    )
    err = QgsVectorFileWriter.writeAsVectorFormatV3(mem, gpkg, QgsProject.instance().transformContext(), opts)
    check("create gpkg %s" % geom_name, err[0] == QgsVectorFileWriter.NoError)

line_layer = QgsVectorLayer(gpkg + "|layername=line", "line", "ogr")
poly_layer = QgsVectorLayer(gpkg + "|layername=polygon", "polygon", "ogr")
check("gpkg line layer valid", line_layer.isValid())
check("gpkg polygon layer valid", poly_layer.isValid())

# 线层写入
line_layer.startEditing()
ok, _ = adapter.validate_layer(line_layer)
check("gpkg line validation", ok)
g1 = adapter.build_geometry([(0, 0), (10, 0), (20, 5), (35, -3)], False)
f1 = adapter.write_feature(line_layer, g1)
check("gpkg line write", f1 is not None and line_layer.featureCount() == 1)
check("gpkg line geometry valid", f1 is not None and f1.geometry().isGeosValid())
# 撤销栈可撤销
line_layer.undoStack().undo()
check("gpkg line undo removes feature", line_layer.featureCount() == 0)
line_layer.undoStack().redo()
check("gpkg line redo restores feature", line_layer.featureCount() == 1)
# 不在磁盘上自动保存（GPKG 文件中仍为 0）
disk_line = QgsVectorLayer(gpkg + "|layername=line", "disk", "ogr")
check("no auto commit", disk_line.featureCount() == 0)
check("feature default field", f1.attribute("name") in (None, QVariant()))
line_layer.commitChanges()

# 面层写入
poly_layer.startEditing()
poly_pts = [(0, 0), (10, 0), (12, 8), (4, 10), (0, 0)]
g2 = adapter.build_geometry(poly_pts, True)
f2 = adapter.write_feature(poly_layer, g2)
check("gpkg polygon write", f2 is not None and poly_layer.featureCount() == 1)
check("gpkg polygon geometry valid", f2 is not None and f2.geometry().isGeosValid())
poly_layer.commitChanges()
disk_poly = QgsVectorLayer(gpkg + "|layername=polygon", "diskpoly", "ogr")
check("polygon committed to disk", disk_poly.featureCount() == 1)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
