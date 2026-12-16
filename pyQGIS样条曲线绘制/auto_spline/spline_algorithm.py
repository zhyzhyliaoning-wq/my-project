# -*- coding: utf-8 -*-
"""纯 Python 样条算法模块（零 QGIS 依赖）。

- 固定段数 / 固定弧长间距模式：向心 Catmull-Rom 插值（alpha=0.5）。
- 自适应模式：三次均匀 B 样条（节点作控制点，开放曲线端点夹持、闭合曲线循环），
  按最大弦高误差 tolerance 自适应离散：曲率大处加密、曲率小处抽稀到最少点。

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
_DUPLICATE_POINT_EPS = 1e-12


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
# 自适应模式：三次均匀 B 样条 + 弦高容差离散
# ---------------------------------------------------------------------------


def _bspline_value(
    q0: Point, q1: Point, q2: Point, q3: Point, t: float
) -> Point:
    """三次均匀 B 样条单跨度求值（t ∈ [0, 1]，节点作控制点）。"""
    t2 = t * t
    t3 = t2 * t
    b0 = (1.0 - t) ** 3 / 6.0
    b1 = (3.0 * t3 - 6.0 * t2 + 4.0) / 6.0
    b2 = (-3.0 * t3 + 3.0 * t2 + 3.0 * t + 1.0) / 6.0
    b3 = t3 / 6.0
    return (
        b0 * q0[0] + b1 * q1[0] + b2 * q2[0] + b3 * q3[0],
        b0 * q0[1] + b1 * q1[1] + b2 * q2[1] + b3 * q3[1],
    )


def _bspline_spans(
    nodes: List[Point], closed: bool
) -> List[Tuple[Point, Point, Point, Point]]:
    """返回每个三次均匀 B 样条跨度使用的 4 个控制点。

    开放曲线：首末控制点各重复两次（端点夹持），曲线从首节点出发、到末节点结束；
    闭合曲线：控制点首尾环绕（循环索引），首尾闭合。
    """
    if closed:
        n = len(nodes)
        return [
            (nodes[(i - 1) % n], nodes[i], nodes[(i + 1) % n], nodes[(i + 2) % n])
            for i in range(n)
        ]
    first, last = nodes[0], nodes[-1]
    ext: List[Point] = [first, first] + list(nodes) + [last, last]
    return [
        (ext[i], ext[i + 1], ext[i + 2], ext[i + 3])
        for i in range(len(ext) - 3)
    ]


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
    """对单个 B 样条跨度做稠密采样，使采样折线对曲线的偏差可忽略。"""
    q0, q1, q2, q3 = span
    eps = tolerance * _ADAPTIVE_DENSE_TOL_RATIO
    count = _ADAPTIVE_DENSE_MIN
    while True:
        pts = [
            _bspline_value(q0, q1, q2, q3, j / count)
            for j in range(count + 1)
        ]
        worst = 0.0
        for j in range(count):
            a, b = pts[j], pts[j + 1]
            for frac in _ADAPTIVE_CHECK_FRACTIONS:
                probe = _bspline_value(q0, q1, q2, q3, (j + frac) / count)
                d = _point_segment_distance(probe, a, b)
                if d > worst:
                    worst = d
            if worst > eps:
                break
        if worst <= eps or count >= _ADAPTIVE_DENSE_MAX:
            return pts
        count *= 2


def _bspline_dense_points(
    nodes: List[Point], closed: bool, tolerance: float
) -> List[Point]:
    """整条 B 样条曲线的稠密采样折线（闭合时首尾点严格相等）。"""
    out: List[Point] = []
    for idx, span in enumerate(_bspline_spans(nodes, closed)):
        pts = _span_dense_points(span, tolerance)
        if idx == 0:
            out.extend(pts)
        else:
            out.extend(pts[1:])
    if closed and out:
        out[-1] = out[0]
    return out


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


def _rdp_ring(points: List[Point], tolerance: float) -> List[Point]:
    """闭合环的 Douglas-Peucker：以距起点最远的点把环分成两段分别抽稀。"""
    n = len(points)
    if n < 4:
        return list(points)
    start = points[0]
    far_idx = 1
    far_dist = -1.0
    for k in range(1, n - 1):
        d = _distance(points[k], start)
        if d > far_dist:
            far_dist = d
            far_idx = k
    if far_dist <= 0.0:
        return [start]
    chain1 = _rdp(points[: far_idx + 1], tolerance)
    chain2 = _rdp(points[far_idx:], tolerance)
    out = chain1[:-1] + chain2
    cleaned: List[Point] = [out[0]]
    for p in out[1:]:
        if _distance(p, cleaned[-1]) > _DUPLICATE_POINT_EPS:
            cleaned.append(p)
    if len(cleaned) > 1 and _distance(cleaned[0], cleaned[-1]) > _DUPLICATE_POINT_EPS:
        cleaned.append(cleaned[0])
    else:
        cleaned[-1] = cleaned[0]
    return cleaned


def _adaptive_curve_points(
    nodes: List[Point], closed: bool, tolerance: float
) -> List[Point]:
    """三次均匀 B 样条 + 弦高容差自适应离散。

    tolerance 为输出折线相对 B 样条曲线的最大允许弦高误差（地图单位）。
    """
    try:
        tol = float(tolerance)
    except (TypeError, ValueError):
        raise ValueError("adaptive tolerance must be a positive number")
    if not math.isfinite(tol) or tol <= 0.0:
        raise ValueError("adaptive tolerance must be > 0")

    dense = _bspline_dense_points(nodes, closed, tol)
    rdp_tol = tol * _ADAPTIVE_RDP_TOL_FACTOR
    if closed:
        return _rdp_ring(dense, rdp_tol)

    out = _rdp(dense, rdp_tol)
    cleaned: List[Point] = [out[0]]
    for p in out[1:]:
        if _distance(p, cleaned[-1]) > _DUPLICATE_POINT_EPS:
            cleaned.append(p)
    # 开放曲线端点严格等于首末点击节点（消除浮点误差）
    cleaned[0] = (float(nodes[0][0]), float(nodes[0][1]))
    cleaned[-1] = (float(nodes[-1][0]), float(nodes[-1][1]))
    return cleaned


def interpolate_nodes(
    nodes: Sequence[Point],
    mode: str,
    value: float,
    closed: bool = False,
) -> List[Point]:
    """对输入节点做样条插值/平滑并返回离散点列。

    Args:
        nodes: 输入节点序列，至少 2 点（闭合时至少 3 点）。
        mode: ``"adaptive"``（三次均匀 B 样条 + 弦高容差自适应离散，value 为
            最大弦高误差 tolerance，地图单位）；``"fixed_count"``（向心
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
