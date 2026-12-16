# -*- coding: utf-8 -*-
"""纯 Python 样条算法模块（零 QGIS 依赖）。

- 固定段数 / 固定弧长间距模式：向心 Catmull-Rom 插值（alpha=0.5，Barry-Goldman）。
- 自适应模式：同一向心 Catmull-Rom，但以三次埃尔米特形式求值（严格经过全部点击
  节点），切线加防尖角外鼓修正（尖角夹角衰减、切线模长钳位、自然端点边界）；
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

# 自适应模式重采样参数：稠密采样误差 ≤ tolerance * 0.05，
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
# 自适应模式：向心 Catmull-Rom（三次埃尔米特，插值型，严格过全部点击节点）
#   + 防尖角外鼓切线修正（夹角衰减 / 模长钳位 / 自然端点边界）
#   + 分弧段弦高容差重采样
# ---------------------------------------------------------------------------

# 防外鼓修正参数：
# - 相邻弦转向角 > 90°（cosθ<0）时切线模长乘 (1 + cosθ)；90° 时为 1，180° 时趋 0。
# - 节点切线长度（两侧弧段归一化切线的较大者）≤ 1.2 × 相邻较短弦长。
_OVERSHOOT_ANGLE_COS = 0.0
_OVERSHOOT_TANGENT_CLAMP = 1.2


def _centripetal_intervals(nodes: List[Point], closed: bool) -> List[float]:
    """向心参数化（α=0.5）相邻节点间参数增量 h_i = |P_{i+1}-P_i|^0.5。"""
    n = len(nodes)
    count = n if closed else n - 1
    return [
        _distance(nodes[i], nodes[(i + 1) % n]) ** _ALPHA for i in range(count)
    ]


def _catmull_rom_derivatives(
    nodes: List[Point], closed: bool, intervals: List[float]
) -> List[Point]:
    """向心 Catmull-Rom 在节点处对向心参数 u 的导数 D_i（与 Barry-Goldman 等价）。

    内部节点：D_i = [(P_i-P_{i-1})/h_{i-1}·h_i + (P_{i+1}-P_i)/h_i·h_{i-1}] / (h_{i-1}+h_i)。
    开放曲线首尾节点先取相邻弦方向 D=(P1-P0)/h（随后由自然端点边界覆盖）。
    """
    n = len(nodes)
    derivs: List[Point] = [(0.0, 0.0)] * n

    def interior(i: int) -> Point:
        prev_i = (i - 1) % n
        next_i = (i + 1) % n
        prev = nodes[prev_i]
        cur = nodes[i]
        nxt = nodes[next_i]
        dprev = intervals[prev_i]
        dnext = intervals[i]
        ax = (cur[0] - prev[0]) / dprev
        ay = (cur[1] - prev[1]) / dprev
        bx = (nxt[0] - cur[0]) / dnext
        by = (nxt[1] - cur[1]) / dnext
        return (
            (ax * dnext + bx * dprev) / (dprev + dnext),
            (ay * dnext + by * dprev) / (dprev + dnext),
        )

    if closed:
        for i in range(n):
            derivs[i] = interior(i)
        return derivs

    derivs[0] = (
        (nodes[1][0] - nodes[0][0]) / intervals[0],
        (nodes[1][1] - nodes[0][1]) / intervals[0],
    )
    derivs[n - 1] = (
        (nodes[n - 1][0] - nodes[n - 2][0]) / intervals[n - 2],
        (nodes[n - 1][1] - nodes[n - 2][1]) / intervals[n - 2],
    )
    for i in range(1, n - 1):
        derivs[i] = interior(i)
    return derivs


def _attenuate_sharp_corners(
    nodes: List[Point], closed: bool, derivs: List[Point]
) -> List[Point]:
    """防外鼓修正 1——尖角夹角衰减。

    相邻两段弦的转向角 > 90°（cosθ < 0）时，按夹角余弦衰减该节点切线模长：
    乘系数 (1 + cosθ)（90° 时不衰减为 1，越接近 180° 越趋近 0）。
    """
    n = len(nodes)
    out = list(derivs)
    for i in range(n):
        if not closed and (i == 0 or i == n - 1):
            continue
        prev = nodes[(i - 1) % n]
        cur = nodes[i]
        nxt = nodes[(i + 1) % n]
        ax, ay = cur[0] - prev[0], cur[1] - prev[1]
        bx, by = nxt[0] - cur[0], nxt[1] - cur[1]
        la = math.hypot(ax, ay)
        lb = math.hypot(bx, by)
        if la <= _MIN_T or lb <= _MIN_T:
            continue
        cos_theta = (ax * bx + ay * by) / (la * lb)
        if cos_theta < _OVERSHOOT_ANGLE_COS:
            factor = 1.0 + cos_theta
            out[i] = (out[i][0] * factor, out[i][1] * factor)
    return out


def _clamp_tangent_lengths(
    nodes: List[Point], closed: bool, intervals: List[float], derivs: List[Point]
) -> List[Point]:
    """防外鼓修正 2——切线模长钳位（Tangent Clamping）。

    节点切线长度（该节点在相邻弧段归一化参数下的切线，取两侧较大者）
    不超过 1.2 × 相邻较短弦长，避免长短边交替时短边侧向外鼓包。
    """
    n = len(nodes)
    out = list(derivs)
    for i in range(n):
        if closed:
            lprev = _distance(nodes[(i - 1) % n], nodes[i])
            lnext = _distance(nodes[i], nodes[(i + 1) % n])
            bound = _OVERSHOOT_TANGENT_CLAMP * min(lprev, lnext)
            ref_h = max(intervals[(i - 1) % n], intervals[i])
        elif i == 0:
            bound = _OVERSHOOT_TANGENT_CLAMP * _distance(nodes[0], nodes[1])
            ref_h = intervals[0]
        elif i == n - 1:
            bound = _OVERSHOOT_TANGENT_CLAMP * _distance(nodes[n - 2], nodes[n - 1])
            ref_h = intervals[n - 2]
        else:
            lprev = _distance(nodes[i - 1], nodes[i])
            lnext = _distance(nodes[i], nodes[i + 1])
            bound = _OVERSHOOT_TANGENT_CLAMP * min(lprev, lnext)
            ref_h = max(intervals[i - 1], intervals[i])
        length = math.hypot(out[i][0], out[i][1]) * ref_h
        if length > bound and length > _MIN_T:
            scale = bound / length
            out[i] = (out[i][0] * scale, out[i][1] * scale)
    return out


def _span_hermite_tangents(
    nodes: List[Point], closed: bool
) -> List[Tuple[Point, Point]]:
    """每个弧段两端的三次埃尔米特切线 (m_start, m_end)，关于弧段归一化参数 s∈[0,1]。

    流程：向心 Catmull-Rom 基础切线 → 尖角夹角衰减 → 模长钳位
    → 开放曲线首尾改为自然三次样条边界切线（H''(0)=0 / H''(1)=0）。
    """
    n = len(nodes)
    intervals = _centripetal_intervals(nodes, closed)
    derivs = _catmull_rom_derivatives(nodes, closed, intervals)
    derivs = _attenuate_sharp_corners(nodes, closed, derivs)
    derivs = _clamp_tangent_lengths(nodes, closed, intervals, derivs)

    tangents: List[Tuple[Point, Point]] = []
    if closed:
        for i in range(n):
            hi = intervals[i]
            nxt = (i + 1) % n
            tangents.append(
                (
                    (derivs[i][0] * hi, derivs[i][1] * hi),
                    (derivs[nxt][0] * hi, derivs[nxt][1] * hi),
                )
            )
        return tangents

    for i in range(n - 1):
        hi = intervals[i]
        tangents.append(
            (
                (derivs[i][0] * hi, derivs[i][1] * hi),
                (derivs[i + 1][0] * hi, derivs[i + 1][1] * hi),
            )
        )

    # 防外鼓修正 3——自然端点边界：首段起点 / 末段终点满足二阶导为 0。
    # 三次埃尔米特 H''(0)=6Δ-4m_s-2m_e=0 → m_s=(3Δ-m_e)/2；末端对称。
    def _clamped(vec: Point, limit: float) -> Point:
        mag = math.hypot(vec[0], vec[1])
        if mag > limit and mag > _MIN_T:
            s = limit / mag
            return (vec[0] * s, vec[1] * s)
        return vec

    m_s, m_e = tangents[0]
    delta0 = (nodes[1][0] - nodes[0][0], nodes[1][1] - nodes[0][1])
    nat_start = (
        (3.0 * delta0[0] - m_e[0]) / 2.0,
        (3.0 * delta0[1] - m_e[1]) / 2.0,
    )
    limit_start = _OVERSHOOT_TANGENT_CLAMP * _distance(nodes[0], nodes[1])
    tangents[0] = (_clamped(nat_start, limit_start), m_e)

    m_s, m_e = tangents[-1]
    delta_n = (nodes[-1][0] - nodes[-2][0], nodes[-1][1] - nodes[-2][1])
    nat_end = (
        (3.0 * delta_n[0] - m_s[0]) / 2.0,
        (3.0 * delta_n[1] - m_s[1]) / 2.0,
    )
    limit_end = _OVERSHOOT_TANGENT_CLAMP * _distance(nodes[-2], nodes[-1])
    tangents[-1] = (m_s, _clamped(nat_end, limit_end))

    return tangents


def _hermite_value(
    p1: Point, p2: Point, m1: Point, m2: Point, t: float
) -> Point:
    """三次埃尔米特插值：H(0)=p1，H(1)=p2，H'(0)=m1，H'(1)=m2。"""
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return (
        h00 * p1[0] + h10 * m1[0] + h01 * p2[0] + h11 * m2[0],
        h00 * p1[1] + h10 * m1[1] + h01 * p2[1] + h11 * m2[1],
    )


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
    p1: Point,
    p2: Point,
    m_start: Point,
    m_end: Point,
    tolerance: float,
) -> List[Point]:
    """对单个三次埃尔米特弧段做稠密采样，使采样折线对弧段的偏差可忽略。

    首尾点严格取弧段两端的原始锚点（p1、p2），消除浮点误差。
    """
    eps = tolerance * _ADAPTIVE_DENSE_TOL_RATIO
    count = _ADAPTIVE_DENSE_MIN
    while True:
        pts = [
            _hermite_value(p1, p2, m_start, m_end, j / count)
            for j in range(count + 1)
        ]
        pts[0] = p1
        pts[-1] = p2
        worst = 0.0
        for j in range(count):
            a, b = pts[j], pts[j + 1]
            for frac in _ADAPTIVE_CHECK_FRACTIONS:
                probe = _hermite_value(p1, p2, m_start, m_end, (j + frac) / count)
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
    """向心 Catmull-Rom（三次埃尔米特插值型样条）+ 防外鼓切线修正 + 分弧段弦高容差重采样。

    - 曲线严格经过全部原始点击节点：所有原始节点原样保留为锚点（坐标不偏移）。
    - 切线经尖角夹角衰减、模长钳位、自然端点边界修正，消除尖角外鼓。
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
    tangents = _span_hermite_tangents(nodes, closed)
    n = len(nodes)
    span_count = n if closed else n - 1
    out: List[Point] = []
    for idx in range(span_count):
        p1 = nodes[idx]
        p2 = nodes[(idx + 1) % n]
        m_start, m_end = tangents[idx]
        dense = _span_dense_points(p1, p2, m_start, m_end, tol)
        pts = _rdp(dense, rdp_tol)
        # 弧段两端严格还原为原始锚点坐标（不偏移）
        pts[0] = p1
        pts[-1] = p2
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
