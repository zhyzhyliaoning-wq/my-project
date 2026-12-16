# -*- coding: utf-8 -*-
"""纯算法回归测试（加载部署目录代码）。

覆盖：过节点、端点、固定段数、弧长间距、闭合、退化几何。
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


NODES = [(0.0, 0.0), (10.0, 5.0), (20.0, -3.0), (30.0, 2.0)]

# T2.1 过节点与端点
pts = alg.interpolate_nodes(NODES, "fixed_count", 10, False)
check("empty input", alg.interpolate_nodes([], "fixed_count", 10, False) == [])
check("single node", alg.interpolate_nodes([(1.0, 1.0)], "fixed_count", 10, False) == [])
check("curve passes all knots", all(
    any(dist(p, k) < 1e-9 for p in pts) for k in NODES
))
check("start point equals first knot", dist(pts[0], NODES[0]) < 1e-9)
check("end point equals last knot", dist(pts[-1], NODES[-1]) < 1e-9)

# T2.2 固定段数：4 节点、每段 10 段 -> 31 点
check("fixed_count point count", len(pts) == 31)

# T2.3 弧长间距：水平直线 3 节点，spacing=10 -> 约 11 点
line = [(0.0, 0.0), (10.0, 0.0), (20.0, 0.0)]
spaced = alg.interpolate_nodes(line, "fixed_spacing", 10.0, False)
check("fixed_spacing count", len(spaced) == 3)
check("fixed_spacing distance", all(
    abs(dist(spaced[i], spaced[i + 1]) - 10.0) < 0.5
    for i in range(len(spaced) - 1)
))
check("fixed_spacing endpoints", dist(spaced[0], line[0]) < 1e-9 and dist(spaced[-1], line[-1]) < 1e-9)

# T2.4 闭合
closed = alg.interpolate_nodes(NODES, "fixed_count", 10, True)
check("closed loop first equals last", dist(closed[0], closed[-1]) < 1e-9)
check("closed loop passes knots", all(
    any(dist(p, k) < 1e-9 for p in closed) for k in NODES
))
check("two-node line", len(alg.interpolate_nodes([(0.0, 0.0), (5.0, 0.0)], "fixed_count", 10, False)) >= 2)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
sys.exit(0 if total > 0 and passed == total else 1)
