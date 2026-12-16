# -*- coding: utf-8 -*-
"""自适应采样（向心 Catmull-Rom 插值型样条 + 分弧段弦高容差重采样）纯算法回归测试。

加载部署目录代码。覆盖：严格过全部点击节点（锚点坐标不偏移、原样保留）、
共线弧段只留锚点、弦高误差 ≤ tolerance、容差控制密度、弯密直疏、闭合环、
非法容差、旧固定段数模式不变。
运行：QGIS Python（见 docs/plugin-dev-guide.md）。
"""
import importlib.util
import math
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QGIS_DISABLE_MESSAGE_HOOK", "1")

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

spec = importlib.util.spec_from_file_location(
    "auto_spline.spline_algorithm", os.path.join(DEPLOY, "spline_algorithm.py")
)
alg = importlib.util.module_from_spec(spec)
sys.modules["auto_spline.spline_algorithm"] = alg
spec.loader.exec_module(alg)

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def point_seg_dist(p, a, b):
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-30:
        return dist(p, a)
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def reference_points(nodes, closed, per_span=512):
    """用高密度采样近似向心 Catmull-Rom 插值曲线，用于弦高误差校验。"""
    pts = []
    for idx, (q0, q1, q2, q3) in enumerate(alg._cr_span_quads(nodes, closed)):
        seg = [alg._barry_goldman(q0, q1, q2, q3, j / per_span)
               for j in range(per_span + 1)]
        seg[0] = q1
        seg[-1] = q2
        pts.extend(seg if idx == 0 else seg[1:])
    if closed and pts:
        pts[-1] = pts[0]
    return pts


def max_deviation(points, polyline):
    md = 0.0
    for p in points:
        best = min(point_seg_dist(p, polyline[i], polyline[i + 1])
                   for i in range(len(polyline) - 1))
        if best > md:
            md = best
    return md


# 1. 两个节点：直线，仅首末两点
two = alg.interpolate_nodes([(0.0, 0.0), (10.0, 0.0)], "adaptive", 0.05, False)
check("2 nodes -> 2 points", len(two) == 2)
check("2 nodes endpoints exact", two[0] == (0.0, 0.0) and two[1] == (10.0, 0.0))

# 2. 共线多节点：全部点击节点原样保留为锚点，不插入额外点
collinear = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0), (30.0, 0.0), (40.0, 0.0)]
col = alg.interpolate_nodes(collinear, "adaptive", 0.05, False)
check("collinear keeps anchors only (no extra points)", col == collinear)

# 3. 严格过点：直角拐弯的所有点击节点精确出现在结果中（不偏移）
L = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0)]
r = alg.interpolate_nodes(L, "adaptive", 0.05, False)
check("L start equals first node", r[0] == (0.0, 0.0))
check("L end equals last node", r[-1] == (20.0, 20.0))
check("L strictly passes all clicked nodes (exact)", all(n in r for n in L))
check("L corner node exact", (20.0, 0.0) in r)
check("L has adaptive dense points", len(r) >= 12)

# 4. 弦高误差 ≤ tolerance（对理想插值曲线）
for tol in (0.5, 0.05, 0.005):
    out = alg.interpolate_nodes(L, "adaptive", tol, False)
    dev = max_deviation(reference_points(L, False), out)
    check("chord error <= tolerance (tol=%s, dev=%.5f)" % (tol, dev), dev <= tol)
    check("all anchors kept at tol=%s" % tol, all(n in out for n in L))

# 5. tolerance 控制点密度：容差越小点越多
counts = [len(alg.interpolate_nodes(L, "adaptive", t, False))
          for t in (0.5, 0.05, 0.005)]
check("smaller tolerance -> more points", counts[0] < counts[1] < counts[2])

# 6. 弯密直疏：共线直线段只留点击锚点，拐弯附近加密
S = [(0.0, 0.0), (50.0, 0.0), (100.0, 0.0), (150.0, 0.0), (150.0, 50.0), (150.0, 100.0)]
rs = alg.interpolate_nodes(S, "adaptive", 0.05, False)
on_straight = [p for p in rs if abs(p[1]) < 1e-6 and 10.0 < p[0] < 140.0]
near_corner = [p for p in rs if dist(p, (150.0, 0.0)) < 50.0]
check("S keeps all anchors", all(n in rs for n in S))
check("straight middle has anchors only", on_straight == [(50.0, 0.0), (100.0, 0.0)])
check("corner area is dense", len(near_corner) >= 12)
check("S endpoints fixed", rs[0] == (0.0, 0.0) and rs[-1] == (150.0, 100.0))

# 7. 弯曲折线：全部点击节点严格保留
W = [(0.0, 0.0), (10.0, 6.0), (20.0, -4.0), (30.0, 3.0), (40.0, 0.0)]
rw = alg.interpolate_nodes(W, "adaptive", 0.05, False)
check("wavy strictly passes all nodes", all(n in rw for n in W))
check("wavy chord error <= tolerance",
      max_deviation(reference_points(W, False), rw) <= 0.05)

# 8. 闭合环：闭合、锚点全保留、误差 ≤ tolerance、容差控制密度
sq = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
ring = alg.interpolate_nodes(sq, "adaptive", 0.05, True)
check("closed ring closed", len(ring) >= 4 and ring[0] == ring[-1])
check("closed ring keeps all anchors", all(n in ring for n in sq))
check("closed ring dense", len(ring) >= 20)
check("closed ring chord error <= tolerance",
      max_deviation(reference_points(sq, True), ring) <= 0.05)
ring_coarse = alg.interpolate_nodes(sq, "adaptive", 0.5, True)
check("closed ring tolerance controls density", len(ring_coarse) < len(ring))
check("closed ring coarse keeps anchors",
      all(n in ring_coarse for n in sq) and ring_coarse[0] == ring_coarse[-1])
# 闭合输入末尾重复首点也能处理
ring_dup = alg.interpolate_nodes(sq + [sq[0]], "adaptive", 0.05, True)
check("closed input with duplicated first point",
      len(ring_dup) == len(ring) and ring_dup[0] == ring_dup[-1])

# 9. 连续重复节点去重
dup = alg.interpolate_nodes([(0.0, 0.0), (0.0, 0.0), (10.0, 0.0)], "adaptive", 0.05, False)
check("duplicate nodes deduped", dup == [(0.0, 0.0), (10.0, 0.0)])

# 10. 非法容差
bad_ok = True
for bad in (0.0, -1.0, float("nan"), float("inf")):
    try:
        alg.interpolate_nodes(L, "adaptive", bad, False)
        bad_ok = False
    except ValueError:
        pass
check("invalid tolerance raises ValueError", bad_ok)

# 11. 节点不足与旧模式不受影响
check("adaptive single node empty",
      alg.interpolate_nodes([(1.0, 1.0)], "adaptive", 0.05, False) == [])
check("adaptive closed two nodes empty",
      alg.interpolate_nodes([(0.0, 0.0), (1.0, 0.0)], "adaptive", 0.05, True) == [])
fixed = alg.interpolate_nodes([(0.0, 0.0), (10.0, 5.0), (20.0, -3.0), (30.0, 2.0)],
                              "fixed_count", 10, False)
check("old fixed_count mode unchanged", len(fixed) == 31)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
sys.exit(0 if total > 0 and passed == total else 1)
