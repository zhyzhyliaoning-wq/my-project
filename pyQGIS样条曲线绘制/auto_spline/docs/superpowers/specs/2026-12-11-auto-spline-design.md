# 自动样条绘制（auto_spline）设计规格

## 1. 背景与动机

现有参考插件中，BezierEditing 依赖锚点+手柄手动调整弧度，不符合"自动绘制"目标；spline-0.2 与 catmull_digitize-1.1 提供了自动插值思路，但本项目需要从零实现一个遵循现行开发规程的、最小可用的自动样条绘制工具。用户希望：在画布上点击节点 → 工具自动计算 Catmull–Rom 曲线 → 生成线/面要素，全程无需手动调整弧度。

## 2. 目标

1. 提供可勾选工具栏按钮激活绘制地图工具，当前活动图层为可编辑线或面图层。
2. 左键添加节点，右键完成并生成要素，Backspace 撤销上一节点，Esc 取消当前绘制；鼠标移动时显示实时曲线预览并使用项目吸附设置。
3. 使用向心 Catmull–Rom（α=0.5）自动计算曲线，曲线严格经过所有用户节点。
4. 支持两种离散采样模式：固定段数（每节间 N 段）与固定弧长间距（地图单位）；设置对话框用"模式下拉框 + 数值"配置。
5. 线图层生成折线要素，面图层自动闭合生成面要素；写入编辑缓冲，一次 edit command，不自动 commit。
6. 拒绝非投影 CRS、Z/M 图层、无效几何；拒绝时给出明确提示且不写入数据。

## 3. 非目标

- 不实现 Bezier 锚点/手柄等任何手动弧度调整功能。
- 不实现批量转换已有折线为样条的 Processing 算法。
- 不支持 geographic（经纬度）CRS 图层与带 Z/M 维度的图层。
- 不自动调用 `commitChanges()`；不隐式用 `buffer(0)` / `makeValid()` 修复无效几何。
- 不弹出属性表单；字段值全部使用数据提供者默认值。
- 不提供图层下拉选择（使用当前活动图层，避免 RTTI 复杂度）。
- 不暴露 tension α、cusp 尖角、预览颜色/线宽 adjustable 参数（固定为常量）。

## 4. 方案

### 4.1 模块拆分

| 文件 | 职责 | QGIS 依赖 |
|------|------|-----------|
| `__init__.py` | 仅 `classFactory`，延迟导入主插件 | 无（导入时仅函数定义） |
| `auto_spline.py` | 主类：initGui/unload、工具栏 action、设置对话框与地图工具生命周期、信号连接与断开 | 是 |
| `config_constants.py` | 颜色、线宽、默认采样参数、消息文本、元数据类型 | 无 |
| `spline_algorithm.py` | 纯算法：向心 Catmull–Rom 插值、分段采样、闭合处理、弧长重采样 | 无 |
| `geometry_adapter.py` | QGIS 适配：节点列表 ↔ 点几何、图层校验、无效几何判断、写要素到编辑缓冲 | 是 |
| `spline_map_tool.py` | `QgsMapTool`：鼠标/键盘状态机、rubber band 预览、吸附、发起写入 | 是 |
| `settings_dialog.py` | 模式下拉框 + 数值输入的模态设置对话框，QSettings 持久化 | 是 |
| `metadata.txt`, `icon.png` | 插件元数据与图标 | 无 |

### 4.2 数据结构

- `SplineSampleMode` 字符串常量：`"fixed_count"` / `"fixed_spacing"`。
- `Node`：纯 `tuple(float x, float y)`，不引入 NumPy 依赖；内部计算用列表。
- 纯算法函数 `interpolate_nodes(nodes, mode, value, closed) -> list[tuple[float, float]]`：
  - `mode="fixed_count"`：每相邻节点间按参数 `t` 均匀采样 `value` 段。
  - `mode="fixed_spacing"`：先生成高密度 Catmull–Rom 折线，再按弧长每隔 `value` 地图单位取点。
  - `closed=True` 时首尾自动连接；节点数 < 3 时返回直线或空。
- 设置：QSettings 键 `auto_spline/sample_mode`（默认 `fixed_count`）、`auto_spline/sample_value`（默认 10）。

### 4.3 核心流程

1. 用户激活工具栏按钮 → 检查活动图层：矢量、线或面、可编辑、投影 CRS、无 Z/M；任一不满足则提示并拒绝激活。
2. 左键：`canvas.snappingUtils().snapToMap()` 吸附后追加节点（去重：与上一节点距离 < 1e-9 时忽略）；更新 rubber band 曲线预览（含光标临时段）。
3. 鼠标移动：更新光标位置并重绘预览；面图层时预览闭合虚线。
4. Backspace：弹出最后节点并重绘。Esc：清空节点与预览，保持工具激活或恢复上一工具（采用规程：恢复上一 map tool）。
5. 右键：若节点数不足（线 < 2，面 < 3）提示并不写入；否则调用纯算法生成点列，经适配层构建 `QgsGeometry`，校验有效性；有效则包裹 `beginEditCommand`/`endEditCommand` 写入编辑缓冲，失败 `destroyEditCommand()`；不 commit。

