# -*- coding: utf-8 -*-
"""诊断：e00_to_shp 真实测试数据全量回归（含 PAL 面 ≈100s）。

覆盖：
- 0a 部署目录存在；0b 无 .pyd；0c 测试数据存在
- 1a-1d frasgeo.e00 全 4 层 → ARC 1479 / CNT 547 / LAB 546 / PAL 546，4 个 SHP 文件齐全
- 1e-1f 每层 .prj/.cpg 存在；耗时打印
- 2a-2c PAL 每要素几何面积 ≈ PAT AREA 属性（相对误差 < 1e-6）
- 3a-3b fraspts.e00 → fraspts_LAB.shp 135 点
- 4a-4b geol_sfo.lin.e00 → unsupported（CL7），不产出文件

运行（约 2 分钟）：
    cmd //c "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" test/test_diagnose_realdata.py
退出码：0 = 全部通过；1 = 有失败。
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import traceback
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QGIS_DISABLE_MESSAGE_HOOK", "1")

from osgeo import ogr  # noqa: E402

DEFAULT_DEPLOY = Path(
    os.path.expandvars(r"%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp")
)
DEPLOY = Path(os.environ.get("E00_TO_SHP_DIR", str(DEFAULT_DEPLOY)))
TESTDATA = Path(os.environ.get("E00_TESTDATA_DIR", r"D:\claudeAI\zhuanhuanE00\testdata"))

STATS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    STATS.append((name, ok))
    print("  %s %s %s" % ("PASS" if ok else "FAIL", name, detail))


def load_core(plugin_dir: Path):
    name = plugin_dir.name
    package = types.ModuleType(name)
    package.__path__ = [str(plugin_dir)]
    sys.modules[name] = package
    spec = importlib.util.spec_from_file_location(
        name + ".e00_to_shp_core", plugin_dir / "e00_to_shp_core.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


print("=" * 70)
print("诊断：e00_to_shp 真实数据全量回归")
print("=" * 70)

tmp_root = tempfile.mkdtemp(prefix="e00_to_shp_real_")
prev_use_exc = 0
try:
    check("0a 部署目录存在", DEPLOY.is_dir(), str(DEPLOY))
    check("0b 部署目录无 .pyd", not list(DEPLOY.rglob("*.pyd")))
    frasgeo = TESTDATA / "frasgeo.e00"
    fraspts = TESTDATA / "fraspts.e00"
    geol = TESTDATA / "geol_sfo.lin.e00"
    check(
        "0c 测试数据存在",
        frasgeo.is_file() and fraspts.is_file() and geol.is_file(),
        str(TESTDATA),
    )

    core = load_core(DEPLOY)

    # 真实 QGIS GUI 进程里 ogr.UseExceptions()==1：全程在异常模式下回归，
    # 保证 CreateField 等 OGR 调用抛异常时不会让 CNT/PAL 整层失败。
    prev_use_exc = ogr.GetUseExceptions()
    ogr.UseExceptions()

    # ── 1 frasgeo 全 4 层 ──
    out_dir = Path(tmp_root) / "out"
    t0 = time.time()
    res = core.convert_e00(str(frasgeo), str(out_dir))
    elapsed = time.time() - t0
    print("  INFO frasgeo 全 4 层转换耗时 %.1fs" % elapsed)
    st = {item.layer_name: item for item in res.layers}
    check("1a frasgeo 全 4 层 ok", res.ok and res.message == "4 层成功", res.message)
    check(
        "1b 要素数 ARC 1479 / CNT 547 / LAB 546 / PAL 546",
        (st.get("ARC").feature_count if st.get("ARC") else None,
         st.get("CNT").feature_count if st.get("CNT") else None,
         st.get("LAB").feature_count if st.get("LAB") else None,
         st.get("PAL").feature_count if st.get("PAL") else None)
        == (1479, 547, 546, 546),
        {k: (v.feature_count, v.status) for k, v in st.items()},
    )
    shp_names = sorted(p.name for p in out_dir.glob("*.shp"))
    check(
        "1c 4 个 SHP 文件名",
        shp_names == ["frasgeo_ARC.shp", "frasgeo_CNT.shp", "frasgeo_LAB.shp", "frasgeo_PAL.shp"],
        shp_names,
    )
    missing_sidecar = []
    for layer_name in ("ARC", "CNT", "LAB", "PAL"):
        shp = out_dir / ("frasgeo_%s.shp" % layer_name)
        for suffix in (".shx", ".dbf", ".prj", ".cpg"):
            if not shp.with_suffix(suffix).exists():
                missing_sidecar.append(shp.with_suffix(suffix).name)
    check("1d 每层 .shx/.dbf/.prj/.cpg 齐全", not missing_sidecar, missing_sidecar)

    ds = ogr.Open(str(out_dir / "frasgeo_PAL.shp"))
    lyr = ds.GetLayerByIndex(0)
    check("1e PAL 为面图层", lyr.GetGeomType() == ogr.wkbPolygon)
    ds = None

    # ── 2 PAL 面积 vs PAT AREA ──
    ds = ogr.Open(str(out_dir / "frasgeo_PAL.shp"))
    lyr = ds.GetLayerByIndex(0)
    n_checked = 0
    n_bad = 0
    max_rel = 0.0
    for feat in lyr:
        geom = feat.GetGeometryRef()
        attr_area = feat.GetField("AREA")
        if geom is None or attr_area is None or attr_area == 0:
            continue
        geom_area = geom.GetArea()
        rel = abs(geom_area - attr_area) / abs(attr_area)
        max_rel = max(max_rel, rel)
        n_checked += 1
        if rel > 1e-6:
            n_bad += 1
    ds = None
    check("2a PAL 面积校验样本数 > 500", n_checked > 500, n_checked)
    check("2b PAL 几何面积 ≈ PAT AREA（相对误差 < 1e-6）", n_bad == 0, "bad=%d max_rel=%.3g" % (n_bad, max_rel))
    check("2c 最大相对误差 < 1e-6", max_rel < 1e-6, "%.3g" % max_rel)

    # ── 3 fraspts ──
    out2 = Path(tmp_root) / "out2"
    res2 = core.convert_e00(str(fraspts), str(out2))
    check(
        "3a fraspts → fraspts_LAB.shp 135 点",
        res2.ok
        and len(res2.layers) == 1
        and res2.layers[0].feature_count == 135
        and (out2 / "fraspts_LAB.shp").exists(),
        [(l.layer_name, l.feature_count) for l in res2.layers],
    )
    ds = ogr.Open(str(out2 / "fraspts_LAB.shp"))
    lyr = ds.GetLayerByIndex(0)
    check("3b fraspts 点图层 135 要素", lyr.GetGeomType() == ogr.wkbPoint and lyr.GetFeatureCount() == 135)
    ds = None

    # ── 4 geol ──
    out3 = Path(tmp_root) / "out3"
    res3 = core.convert_e00(str(geol), str(out3))
    check(
        "4a geol → unsupported + CL7",
        (not res3.ok) and res3.kind == core.KIND_UNSUPPORTED and "CL7" in res3.message,
        res3.message,
    )
    check("4b geol 不产出文件", not out3.exists() or not list(out3.glob("*.shp")))

except Exception:
    traceback.print_exc()
    STATS.append(("exception", False))
finally:
    try:
        if not prev_use_exc:
            ogr.DontUseExceptions()
    except Exception:
        pass
    shutil.rmtree(tmp_root, ignore_errors=True)

passed = sum(1 for _, ok in STATS if ok)
total = len(STATS)
print("Summary: %d/%d passed" % (passed, total))
sys.exit(0 if total > 0 and passed == total else 1)
