# auto_spline 插件开发指南

## 架构

插件按开发规程 R3 组织：

- `auto_spline/__init__.py`：仅 `classFactory(iface)`，延迟导入主类，避免加载时副作用。
- `auto_spline/auto_spline.py`：主类 `AutoSplinePlugin`。只负责 initGui/unload、工具栏 action、持有并调度设置对话框与地图工具、连接/断开信号。不写几何算法、不直接写图层。
- `auto_spline/config_constants.py`：颜色、线宽、默认采样模式/数值、上限、提示文本等常量。
- `auto_spline/spline_algorithm.py`：纯 Python 标准库实现向心 Catmull–Rom 插值与两种采样；零 QGIS 依赖，便于独立测试。
- `auto_spline/geometry_adapter.py`：QGIS 适配层。图层合规校验、点列→`QgsGeometry`、编辑缓冲写入、几何有效性判断。
- `auto_spline/spline_map_tool.py`：`QgsMapTool` 子类。鼠标/键盘状态机、rubber band 预览、吸附、调用适配层完成写入。
- `auto_spline/settings_dialog.py`：模态设置对话框，QSettings 持久化采样模式与数值。
- `auto_spline/simplify_dialog.py`：绘制完成后的模态简化对话框（仅按距离），实时统计顶点数与简化预览，QSettings 记忆上次容差。
- `test/`：诊断/回归脚本。必须加载部署目录代码。

数据流：画布点击/吸附 → map tool 收集节点 → 纯算法生成采样点列 → 适配层构建原始几何 → 简化对话框（QgsGeometry.simplify）→ 校验简化结果 → 写入编辑缓冲 → 用户手动保存。

## 关键决策

- 选用向心 Catmull–Rom（α=0.5）：严格过节点、抗过冲；不支持 cusp（非目标）。
- 采样模式：固定每节间段数（默认 10）或固定弧长间距（默认 10 地图单位）；仅投影坐标。
- 写入语义：一次编辑命令写入，不自动 commit；失败回滚本次编辑命令。
- 图层来源：当前活动图层；不引入图层下拉框/RTTI 缓存。
- 几何约束：拒绝 Z/M、地理坐标、无效几何；不做隐式拓扑修复。
- 预览：rubber band 实时显示；面图层显示闭合预览；简化对话框打开时用绿色虚线叠加简化结果。
- 简化：仅按距离（Douglas-Peucker），调用 `QgsGeometry.simplify`；容差 0 原样写入；简化后无效或顶点不足则拒绝写入；取消不写入并保留节点。

## 配置与部署

源目录：`D:\claudeAI\pyQGIS样条曲线绘制\auto_spline`
部署目录：`%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\auto_spline`
部署脚本：`deploy.sh`（复制纯 `.py`，清理 `__pycache__` 与 `.pyd`）。
重载：QGIS 插件重载器 Ctrl+F5 或重启 QGIS。

## 实现命令

```bash
# 部署（在 Git Bash 中运行）
bash deploy.sh

# 测试（使用 QGIS Python）
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_spline_algorithm.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_geometry_adapter.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_plugin_smoke.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_gpkg_writeback.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_simplify_dialog.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_simplify_flow.py
```

## 历史变更

- 2026-12-11：初始版本。实现 Catmull-Rom 自动样条绘制、工具栏+设置对话框、编辑缓冲写入、完整测试套件（52/52 断言通过）。
- 2026-12-11 修复：实时草图预览不可见。根因是 `QgsRubberBand.isVisible()` 默认 False，而 `_update_preview()` 对所有点都用 `addPoint(p, False)`，从未触发显示。改为最后一点用 `addPoint(p, True)` + 显式 `setVisible(True)`，并增加节点标记 rubber band、高 z-value、吸附点标记。新增 test_preview_visibility.py（9 项），全套 60/60 通过。
- 2026-12-11 修复：工具关闭后再次启用草图不显示。根因是 `deactivate()` 调用 `scene().removeItem(rubber_band)` 后，rubber band 的 `scene()` 变为 None，再次 `addPoint()` 不会挂回 scene；同时 `_previous_tool` 在第二次激活时被自己的工具覆盖导致恢复失效。改为 deactivate 只 reset+hide（不 removeItem），并保护 `_previous_tool` 不被自身工具覆盖。新增 test_reactivation.py（11 项），全套 71/71 通过。
- 2026-12-14：新增绘制完成后的简化对话框。仅「按距离简化」（QgsGeometry.simplify / Douglas-Peucker），对话框中文化，实时显示顶点统计并在画布叠加绿色简化预览；确定写入简化几何并记忆容差，取消保留节点不写入，容差 0 原样写入，无效简化结果拒绝写入。新增 test_simplify_dialog.py 与 test_simplify_flow.py。
