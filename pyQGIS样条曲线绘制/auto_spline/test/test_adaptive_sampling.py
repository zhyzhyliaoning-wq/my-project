# -*- coding: utf-8 -*-
"""自适应采样（三次均匀 B 样条 + 弦高容差）纯算法回归测试（加载部署目录代码）。

覆盖：端点夹持、共线最少点、拐角削圆（不穿中间节点）、弦高误差 ≤ tolerance、
容差控制密度、拐弯密/直线疏、闭合环、非法容差。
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


def reference_points(nodes, closed, per_span=256):
    """用高密度采样近似 B 样条理想曲线，用于误差校验。"""
    pts = []
    for idx, (q0, q1, q2, q3) in enumerate(alg._bspline_spans(nodes, closed)):
        seg = [alg._bspline_value(q0, q1, q2, q3, j / per_span)
               for j in range(per_span + 1)]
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

# 2. 共线多节点：自动剔除冗余中间点，只剩两端点
collinear = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0), (30.0, 0.0), (40.0, 0.0)]
col = alg.interpolate_nodes(collinear, "adaptive", 0.05, False)
check("collinear -> minimal 2 points", len(col) == 2)
check("collinear endpoints exact", col[0] == (0.0, 0.0) and col[-1] == (40.0, 0.0))

# 3. 直角拐弯：削圆 + 不穿过点击的中间拐点 + 端点固定
L = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0)]
r = alg.interpolate_nodes(L, "adaptive", 0.05, False)
check("L corner has adaptive dense points", len(r) >= 8)
check("L start equals first node", r[0] == (0.0, 0.0))
check("L end equals last node", r[-1] == (20.0, 20.0))
corner_clearance = min(dist((20.0, 0.0), p) for p in r)
check("L corner cut (not through middle node)", corner_clearance > 1.0)

# 4. 弦高误差 ≤ tolerance（对理想 B 样条曲线）
for tol in (0.5, 0.05, 0.005):
    out = alg.interpolate_nodes(L, "adaptive", tol, False)
    ref = reference_points(L, False)
    dev = max_deviation(ref, out)
    check("chord error <= tolerance (tol=%s, dev=%.5f)" % (tol, dev), dev <= tol)

# 5. tolerance 控制点密度：容差越小点越多
counts = [len(alg.interpolate_nodes(L, "adaptive", t, False))
          for t in (0.5, 0.05, 0.005)]
check("smaller tolerance -> more points", counts[0] < counts[1] < counts[2])

# 6. 拐弯处加密、直线段稀疏
S = [(0.0, 0.0), (50.0, 0.0), (100.0, 0.0), (150.0, 0.0), (150.0, 50.0), (150.0, 100.0)]
rs = alg.interpolate_nodes(S, "adaptive", 0.05, False)
on_straight = [p for p in rs if abs(p[1]) < 1e-6 and 10.0 < p[0] < 140.0]
near_corner = [p for p in rs if dist(p, (150.0, 0.0)) < 50.0]
check("straight middle has no redundant points", len(on_straight) == 0)
check("corner area is dense", len(near_corner) >= 12)
check("S endpoints fixed", rs[0] == (0.0, 0.0) and rs[-1] == (150.0, 100.0))

# 7. 闭合环：闭合、误差 ≤ tolerance、容差控制密度
sq = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
ring = alg.interpolate_nodes(sq, "adaptive", 0.05, True)
check("closed ring closed", len(ring) >= 4 and ring[0] == ring[-1])
check("closed ring dense", len(ring) >= 20)
ref_ring = reference_points(sq, True)
check("closed ring chord error <= tolerance",
      max_deviation(ref_ring, ring) <= 0.05)
ring_coarse = alg.interpolate_nodes(sq, "adaptive", 0.5, True)
check("closed ring tolerance controls density", len(ring_coarse) < len(ring))
check("closed ring coarse still closed",
      len(ring_coarse) >= 4 and ring_coarse[0] == ring_coarse[-1])
# 闭合输入末尾重复首点也能处理
ring_dup = alg.interpolate_nodes(sq + [sq[0]], "adaptive", 0.05, True)
check("closed input with duplicated first point", ring_dup[0] == ring_dup[-1])

# 8. 连续重复节点去重
dup = alg.interpolate_nodes([(0.0, 0.0), (0.0, 0.0), (10.0, 0.0)], "adaptive", 0.05, False)
check("duplicate nodes deduped", dup == [(0.0, 0.0), (10.0, 0.0)])

# 9. 非法容差
bad_ok = True
for bad in (0.0, -1.0, float("nan"), float("inf")):
    try:
        alg.interpolate_nodes(L, "adaptive", bad, False)
        bad_ok = False
    except ValueError:
        pass
check("invalid tolerance raises ValueError", bad_ok)

# 10. 节点不足与旧模式不受影响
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