### 4.4 信号与状态

- 主类通过统一 `_connect()` 连接 action.toggled、canvas.mapToolSet、项目图层变化（仅用于活动图层状态刷新，不缓存图层对象）、设置变更信号；`unload()` 中逐一 `try/except (TypeError, RuntimeError)` 断开。
- 地图工具状态：`_nodes: list[tuple]`、`_cursor: tuple | None`、`_closed: bool`；`deactivate()` 清理 rubber band（scene().removeItem() 后置空）并重置状态。
- 激活前保存 `canvas.mapTool()`，取消/完成后恢复；`_active_tool_key=None` 先于清理设置，避免 `mapToolSet` 递归。

### 4.5 错误处理与回滚

- 图层不合规：message bar 警告 + `QgsMessageLog` 记录，action 保持未选中，不切换地图工具。
- 几何无效：message bar 警告，不写入、不销毁已有点列（用户可 Backspace 调整后重试）。
- 写入异常：`destroyEditCommand()` 回滚编辑命令，日志与消息栏提示；保留编辑缓冲中先前成功的要素。
- 事务边界：一次完成操作 = 一个 edit command；失败仅撤销本次 `addFeature`。
- `commitChanges()` 不自动调用；用户手动保存。

### 4.6 精度/CRS/性能约束

- 仅投影 CRS：`QgsCoordinateReferenceSystem.isGeographic()` 为真时拒绝。
- 节点坐标去重阈值 `1e-9`（地图单位平方比较用 `**2`）。
- 弧长采样先以每段 `max(32, fixed_count*4)` 个高密度点生成曲线，再等距重采样；`isGeosValid()` 检查，`math.isfinite` 防护距离结果。
- 曲线点数上限：固定段数模式 `N ≤ 200`，弧长间距模式采样点总数 ≤ 20000；超限提示并拒绝，防止冻结。
- 光标移动时预览重算限制：仅当节点数 ≥ 2 时重算，使用 `QTimer.singleShot(0, ...)` 合并高频事件。

## 5. 影响面

新建独立插件目录 `auto_spline/`，不修改任何现有插件或数据。配置仅使用 QSettings 两个键。无数据迁移。部署到 QGIS 默认 profile 的 `python/plugins/auto_spline`。

## 6. 验证标准

| 验证项 | 通过标准 |
|--------|----------|
| `py_compile` | 所有 `.py` 通过编译，无语法错误 |
| 纯算法测试 | 曲线过全部输入节点；端点等于首尾节点；固定段数模式每段点数 = N+1；弧长间距模式相邻点距离 ≈ 设定间距（相对误差 < 5%）；闭合曲线首尾点一致；退化几何（<2 节点）不崩溃 |
| 图层校验测试 | 地理 CRS / Z/M / 只读 / 非线面图层均被拒绝 |
| 真实 GPKG 写入测试 | 在部署目录加载代码，线层与面层各写入一个要素；要素存在、几何有效、字段为 provider 默认值；撤销栈可撤销本次写入；未自动 commit |
| 部署包回归 | 部署目录存在、无 `.pyd`、无 `__pycache__`；QGIS 重载后按钮出现、激活/取消无 RuntimeError |
| 文档 | `docs/plugin-dev-guide.md` 与中文使用说明齐备，列出参数与已知限制 |

## 7. 备选方案与取舍

- **Hermite + Douglas–Peucker（spline-0.2）**：被否。曲线不一定过所有节点，抽稀引入额外误差参数；Catmull–Rom 数学更直观且严格过节点。
- **BezierEditing 自动拟合（fitCurves）**：被否。其目标是把手绘轨迹拟合为 Bézier，仍保留锚点/手柄编辑，违背"不要手动调整弧度"的明确约束。
- **图层下拉选择**：被否。当前活动图层已足够，引入 RTTI 六层防护会显著扩大范围。

## 8. 风险与未决问题

- QGIS 3.40.6 的 `QgsGeometry.is3D()` 在 offscreen 下崩溃 → 用 `QgsWkbTypes.hasZ/hasM(wkbType)` 代替。
- `QgsGeometry.transform()` 返回 0 表示成功，本插件不做 CRS 转换（图层坐标直接写入），规避该陷阱。
- 预览重算若节点很多可能卡顿 → 由 §4.6 点数上限与 QTimer 合并保护。
- 无未决需求问题；所有 grill-me 分支已确认。
