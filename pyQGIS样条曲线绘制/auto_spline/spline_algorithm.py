# -*- coding: utf-8 -*-
"""纯 Python Catmull-Rom 样条算法模块（零 QGIS 依赖）。

实现向心 Catmull-Rom 插值（alpha=0.5），支持固定段数与固定弧长间距两种采样模式，
以及开放曲线与闭合曲线。所有函数只使用 Python 标准库。
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

Point = Tuple[float, float]

_ALPHA = 0.5
_MIN_T = 1e-12


def _distance(p: Point, q: Point) -> float:
    """两点欧氏距离。"""
    return math.hypot(p[0] - q[0], p[1] - q[1])


def _dedupe(nodes: Sequence[Point], eps: float = 1e-12) -> List[Point]:
    """删除连续重复节点。"""
    out: List[Point] = []
    for node in nodes:
        if not out or _distance(out[-1], node) > eps:
            out.append((float(node[0]), float(node[1])))
    return out


def _knot_times(p0: Point, p1: Point, p2: Point, p3: Point) -> Tuple[float, float, float, float]:
    """Barry-Goldman 节点时刻（向心参数化 alpha=0.5）。"""
    def interval(a: Point, b: Point) -> float:
        d = _distance(a, b) ** _ALPHA
        return d if d > _MIN_T else 1.0

    t0 = 0.0
    t1 = t0 + interval(p0, p1)
    t2 = t1 + interval(p1, p2)
    t3 = t2 + interval(p2, p3)
    return t0, t1, t2, t3


def _barry_goldman(
    p0: Point, p1: Point, p2: Point, p3: Point, t: float
) -> Point:
    """向心 Catmull-Rom 单段求值（Barry-Goldman 嵌套形式）。

    t 为 [t1, t2] 区间内的全局参数；此处传入归一化到 [0,1] 的局部参数。
    """
    t0, t1, t2, t3 = _knot_times(p0, p1, p2, p3)
    u = t1 + (t2 - t1) * max(0.0, min(1.0, t))

    def lerp(a: Point, b: Point, ta: float, tb: float) -> Point:
        if abs(tb - ta) < _MIN_T:
            return a
        w = (u - ta) / (tb - ta)
        return (a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w)

    a1 = lerp(p0, p1, t0, t1)
    a2 = lerp(p1, p2, t1, t2)
    a3 = lerp(p2, p3, t2, t3)
    b1 = lerp(a1, a2, t0, t2)
    b2 = lerp(a2, a3, t1, t3)
    return lerp(b1, b2, t1, t2)


def _phantom(nodes: List[Point], closed: bool) -> List[Point]:
    """为开放曲线添加端点虚拟控制点；闭合曲线只需环绕索引。"""
    if closed:
        return nodes
    if len(nodes) < 2:
        return nodes
    first, second = nodes[0], nodes[1]
    last, prev = nodes[-1], nodes[-2]
    p0 = (first[0] * 2 - second[0], first[1] * 2 - second[1])
    p3 = (last[0] * 2 - prev[0], last[1] * 2 - prev[1])
    return [p0] + nodes + [p3]


def _segment_points(nodes: List[Point], closed: bool, samples: int) -> List[List[Point]]:
    """按节间采样，返回每段点列表（含首尾）。"""
    if len(nodes) < 2:
        return []
    ext = _phantom(nodes, closed)
    segments: List[List[Point]] = []
    n = len(nodes)
    seg_count = n if closed else n - 1
    for i in range(seg_count):
        if closed:
            p0 = ext[(i - 1) % n]
            p1, p2 = ext[i % n], ext[(i + 1) % n]
            p3 = ext[(i + 2) % n]
        else:
            p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        seg = []
        for j in range(samples + 1):
            t = j / samples
            seg.append(_barry_goldman(p0, p1, p2, p3, t))
        segments.append(seg)
    return segments


def _join_segments(segments: List[List[Point]]) -> List[Point]:
    """拼接段列表，去掉接缝处重复点。"""
    if not segments:
        return []
    out = list(segments[0])
    for seg in segments[1:]:
        out.extend(seg[1:])
    return out


def _resample_by_spacing(points: List[Point], spacing: float) -> List[Point]:
    """按弧长等距重采样；保证首尾点保留。"""
    if len(points) < 2 or spacing <= 0 or not math.isfinite(spacing):
        return list(points)
    out = [points[0]]
    carry = 0.0
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        seg_len = _distance(a, b)
        if seg_len < _MIN_T:
            continue
        target = spacing - carry
        while target <= seg_len:
            w = target / seg_len
            out.append((a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w))
            target += spacing
        carry = (carry + seg_len) % spacing
    if _distance(out[-1], points[-1]) > 1e-9:
        out.append(points[-1])
    return out


def interpolate_nodes(
    nodes: Sequence[Point],
    mode: str,
    value: float,
    closed: bool = False,
) -> List[Point]:
    """对输入节点做 Catmull-Rom 插值并返回离散点列。

    Args:
        nodes: 输入节点序列，至少 2 点（闭合时至少 3 点）。
        mode: ``"fixed_count"``（value 为每节间段数）或 ``"fixed_spacing"``
            （value 为弧长间距，地图单位）。
        value: 采样参数；必须先由调用方按模式校验范围。
        closed: 是否闭合（首尾自动连接）。

    Returns:
        离散点列；节点不足时返回空列表。
    """
    clean = _dedupe(nodes)
    if closed and len(clean) >= 3 and _distance(clean[0], clean[-1]) <= 1e-12:
        clean = clean[:-1]
    if len(clean) < 2:
        return []
    if closed and len(clean) < 3:
        return []

    if mode == "fixed_count":
        count = int(round(value))
        if count < 1:
            count = 1
        segments = _segment_points(clean, closed, count)
        return _join_segments(segments)

    if mode == "fixed_spacing":
        dense_segments = _segment_points(clean, closed, 40)
        dense = _join_segments(dense_segments)
        return _resample_by_spacing(dense, float(value))

    raise ValueError("unknown sample mode: %s" % mode)
