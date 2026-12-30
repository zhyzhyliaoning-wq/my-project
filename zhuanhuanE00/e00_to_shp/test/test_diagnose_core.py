# -*- coding: utf-8 -*-
"""诊断：e00_to_shp 核心转换（部署目录代码，osgeo.ogr 层，不启 QGIS GUI）。

覆盖：
- 0a 部署目录存在；0b 无 .pyd；0c 测试数据存在
- 1a-1f detect_e00_kind：coverage / compressed / unsupported(CL7) / 缺失 / 空文件
- 2a-2e inspect_e00：frasgeo 4 层 + 计数 + 几何类型；fraspts；geol
- 3a-3j frasgeo ARC/CNT/LAB 转换：命名、要素数、字段、属性样例、.prj/.cpg、进度单调
- 4a-4d fraspts 转换：LAB 135 点 + PTTYPE 样例
- 5a-5b 覆盖策略：未勾选跳过 / 勾选覆盖
- 6a-6b 取消：cancelled 且清理半成品
- 7a-7c 压缩 E00 / geol 转换：失败报告 + 不产出
- 8a-8d 输出目录自动创建、图层过滤、无选中图层、缺失输入

运行：
    cmd //c "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" test/test_diagnose_core.py
退出码：0 = 全部通过；1 = 有失败。
"""

import importlib.util
import os
import shutil
import sys
import tempfile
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
print("诊断：e00_to_shp 核心转换")
print("=" * 70)

