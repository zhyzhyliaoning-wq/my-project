# -*- coding: utf-8 -*-
"""纯 Python 样条算法模块（零 QGIS 依赖）。

- 固定段数 / 固定弧长间距模式：向心 Catmull-Rom 插值（alpha=0.5）。
- 自适应模式：同一向心 Catmull-Rom 插值型样条（严格经过全部点击节点）；
  保留全部原始点击节点为锚点，仅对相邻节点间弧段按最大弦高误差 tolerance
  自适应重采样：弯道加密、近似直线段只留两端锚点。

所有函数只使用 Python 标准库。
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

Point = Tuple[float, float]

_ALPHA = 0.5
_MIN_T = 1e-12

# 自适应模式内部参数：稠密采样误差 ≤ tolerance * 0.05，
# RDP 抽稀容差取 tolerance * 0.95，两者相加保证总偏差 ≤ tolerance。
_ADAPTIVE_DENSE_MIN = 8
_ADAPTIVE_DENSE_MAX = 1024
_ADAPTIVE_DENSE_TOL_RATIO = 0.05
_ADAPTIVE_RDP_TOL_FACTOR = 0.95
_ADAPTIVE_CHECK_FRACTIONS = (0.25, 0.5, 0.75)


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


# ---------------------------------------------------------------------------
# 自适应模式：向心 Catmull-Rom（插值型，严格过全部点击节点）+ 分弧段弦高容差重采样
# ---------------------------------------------------------------------------


def _cr_span_quads(
    nodes: List[Point], closed: bool
) -> List[Tuple[Point, Point, Point, Point]]:
    """相邻点击节点之间每个样条弧段的 4 个控制点 (p0, p1, p2, p3)。

    p1、p2 为弧段两端锚点（原始点击节点）；开放曲线首末弧段使用镜像虚拟端点。
    闭合曲线：控制点首尾环绕（循环索引）。
    """
    ext = _phantom(nodes, closed)
    n = len(nodes)
    seg_count = n if closed else n - 1
    quads: List[Tuple[Point, Point, Point, Point]] = []
    for i in range(seg_count):
        if closed:
            p0 = ext[(i - 1) % n]
            p1, p2 = ext[i % n], ext[(i + 1) % n]
            p3 = ext[(i + 2) % n]
        else:
            p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        quads.append((p0, p1, p2, p3))
    return quads


def _point_segment_distance(p: Point, a: Point, b: Point) -> float:
    """点到线段的最短距离。"""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-30:
        return _distance(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _span_dense_points(
    span: Tuple[Point, Point, Point, Point], tolerance: float
) -> List[Point]:
    """对单个 Catmull-Rom 弧段做稠密采样，使采样折线对弧段的偏差可忽略。

    首尾点严格取弧段两端的原始锚点（q1、q2），消除浮点误差。
    """
    q0, q1, q2, q3 = span
    eps = tolerance * _ADAPTIVE_DENSE_TOL_RATIO
    count = _ADAPTIVE_DENSE_MIN
    while True:
        pts = [
            _barry_goldman(q0, q1, q2, q3, j / count)
            for j in range(count + 1)
        ]
        pts[0] = q1
        pts[-1] = q2
        worst = 0.0
        for j in range(count):
            a, b = pts[j], pts[j + 1]
            for frac in _ADAPTIVE_CHECK_FRACTIONS:
                probe = _barry_goldman(q0, q1, q2, q3, (j + frac) / count)
                d = _point_segment_distance(probe, a, b)
                if d > worst:
                    worst = d
            if worst > eps:
                break
        if worst <= eps or count >= _ADAPTIVE_DENSE_MAX:
            return pts
        count *= 2


def _rdp(points: Sequence[Point], tolerance: float) -> List[Point]:
    """Douglas-Peucker（迭代栈实现）：保留首尾，偏差大于容差处保留最大偏离点。"""
    n = len(points)
    if n < 3:
        return list(points)
    keep = [False] * n
    keep[0] = True
    keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, b = points[i], points[j]
        max_d = -1.0
        max_k = -1
        for k in range(i + 1, j):
            d = _point_segment_distance(points[k], a, b)
            if d > max_d:
                max_d = d
                max_k = k
        if max_d > tolerance:
            keep[max_k] = True
            stack.append((i, max_k))
            stack.append((max_k, j))
    return [points[k] for k in range(n) if keep[k]]


def _adaptive_curve_points(
    nodes: List[Point], closed: bool, tolerance: float
) -> List[Point]:
    """向心 Catmull-Rom（插值型样条）+ 分弧段弦高容差自适应重采样。

    - 曲线严格经过全部原始点击节点：所有原始节点原样保留为锚点（坐标不偏移）。
    - 仅对相邻点击节点之间的每个弧段按最大弦高误差 tolerance 重采样：
      弯道弧段保留密集过渡点，近似直线弧段只留两端锚点（中间不插点）。
    - tolerance 为输出折线相对插值曲线的最大允许弦高误差（地图单位）。
    """
    try:
        tol = float(tolerance)
    except (TypeError, ValueError):
        raise ValueError("adaptive tolerance must be a positive number")
    if not math.isfinite(tol) or tol <= 0.0:
        raise ValueError("adaptive tolerance must be > 0")

    rdp_tol = tol * _ADAPTIVE_RDP_TOL_FACTOR
    out: List[Point] = []
    for idx, span in enumerate(_cr_span_quads(nodes, closed)):
        dense = _span_dense_points(span, tol)
        pts = _rdp(dense, rdp_tol)
        # 弧段两端严格还原为原始锚点坐标（不偏移）
        pts[0] = span[1]
        pts[-1] = span[2]
        if idx == 0:
            out.extend(pts)
        else:
            out.extend(pts[1:])
    if closed and out:
        out[-1] = out[0]
    return out


def interpolate_nodes(
    nodes: Sequence[Point],
    mode: str,
    value: float,
    closed: bool = False,
) -> List[Point]:
    """对输入节点做样条插值/平滑并返回离散点列。

    Args:
        nodes: 输入节点序列，至少 2 点（闭合时至少 3 点）。
        mode: ``"adaptive"``（向心 Catmull-Rom 插值型样条 + 分弧段弦高容差
            自适应重采样，严格经过全部点击节点，value 为最大弦高误差
            tolerance，地图单位）；``"fixed_count"``（向心
            Catmull-Rom，value 为每节间段数）；``"fixed_spacing"``（向心
            Catmull-Rom，value 为弧长间距，地图单位）。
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

    if mode == "adaptive":
        return _adaptive_curve_points(clean, closed, value)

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
