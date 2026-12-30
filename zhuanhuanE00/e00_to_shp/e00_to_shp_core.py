# -*- coding: utf-8 -*-
"""E00 → SHP 核心转换逻辑（仅依赖 osgeo.ogr / osgeo.gdal，不 import qgis）。

对外 API：
- detect_e00_kind(path) -> (kind, message)
- inspect_e00(path) -> E00Inspect
- output_path_for(e00_path, out_dir, layer_name) -> str
- convert_e00(path, out_dir, layer_names=None, overwrite=False,
              progress_cb=None, cancel_cb=None, log_cb=None) -> E00Result

kind:   coverage | compressed | unsupported | error
status: ok | skipped_exists | failed | cancelled

设计约束（见 docs/superpowers/specs/2026-12-30-e00-to-shp-design.md）：
- 只读源 E00，不改源文件；
- 每层写一个 Shapefile：<e00基名>_<图层名>.shp，UTF-8 编码并生成 .cpg；
- 失败/取消时删除该层半成品 sidecar；
- 默认不覆盖已存在文件，overwrite=True 才删除重写。
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from osgeo import gdal, ogr

# ── kind ──
KIND_COVERAGE = "coverage"
KIND_COMPRESSED = "compressed"
KIND_UNSUPPORTED = "unsupported"
KIND_ERROR = "error"

# ── status ──
STATUS_OK = "ok"
STATUS_SKIPPED_EXISTS = "skipped_exists"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

SHP_DRIVER_NAME = "ESRI Shapefile"
SHP_ENCODING = "UTF-8"

# Shapefile 全套 sidecar 扩展名（覆盖删除 / 失败清理用）
_SHP_SIDECAR_EXTS = (
    ".shp", ".shx", ".dbf", ".prj", ".cpg", ".qix", ".sbn", ".sbx",
    ".shp.xml", ".dbf.xml",
)

# 文件名中不允许的字符（Windows）
_BAD_FILENAME_CHARS = '<>:"/\\|?*'

_GEOM_NAMES = {
    ogr.wkbPoint: "Point",
    ogr.wkbLineString: "LineString",
    ogr.wkbPolygon: "Polygon",
    ogr.wkbMultiPoint: "MultiPoint",
    ogr.wkbMultiLineString: "MultiLineString",
    ogr.wkbMultiPolygon: "MultiPolygon",
}


@dataclass
class LayerInfo:
    """探测到的图层信息。"""

    name: str
    geom_type: str = "Unknown"
    feature_count: int = -1


@dataclass
class E00Inspect:
    """一个 E00 文件的探测结果。"""

    path: str
    kind: str
    message: str = ""
    layers: List[LayerInfo] = field(default_factory=list)


@dataclass
class LayerResult:
    """单个图层的转换结果。"""

    layer_name: str
    out_path: str = ""
    status: str = STATUS_FAILED
    feature_count: int = 0
    message: str = ""
    fields: List[str] = field(default_factory=list)
    skipped_fields: List[str] = field(default_factory=list)


@dataclass
class E00Result:
    """单个 E00 文件的转换结果。"""

    path: str
    kind: str = KIND_ERROR
    ok: bool = False
    message: str = ""
    layers: List[LayerResult] = field(default_factory=list)
    elapsed: float = 0.0


# ────────────────────────────── 基础工具 ──────────────────────────────


# coverage E00 的已知 section 名（E00 Format Analysis：ARC..RPL / SIN / LOG / PRJ / IFO）
_COVERAGE_SECTION_NAMES = frozenset({
    "ARC", "CNT", "LAB", "PAL", "PAR", "TOL", "TXT", "TX6", "TX7",
    "RXP", "RPL", "SIN", "LOG", "PRJ", "IFO",
})


def _read_first_lines(path: str, limit: int = 5) -> List[str]:
    """读取前 limit 个非空行（去 BOM/空白）；失败返回 []。"""
    lines: List[str] = []
    try:
        with open(path, "rb") as handle:
            for _ in range(limit):
                raw = handle.readline(4096)
                if not raw:
                    break
                if not lines and raw.startswith(b"\xef\xbb\xbf"):
                    raw = raw[3:]
                text = raw.decode("latin-1", errors="replace").strip()
                if text:
                    lines.append(text)
    except OSError:
        return []
    return lines


def read_e00_header(path: str) -> str:
    """读取 E00 第一行（去 BOM/空白）；失败返回空串。"""
    lines = _read_first_lines(path, 1)
    return lines[0] if lines else ""


def detect_e00_kind(path: str) -> Tuple[str, str]:
    """按头部判断 E00 类型，返回 (kind, message)。

    规则：首行必须是 `EXP  <flag>`；flag != 0 为压缩 E00（不支持）；
    第二个非空行是第一个 section 头（如 `ARC  3`、`CL7  2`），
    不在 coverage 段白名单内（如 CL7 符号文件）→ unsupported。
    """
    if not os.path.isfile(path):
        return KIND_ERROR, "文件不存在：%s" % path
    lines = _read_first_lines(path, 5)
    if not lines:
        return KIND_ERROR, "文件为空或无法读取"
    tokens = lines[0].split()
    head = tokens[0].upper() if tokens else ""
    if head != "EXP":
        return (
            KIND_UNSUPPORTED,
            "不是 coverage 类型的 E00（首节：%s），暂不支持" % (head or lines[0][:8]),
        )
    flag = tokens[1] if len(tokens) > 1 else ""
    if flag != "0":
        return (
            KIND_COMPRESSED,
            "压缩的 E00（EXP  %s）暂不支持；请先用 e00compr（e00conv）解压为 EXP  0 后再转换" % flag,
        )
    section = ""
    if len(lines) > 1 and lines[1].split():
        section = lines[1].split()[0].upper()
    if section not in _COVERAGE_SECTION_NAMES:
        return (
            KIND_UNSUPPORTED,
            "不是 coverage 类型的 E00（首节：%s），暂不支持" % (section or (lines[1][:8] if len(lines) > 1 else "")),
        )
    return KIND_COVERAGE, ""


def geom_type_name(gtype: int) -> str:
    """OGR 几何类型 → 简短名字。"""
    try:
        flat = ogr.GT_Flatten(gtype)
    except Exception:
        flat = gtype
    return _GEOM_NAMES.get(flat, ogr.GeometryTypeToName(gtype) or "Unknown")


def sanitize_layer_filename(layer_name: str) -> str:
    """把图层名安全化为文件名片段（替换 Windows 非法字符）。"""
    chars = []
    for ch in layer_name:
        if ch in _BAD_FILENAME_CHARS or ord(ch) < 32:
            chars.append("_")
        else:
            chars.append(ch)
    text = "".join(chars).strip()
    return text or "layer"


def output_path_for(e00_path: str, out_dir: str, layer_name: str) -> str:
    """输出 SHP 路径：<out_dir>/<e00基名>_<图层名>.shp。"""
    base = os.path.splitext(os.path.basename(e00_path))[0]
    return os.path.join(out_dir, "%s_%s.shp" % (base, sanitize_layer_filename(layer_name)))


def _remove_shapefile_sidecars(shp_path: str) -> None:
    """删除 shapefile 全套 sidecar（存在才删，忽略单文件删除错误）。"""
    stem = os.path.splitext(shp_path)[0]
    for ext in _SHP_SIDECAR_EXTS:
        candidate = stem + ext
        try:
            if os.path.exists(candidate):
                os.remove(candidate)
        except OSError:
            pass


def _delete_existing(shp_path: str) -> None:
    """删除已存在的 shapefile（先走 OGR 驱动，再手工清 sidecar）。"""
    driver = ogr.GetDriverByName(SHP_DRIVER_NAME)
    if driver is not None:
        try:
            if os.path.exists(shp_path):
                driver.DeleteDataSource(shp_path)
        except Exception:
            pass
    _remove_shapefile_sidecars(shp_path)


def _ogr_open(path: str):
    """ogr.Open 包装：无论 GDAL 是否启用 Python 异常（QGIS GUI 里 UseExceptions=1），
    失败都返回 None，不向上抛。"""
    try:
        return ogr.Open(path, 0)
    except Exception:
        return None


# ────────────────────────────── 探测 ──────────────────────────────


def inspect_e00(path: str) -> E00Inspect:
    """探测 E00 文件：类型 + 图层列表（名称/几何类型/要素数）。"""
    kind, message = detect_e00_kind(path)
    if kind != KIND_COVERAGE:
        return E00Inspect(path=path, kind=kind, message=message)

    gdal.ErrorReset()
    ds = _ogr_open(path)
    if ds is None:
        return E00Inspect(
            path=path,
            kind=KIND_ERROR,
            message="GDAL 无法打开：%s" % (gdal.GetLastErrorMsg() or "未知错误"),
        )

    layers: List[LayerInfo] = []
    try:
        for i in range(ds.GetLayerCount()):
            lyr = ds.GetLayerByIndex(i)
            try:
                count = int(lyr.GetFeatureCount())
            except Exception:
                count = -1
            layers.append(
                LayerInfo(
                    name=lyr.GetName(),
                    geom_type=geom_type_name(lyr.GetGeomType()),
                    feature_count=count,
                )
            )
    finally:
        ds = None

    if not layers:
        return E00Inspect(path=path, kind=KIND_UNSUPPORTED, message="E00 内没有可转换的图层")
    return E00Inspect(path=path, kind=KIND_COVERAGE, message="", layers=layers)


# ────────────────────────────── 转换 ──────────────────────────────


def _convert_one_layer(
    src_layer,
    out_path: str,
    layer_name: str,
    layer_result: LayerResult,
    layer_index: int,
    total_layers: int,
    progress_cb: Optional[Callable[[float], None]],
    cancel_cb: Optional[Callable[[], bool]],
) -> bool:
    """把一个 OGR 图层写成 Shapefile。成功返回 True；失败/取消返回 False（结果写进 layer_result）。"""
    driver = ogr.GetDriverByName(SHP_DRIVER_NAME)
    if driver is None:
        layer_result.message = "GDAL 缺少 ESRI Shapefile 驱动"
        return False

    src_defn = src_layer.GetLayerDefn()
    srs = src_layer.GetSpatialRef()
    gtype = src_layer.GetGeomType()

    gdal.ErrorReset()
    try:
        dst_ds = driver.CreateDataSource(out_path)
    except Exception:
        dst_ds = None
    if dst_ds is None:
        layer_result.message = "无法创建输出文件：%s" % (gdal.GetLastErrorMsg() or "未知错误")
        return False

    try:
        dst_layer = dst_ds.CreateLayer(layer_name, srs, gtype, options=["ENCODING=" + SHP_ENCODING])
    except Exception:
        dst_layer = None
    if dst_layer is None:
        layer_result.message = "无法创建图层：%s" % (gdal.GetLastErrorMsg() or "未知错误")
        dst_ds = None
        return False

    # 字段：复制类型/宽度/精度（字段名交给 OGR 处理 Shapefile 的 10 字符限制）。
    # Shapefile 不支持的类型（如 IntegerList —— CNT.LabelIds / PAL.ArcIds）→ 跳过并记录，不因此失败。
    # 注意：QGIS GUI 进程里 ogr.UseExceptions() 默认为 1，CreateField 会抛异常而不是返回非 0，
    # 所以必须 try/except 包住（真实 QGIS 冒烟：CNT/PAL 两层曾因此整层失败）。
    field_map = []  # [(src_index, dst_index)]
    for i in range(src_defn.GetFieldCount()):
        fd = src_defn.GetFieldDefn(i)
        new_fd = ogr.FieldDefn(fd.GetName(), fd.GetType())
        try:
            new_fd.SetWidth(fd.GetWidth())
            new_fd.SetPrecision(fd.GetPrecision())
        except Exception:
            pass
        gdal.ErrorReset()
        try:
            rc = dst_layer.CreateField(new_fd)
        except Exception:
            rc = -1
        if rc != 0:
            layer_result.skipped_fields.append(fd.GetName())
            continue
        field_map.append((i, len(field_map)))

    dst_defn = dst_layer.GetLayerDefn()
    layer_result.fields = [dst_defn.GetFieldDefn(i).GetName() for i in range(dst_defn.GetFieldCount())]

    try:
        total = int(src_layer.GetFeatureCount())
    except Exception:
        total = 0

    def _tick(count_done: int) -> None:
        if progress_cb is None:
            return
        inner = (count_done / total) if total > 0 else 0.0
        try:
            progress_cb(max(0.0, min(1.0, (layer_index + inner) / total_layers)))
        except Exception:
            pass

    src_layer.ResetReading()
    count = 0
    last_tick = time.time()
    while True:
        if cancel_cb is not None and cancel_cb():
            layer_result.status = STATUS_CANCELLED
            layer_result.message = "用户取消"
            dst_ds = None
            return False

        feat = src_layer.GetNextFeature()
        if feat is None:
            break

        new_feat = ogr.Feature(dst_defn)
        geom = feat.GetGeometryRef()
        if geom is not None:
            new_feat.SetGeometry(geom)
        for src_i, dst_i in field_map:
            try:
                if feat.IsFieldSetAndNotNull(src_i):
                    new_feat.SetField(dst_i, feat.GetField(src_i))
            except Exception:
                pass

        try:
            rc = dst_layer.CreateFeature(new_feat)
        except Exception as exc:
            layer_result.message = "写入要素失败（第 %d 个）：%s" % (
                count + 1,
                exc or gdal.GetLastErrorMsg() or "未知错误",
            )
            dst_ds = None
            return False
        if rc != 0:
            layer_result.message = "写入要素失败（第 %d 个）：%s" % (
                count + 1,
                gdal.GetLastErrorMsg() or "未知错误",
            )
            dst_ds = None
            return False
        new_feat = None
        feat = None
        count += 1

        now = time.time()
        if now - last_tick >= 0.2:
            last_tick = now
            _tick(count)

    # 关闭并落盘
    dst_ds = None

    # 回读校验：重新打开输出，确认要素数一致
    gdal.ErrorReset()
    check_ds = _ogr_open(out_path)
    if check_ds is None:
        layer_result.message = "回读校验失败：无法打开输出文件"
        return False
    try:
        check_layer = check_ds.GetLayerByIndex(0)
        check_count = int(check_layer.GetFeatureCount()) if check_layer is not None else -1
    except Exception:
        check_count = -1
    finally:
        check_ds = None
    if check_count != count:
        layer_result.message = "回读校验失败：写入 %d 要素，回读 %d 要素" % (count, check_count)
        return False

    layer_result.feature_count = count
    _tick(count)
    return True


def convert_e00(
    path: str,
    out_dir: str,
    layer_names: Optional[List[str]] = None,
    overwrite: bool = False,
    progress_cb: Optional[Callable[[float], None]] = None,
    cancel_cb: Optional[Callable[[], bool]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> E00Result:
    """把一个 E00 文件的选中图层转换为 Shapefile。

    layer_names=None 表示全部图层；progress_cb 接收 0..1；cancel_cb 返回 True 表示取消。
    """
    start = time.time()
    result = E00Result(path=path, kind=KIND_ERROR)

    def _log(msg: str) -> None:
        if log_cb is not None:
            try:
                log_cb(msg)
            except Exception:
                pass

    def _progress(frac: float) -> None:
        if progress_cb is not None:
            try:
                progress_cb(max(0.0, min(1.0, frac)))
            except Exception:
                pass

    kind, message = detect_e00_kind(path)
    result.kind = kind
    if kind != KIND_COVERAGE:
        result.message = message
        result.elapsed = time.time() - start
        return result

    gdal.ErrorReset()
    src_ds = _ogr_open(path)
    if src_ds is None:
        result.kind = KIND_ERROR
        result.message = "GDAL 无法打开：%s" % (gdal.GetLastErrorMsg() or "未知错误")
        result.elapsed = time.time() - start
        return result

    try:
        src_layers = [src_ds.GetLayerByIndex(i) for i in range(src_ds.GetLayerCount())]
        if layer_names is None:
            selected = list(src_layers)
        else:
            wanted = set(layer_names)
            selected = [lyr for lyr in src_layers if lyr.GetName() in wanted]

        if not selected:
            result.message = "没有选中的图层"
            result.elapsed = time.time() - start
            return result

        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            result.message = "无法创建输出目录：%s" % exc
            result.elapsed = time.time() - start
            return result

        total_layers = len(selected)
        cancelled = False
        for li, src_layer in enumerate(selected):
            layer_name = src_layer.GetName()
            out_path = output_path_for(path, out_dir, layer_name)
            layer_result = LayerResult(layer_name=layer_name, out_path=out_path)
            result.layers.append(layer_result)

            if cancel_cb is not None and cancel_cb():
                cancelled = True
                layer_result.status = STATUS_CANCELLED
                layer_result.message = "用户取消"
                break

            if os.path.exists(out_path):
                if not overwrite:
                    layer_result.status = STATUS_SKIPPED_EXISTS
                    layer_result.message = "目标已存在（未勾选覆盖）"
                    _log("跳过 %s：%s" % (layer_name, layer_result.message))
                    _progress((li + 1) / total_layers)
                    continue
                _delete_existing(out_path)
                if os.path.exists(out_path):
                    layer_result.status = STATUS_FAILED
                    layer_result.message = "无法删除已存在的同名文件"
                    _log("失败 %s：%s" % (layer_name, layer_result.message))
                    continue

            try:
                ok = _convert_one_layer(
                    src_layer, out_path, layer_name, layer_result,
                    li, total_layers, progress_cb, cancel_cb,
                )
            except Exception as exc:  # 防御：OGR 运行时异常
                ok = False
                layer_result.status = STATUS_FAILED
                layer_result.message = "转换异常：%s" % exc

            if ok:
                layer_result.status = STATUS_OK
                _log("完成 %s：%d 要素 → %s" % (layer_name, layer_result.feature_count, os.path.basename(out_path)))
                continue

            if layer_result.status == STATUS_CANCELLED:
                cancelled = True
                _delete_existing(out_path)
                _log("取消 %s" % layer_name)
                break

            layer_result.status = STATUS_FAILED
            _delete_existing(out_path)
            _log("失败 %s：%s" % (layer_name, layer_result.message))

        n_ok = sum(1 for item in result.layers if item.status == STATUS_OK)
        n_skip = sum(1 for item in result.layers if item.status == STATUS_SKIPPED_EXISTS)
        n_fail = sum(1 for item in result.layers if item.status == STATUS_FAILED)
        if cancelled:
            result.ok = False
            result.message = "已取消"
        elif n_fail:
            result.ok = False
            result.message = "%d 层失败" % n_fail
        elif n_ok and n_skip:
            result.ok = True
            result.message = "%d 层成功，%d 层已存在跳过" % (n_ok, n_skip)
        elif n_ok:
            result.ok = True
            result.message = "%d 层成功" % n_ok
        elif n_skip:
            result.ok = True
            result.message = "全部已存在，跳过（未勾选覆盖）"
        else:
            result.ok = False
            result.message = "没有生成任何文件"
        return result
    finally:
        src_ds = None
        result.elapsed = time.time() - start