tmp_root = tempfile.mkdtemp(prefix="e00_to_shp_core_")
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

    # ── 1 检测 ──
    k, m = core.detect_e00_kind(str(frasgeo))
    check("1a frasgeo → coverage", k == core.KIND_COVERAGE and not m, (k, m))
    k, m = core.detect_e00_kind(str(fraspts))
    check("1b fraspts → coverage", k == core.KIND_COVERAGE, (k, m))
    k, m = core.detect_e00_kind(str(geol))
    check("1c geol → unsupported + CL7", k == core.KIND_UNSUPPORTED and "CL7" in m, (k, m))
    k, m = core.detect_e00_kind(str(TESTDATA / "不存在.e00"))
    check("1d 缺失文件 → error", k == core.KIND_ERROR, (k, m))
    compressed = Path(tmp_root) / "comp.e00"
    compressed.write_text("EXP  1 C:\\X\\COMP.E00\nEOS\n", encoding="ascii")
    k, m = core.detect_e00_kind(str(compressed))
    check(
        "1e EXP 1 → compressed + 提示 e00compr",
        k == core.KIND_COMPRESSED and "e00compr" in m,
        (k, m),
    )
    empty = Path(tmp_root) / "empty.e00"
    empty.write_bytes(b"")
    k, m = core.detect_e00_kind(str(empty))
    check("1f 空文件 → error", k == core.KIND_ERROR, (k, m))

    # ── 2 探测 ──
    ins = core.inspect_e00(str(frasgeo))
    names = [item.name for item in ins.layers]
    counts = [item.feature_count for item in ins.layers]
    types_ = [item.geom_type for item in ins.layers]
    check("2a inspect frasgeo 4 层", ins.kind == core.KIND_COVERAGE and names == ["ARC", "CNT", "LAB", "PAL"], names)
    check("2b frasgeo 计数 1479/547/546/546", counts == [1479, 547, 546, 546], counts)
    check("2c frasgeo 几何类型", types_ == ["LineString", "Point", "Point", "Polygon"], types_)
    ins2 = core.inspect_e00(str(fraspts))
    check(
        "2d inspect fraspts → LAB 135 点",
        [i.name for i in ins2.layers] == ["LAB"]
        and ins2.layers[0].feature_count == 135
        and ins2.layers[0].geom_type == "Point",
        [(i.name, i.geom_type, i.feature_count) for i in ins2.layers],
    )
    ins3 = core.inspect_e00(str(geol))
    check("2e inspect geol → unsupported 无图层", ins3.kind == core.KIND_UNSUPPORTED and not ins3.layers, ins3.message)

    # ── 3 frasgeo ARC/CNT/LAB 转换 ──
    out1 = Path(tmp_root) / "out1"
    progress = []
    res = core.convert_e00(str(frasgeo), str(out1), ["ARC", "CNT", "LAB"], progress_cb=progress.append)
    check("3a frasgeo ARC/CNT/LAB 转换 ok", res.ok and res.message == "3 层成功", res.message)
    st = {item.layer_name: item for item in res.layers}
    check(
        "3b 要素数 1479/547/546",
        (st["ARC"].feature_count, st["CNT"].feature_count, st["LAB"].feature_count) == (1479, 547, 546),
        {k2: v.feature_count for k2, v in st.items()},
    )
    for layer_name in ("ARC", "CNT", "LAB"):
        shp = out1 / ("frasgeo_%s.shp" % layer_name)
        check(
            "3c %s 输出文件齐全" % layer_name,
            shp.exists() and shp.with_suffix(".dbf").exists() and shp.with_suffix(".shx").exists(),
        )
        check(
            "3d %s .prj/.cpg" % layer_name,
            shp.with_suffix(".prj").exists() and shp.with_suffix(".cpg").exists(),
        )
    check(
        "3e 命名 <基名>_<图层>.shp",
        (out1 / "frasgeo_ARC.shp").exists() and not (out1 / "frasgeo_PAL.shp").exists(),
    )
    cpg_text = (out1 / "frasgeo_ARC.cpg").read_text(encoding="ascii", errors="ignore").strip().upper()
    check("3f cpg 内容 UTF-8", cpg_text == "UTF-8", cpg_text)
    check(
        "3g 进度单调且到 1.0",
        bool(progress)
        and all(progress[i] <= progress[i + 1] + 1e-12 for i in range(len(progress) - 1))
        and abs(progress[-1] - 1.0) < 1e-9,
        "n=%d last=%s" % (len(progress), progress[-1] if progress else None),
    )

    ds = ogr.Open(str(out1 / "frasgeo_ARC.shp"))
    lyr = ds.GetLayerByIndex(0)
    defn = lyr.GetLayerDefn()
    field_names = [defn.GetFieldDefn(i).GetName() for i in range(defn.GetFieldCount())]
    expected_fields = [
        "UserId", "FNODE_", "TNODE_", "LPOLY_", "RPOLY_", "LENGTH",
        "FRASGEO#", "FRASGEO-ID", "LINECODE", "NAME", "SOURCE", "SYMBOL",
    ]
    check("3h ARC 字段与源一致", field_names == expected_fields, field_names)
    feat1 = lyr.GetFeature(1)
    check(
        "3i ARC 属性样例",
        feat1 is not None and feat1.GetField("NAME") == "Map boundary" and feat1.GetField("LINECODE") == 81,
        (feat1.GetField("NAME") if feat1 else None, feat1.GetField("LINECODE") if feat1 else None),
    )
    srs = lyr.GetSpatialRef()
    wkt = srs.ExportToWkt() if srs is not None else ""
    check("3j ARC 有 CRS（NAD27/Polyconic）", "NAD27" in wkt and "olyconic" in wkt, wkt[:80])
    ds = None
    check("3k CNT 跳过 Shapefile 不支持的 IntegerList 字段 LabelIds", st["CNT"].skipped_fields == ["LabelIds"], st["CNT"].skipped_fields)

    # ── 4 fraspts ──
    out2 = Path(tmp_root) / "out2"
    res2 = core.convert_e00(str(fraspts), str(out2))
    check(
        "4a fraspts 转换 → LAB 135",
        res2.ok
        and len(res2.layers) == 1
        and res2.layers[0].layer_name == "LAB"
        and res2.layers[0].feature_count == 135,
        (res2.message, [(l.layer_name, l.feature_count) for l in res2.layers]),
    )
    check("4b 输出 fraspts_LAB.shp", (out2 / "fraspts_LAB.shp").exists())
    ds = ogr.Open(str(out2 / "fraspts_LAB.shp"))
    lyr = ds.GetLayerByIndex(0)
    check("4c 点几何", lyr.GetGeomType() == ogr.wkbPoint)
    feat1 = lyr.GetFeature(1)
    check(
        "4d PTTYPE 属性样例",
        feat1 is not None and str(feat1.GetField("PTTYPE")).startswith("Inclined foliation"),
        feat1.GetField("PTTYPE") if feat1 else None,
    )
    ds = None

    # ── 5 覆盖策略 ──
    res3 = core.convert_e00(str(fraspts), str(out2), ["LAB"], overwrite=False)
    check(
        "5a 未勾选覆盖 → skipped_exists",
        res3.layers[0].status == core.STATUS_SKIPPED_EXISTS and res3.ok,
        (res3.layers[0].status, res3.message),
    )
    res4 = core.convert_e00(str(fraspts), str(out2), ["LAB"], overwrite=True)
    check("5b 勾选覆盖 → ok", res4.ok and res4.layers[0].status == core.STATUS_OK, res4.message)

    # ── 6 取消 ──
    out3 = Path(tmp_root) / "out3"
    calls = {"n": 0}

    def cancel_cb():
        calls["n"] += 1
        return calls["n"] > 20

    res5 = core.convert_e00(str(frasgeo), str(out3), ["ARC"], cancel_cb=cancel_cb)
    check(
        "6a 取消 → cancelled 且 ok=False",
        (not res5.ok) and res5.message == "已取消" and res5.layers[0].status == core.STATUS_CANCELLED,
        (res5.message, res5.layers[0].status),
    )
    check(
        "6b 取消后清理半成品",
        not (out3 / "frasgeo_ARC.shp").exists() and not (out3 / "frasgeo_ARC.dbf").exists(),
    )

    # ── 7 压缩 / 非 coverage 转换 ──
    out4 = Path(tmp_root) / "out4"
    res6 = core.convert_e00(str(compressed), str(out4))
    check(
        "7a 压缩 E00 转换 → 失败 + 提示",
        (not res6.ok) and res6.kind == core.KIND_COMPRESSED and "e00compr" in res6.message,
        res6.message,
    )
    res7 = core.convert_e00(str(geol), str(out4))
    check(
        "7b geol 转换 → unsupported",
        (not res7.ok) and res7.kind == core.KIND_UNSUPPORTED and "CL7" in res7.message,
        res7.message,
    )
    check("7c 不产出任何文件", not out4.exists() or not list(out4.glob("*.shp")))

    # ── 8 目录 / 过滤 / 空选择 / 缺失 ──
    out5 = Path(tmp_root) / "a" / "b" / "out5"
    res8 = core.convert_e00(str(frasgeo), str(out5), ["LAB"])
    check("8a 输出目录自动创建", out5.is_dir())
    files = sorted(p.name for p in out5.glob("*.shp"))
    check("8b 只导出选中图层", files == ["frasgeo_LAB.shp"], files)
    res9 = core.convert_e00(str(frasgeo), str(out5), ["NOPE"])
    check("8c 无选中图层 → ok False", (not res9.ok) and res9.message == "没有选中的图层", res9.message)
    res10 = core.convert_e00(str(TESTDATA / "不存在.e00"), str(out5))
    check("8d 缺失输入 → error", (not res10.ok) and res10.kind == core.KIND_ERROR, res10.message)

    # ── 9 QGIS GUI 里 ogr.UseExceptions()==1：OGR 调用抛异常而不是返回错误码 ──
    prev_exc = ogr.GetUseExceptions()
    try:
        ogr.UseExceptions()
        out6 = Path(tmp_root) / "out6"
        res11 = core.convert_e00(str(frasgeo), str(out6), ["CNT"])
        check(
            "9a UseExceptions=1 时 CNT 仍成功（跳过 LabelIds）",
            res11.ok
            and len(res11.layers) == 1
            and res11.layers[0].feature_count == 547
            and res11.layers[0].skipped_fields == ["LabelIds"],
            (res11.message, res11.layers[0].message if res11.layers else None),
        )
        ins_exc = core.inspect_e00(str(frasgeo))
        check(
            "9b UseExceptions=1 时 inspect 正常",
            ins_exc.kind == core.KIND_COVERAGE and len(ins_exc.layers) == 4,
        )
    finally:
        if not prev_exc:
            ogr.DontUseExceptions()

except Exception:
    traceback.print_exc()
    STATS.append(("exception", False))
finally:
    shutil.rmtree(tmp_root, ignore_errors=True)

passed = sum(1 for _, ok in STATS if ok)
total = len(STATS)
print("Summary: %d/%d passed" % (passed, total))
sys.exit(0 if total > 0 and passed == total else 1)
