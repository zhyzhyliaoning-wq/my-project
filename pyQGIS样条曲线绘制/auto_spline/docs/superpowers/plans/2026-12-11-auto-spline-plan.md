# 自动样条绘制（auto_spline）实施计划

**Goal:** 实现遵循开发规程的纯自动 Catmull–Rom 样条绘制插件，点击节点即可生成线/面要素，无手动弧度调整。
**Architecture:** 薄 `__init__.py`；主类只管生命周期；纯算法零 QGIS 依赖；QGIS 适配层负责校验/写库；地图工具负责交互；设置对话框持久化两个参数。
**Tech Stack:** QGIS 3.40 / PyQt5 / PyQGIS Python / Python 3.12
**Spec:** `docs/superpowers/specs/2026-12-11-auto-spline-design.md`

## 任务分解

| Task | 内容 | 预计行数 | 测试数 |
|------|------|----------|--------|
| T1 | 规格、计划、文档骨架、规范复制、CLAUDE.md | 250 | 0 |
| T2 | 纯算法 spline_algorithm.py + 单测 | 180 | 10 |
| T3 | 常量/元数据/图标/薄入口 + 最小闭环（按钮加载） | 120 | 2 |
| T4 | QGIS 适配层：图层校验、几何构建、编辑缓冲写入 | 180 | 8 |
| T5 | 地图工具：状态机、预览、吸附、键盘语义 | 300 | 6 |
| T6 | 设置对话框 + 主类生命周期整合 | 200 | 4 |
| T7 | 部署、回归、文档收尾 | 100 | 6 |

## Task 1: 文档骨架

**Files:** Create `D:\claudeAI\pyQGIS样条曲线绘制\auto_spline\CLAUDE.md`, `docs/plugin-dev-guide.md`; Copy `docs/PyQGIS开发规范.md` (done).

### T1.1: 建立骨架
- [x] **Step 1: 复制规程到 docs/PyQGIS开发规范.md**
- [x] **Step 2: 写设计规格**
- [x] **Step 3: 写本计划**
- [x] **Step 4: 写 CLAUDE.md 项目特有规则**
- [x] **Step 5: 写 docs/plugin-dev-guide.md 架构说明**

## Task 2: 纯算法（TDD）

**Files:** Create `auto_spline/spline_algorithm.py`, `test/test_spline_algorithm.py`.

### T2.1: 节点过曲线与端点
- [x] **Step 1: 写失败测试：4 个节点，断言采样点包含全部输入节点（距离 < 1e-9）**
- [x] **Step 2: 运行 QGIS Python，确认失败（模块不存在）**
- [x] **Step 3: 实现向心 Catmull–Rom 基函数与均匀 t 采样**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 补 docstring**

### T2.2: 固定段数模式
- [x] **Step 1: 写失败测试：5 节点 fixed_count=10，断言每段采样点数为 11（含两端）且总数正确**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现 `sample_fixed_count()`，每段用 [0,1] 上 N 等分 t**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 重构去重逻辑**

### T2.3: 弧长间距模式
- [x] **Step 1: 写失败测试：直线 3 节点，spacing=10，断言相邻采样点距离约 10**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 先高密度采样（每段 ≥ 32），再按累计弧长等距插值**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 加 `math.isfinite` 与上限保护**

### T2.4: 闭合与退化
- [x] **Step 1: 写失败测试：closed=True 首尾点一致；2 节点直线；1 节点空；0 节点空**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现闭合法向控制点环绕与退化分支**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 全量算法测试复跑**

## Task 3: 骨架与最小闭环

**Files:** Create `auto_spline/__init__.py`, `auto_spline/auto_spline.py`, `auto_spline/config_constants.py`, `auto_spline/metadata.txt`, `auto_spline/icon.png`.

### T3.1: 最小可见闭环
- [x] **Step 1: 写测试：薄 `__init__.py` 只有 classFactory；metadata 可 INI 解析且版本为 12 位数字**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 创建 thin entry、metadata、icon、常量与主类空壳（按钮可勾选，点击只弹提示）**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 部署到默认 profile 并重载，确认按钮出现**

## Task 4: QGIS 适配层

**Files:** Create `auto_spline/geometry_adapter.py`, `test/test_geometry_adapter.py`.

### T4.1: 图层校验
- [x] **Step 1: 写失败测试：地理 CRS、Z/M、只读、点图层均被拒绝；投影线/面可编辑层通过**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现 `validate_layer(layer) -> (ok, reason)`，用 `QgsWkbTypes.hasZ/hasM`**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 消息文本集中到 config_constants**

### T4.2: 几何构建与写入
- [x] **Step 1: 写失败测试：点列→ `QgsGeometry.fromPolylineXY` / `fromPolygonXY`，写入 GPKG 后几何有效、字段为默认值**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现 `build_geometry(points, is_polygon)`、`write_feature(layer, geom)`（begin/end/destroy edit command）**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 补无效几何拒绝分支**

## Task 5: 地图工具

**Files:** Create `auto_spline/spline_map_tool.py`, `test/test_map_tool.py`.

### T5.1: 键盘/鼠标状态机
- [x] **Step 1: 写失败测试：模拟加 3 点、Backspace、右键完成、Esc 清空，状态与回调次数正确**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现 `SplineMapTool(QgsMapTool)` 的 canvasReleaseEvent/keyPressEvent 状态机**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 重构状态重置到 `_reset_state()`**

### T5.2: 预览与吸附
- [x] **Step 1: 写失败测试：canvasMoveEvent 更新 rubber band 点数，deactivate 后 scene 无残留 item**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现实时曲线预览、吸附、QTimer 合并、rubber band 清理**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 补节点不足时的提示**

## Task 6: 设置与主类整合

**Files:** Create `auto_spline/settings_dialog.py`; Modify `auto_spline/auto_spline.py`.

### T6.1: 设置对话框
- [x] **Step 1: 写失败测试：默认值、模式切换、数值范围、QSettings 往返**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现模态 QDialog，combo + spin，读写 QSettings**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 设置变更信号连到工具 refresh**

### T6.2: 主类生命周期与信号
- [x] **Step 1: 写失败测试：initGui 幂等、unload 后信号断开、mapToolSet 不递归**
- [x] **Step 2: 运行，确认失败**
- [x] **Step 3: 实现 main class 的 `_connect/_disconnect`、action 状态、工具恢复、延迟创建**
- [x] **Step 4: 运行，确认通过**
- [x] **Step 5: 全部署回归**

## Task 7: 部署与验收

**Files:** Create `deploy.sh`, 更新文档。

### T7.1: 部署与回归
- [x] **Step 1: 写部署脚本（纯 .py，清 __pycache__/.pyd）**
- [x] **Step 2: 执行部署，断言部署目录存在且无 .pyd**
- [x] **Step 3: py_compile 全部源码与部署代码**
- [x] **Step 4: 运行纯算法测试、GPKG 写入测试、部署回归脚本**
- [x] **Step 5: QGIS 中重载验证按钮/激活/取消/绘制无 RuntimeError（如可操作）**

### T7.2: 文档收尾
- [x] **Step 1: 更新 docs/plugin-dev-guide.md 历史变更**
- [x] **Step 2: 写中文使用说明 docs/使用说明.md**
- [x] **Step 3: 更新 spec 状态为已完成**
- [x] **Step 4: 勾选本计划所有完成的 checkbox**
- [x] **Step 5: 交付清单与回滚说明**

## Self-Review

逐条对照 spec 目标/非目标/验证标准，确认：无手动弧度调整、无自动 commit、无 geographic/ZM 支持、无批量转换；所有验证标准有真实命令输出或可判定脚本。
