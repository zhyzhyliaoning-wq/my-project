# auto_spline 插件开发指南

## 架构

插件按开发规程 R3 组织：

- `auto_spline/__init__.py`：仅 `classFactory(iface)`，延迟导入主类，避免加载时副作用。
- `auto_spline/auto_spline.py`：主类 `AutoSplinePlugin`。只负责 initGui/unload、工具栏 action、持有并调度设置对话框与地图工具、连接/断开信号。不写几何算法、不直接写图层。
- `auto_spline/config_constants.py`：颜色、线宽、默认采样模式/数值、上限、提示文本等常量。
- `auto_spline/spline_algorithm.py`：纯 Python 标准库实现。固定段数/固定弧长间距模式用向心 Catmull–Rom 均匀采样；自适应模式（默认）用向心 Catmull–Rom 插值型样条 + 分弧段弦高容差自适应重采样（严格过全部点击节点，稠密采样 + Douglas-Peucker 抽稀）。零 QGIS 依赖，便于独立测试。
- `auto_spline/geometry_adapter.py`：QGIS 适配层。图层合规校验、点列→`QgsGeometry`、编辑缓冲写入（支持可选属性覆盖映射）、几何有效性判断。
- `auto_spline/subtype_resolver.py`：子类解析层。读取图层面板选中的子类图例项（QgsLayerTreeModelLegendNode.RuleKeyRole），匹配规则/分类渲染器，解析属性：优先项目属性模板 `AttributeTemplateFiller/templates`，否则解析规则过滤等值条件 + 标签代码后缀并保守推断 Code1/Name1。
- `auto_spline/spline_map_tool.py`：`QgsMapTool` 子类。鼠标/键盘状态机、rubber band 预览、吸附、调用适配层完成写入；携带激活时解析的子类属性。
- `auto_spline/settings_dialog.py`：模态设置对话框，QSettings 持久化采样模式与数值。
- `auto_spline/simplify_dialog.py`：绘制完成后的模态简化对话框（仅按距离），实时统计顶点数与简化预览，QSettings 记忆上次容差。
- `test/`：诊断/回归脚本。必须加载部署目录代码。

数据流：图层面板选中子类（可选）→ 点击工具栏激活时 `subtype_resolver.resolve_selected_subtype` 解析子类属性 → 画布点击/吸附 → map tool 收集节点 → 纯算法生成采样点列（默认自适应：向心 Catmull–Rom 插值 + 分弧段弦高容差重采样）→ 适配层构建原始几何 → 简化对话框（QgsGeometry.simplify）→ 校验简化结果 → 写入编辑缓冲（默认值 + 子类属性覆盖）→ 用户手动保存。

## 关键决策

- 默认采样模式 `adaptive`：向心 Catmull–Rom 插值型样条（centripetal α=0.5，以三次埃尔米特形式求值，严格经过全部点击节点，不是 B 样条等逼近型）；所有原始点击节点原样保留为锚点，仅对相邻点击节点之间的每个弧段按弦高容差 tolerance（默认 0.05 地图单位，设置框「自适应」模式下的数值）重采样：弧段稠密采样误差 ≤ tolerance×0.05 + Douglas-Peucker 抽稀容差 tolerance×0.95，保证输出折线对该弧段插值曲线的最大弦高误差 ≤ tolerance；弯道弧段加密、近似直线弧段只留两端锚点（共线节点仅保留点击节点本身）。
- 防尖角外鼓切线修正（adaptive 专用，`_span_hermite_tangents`）：① 尖角夹角衰减：相邻弦转向角 >90°（cosθ<0）切线乘 (1+cosθ)；② 切线模长钳位：节点切线长度（两侧弧段归一化切线较大者）≤ 1.2 × 相邻较短弦长；③ 开放曲线首尾自然三次样条边界切线（H''(0)=0 / H''(1)=0：m=(3Δ−m_相邻)/2，同样受钳位约束）。闭合曲线无端点边界；旧 fixed_count/fixed_spacing 模式仍用 Barry–Goldman 原样求值。
- 向心 Catmull–Rom 与三次埃尔米特等价性：内部节点对向心参数 u 的导数 D_i = [(P_i−P_{i−1})/h_{i−1}·h_i + (P_{i+1}−P_i)/h_i·h_{i−1}]/(h_{i−1}+h_i)，h_i=|P_{i+1}−P_i|^0.5；弧段归一化切线 m=D·h，与 `_barry_goldman` 求值一致（误差 ~1e-14）。
- 旧模式保留：`fixed_count`（每节间段数，默认 10）、`fixed_spacing`（弧长间距，默认 10 地图单位），均为向心 Catmull–Rom（α=0.5），严格过节点。
- QSettings 键升级为 `auto_spline/sample_mode_v2` / `auto_spline/sample_value_v2`：旧键存的 fixed_count 会覆盖新默认模式，换键保证升级后默认进入自适应模式。
- 仅投影坐标。
- 写入语义：一次编辑命令写入，不自动 commit；失败回滚本次编辑命令。
- 图层来源：当前活动图层；不引入图层下拉框/RTTI 缓存。
- 几何约束：拒绝 Z/M、地理坐标、无效几何；不做隐式拓扑修复。
- 预览：rubber band 实时显示；面图层显示闭合预览；简化对话框打开时用绿色虚线叠加简化结果。
- 简化：仅按距离（Douglas-Peucker），调用 `QgsGeometry.simplify`；容差 0 原样写入；简化后无效或顶点不足则拒绝写入；取消不写入并保留节点。
- 子类绘制：激活工具栏按钮时从 `iface.layerTreeView()` 的选中图例项（`selectedLegendNodes()` / `currentLegendNode()`）获取 ruleKey，在规则/分类渲染器中定位规则；属性优先级：项目自定义属性 `AttributeTemplateFiller/templates`（按图层名+子类名匹配，支持去模板名前导数字兜底）→ 规则过滤表达式简单等值条件 → 标签 `名称_代码` 后缀 → Code1/Name1 保守推断；只覆盖图层中存在的非主键字段。未选子类或子类不属于当前活动图层时返回 None，保持原默认值行为。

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
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_adaptive_sampling.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_adaptive_settings.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_geometry_adapter.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_plugin_smoke.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_gpkg_writeback.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_simplify_dialog.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_simplify_flow.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_preview_visibility.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_reactivation.py
"C:/Program Files/QGIS 3.40.6/bin/python-qgis-ltr.bat" test/test_subtype_resolver.py
```

## 历史变更

- 2026-12-11：初始版本。实现 Catmull-Rom 自动样条绘制、工具栏+设置对话框、编辑缓冲写入、完整测试套件（52/52 断言通过）。
- 2026-12-11 修复：实时草图预览不可见。根因是 `QgsRubberBand.isVisible()` 默认 False，而 `_update_preview()` 对所有点都用 `addPoint(p, False)`，从未触发显示。改为最后一点用 `addPoint(p, True)` + 显式 `setVisible(True)`，并增加节点标记 rubber band、高 z-value、吸附点标记。新增 test_preview_visibility.py（9 项），全套 60/60 通过。
- 2026-12-11 修复：工具关闭后再次启用草图不显示。根因是 `deactivate()` 调用 `scene().removeItem(rubber_band)` 后，rubber band 的 `scene()` 变为 None，再次 `addPoint()` 不会挂回 scene；同时 `_previous_tool` 在第二次激活时被自己的工具覆盖导致恢复失效。改为 deactivate 只 reset+hide（不 removeItem），并保护 `_previous_tool` 不被自身工具覆盖。新增 test_reactivation.py（11 项），全套 71/71 通过。
- 2026-12-14：新增绘制完成后的简化对话框。仅「按距离简化」（QgsGeometry.simplify / Douglas-Peucker），对话框中文化，实时显示顶点统计并在画布叠加绿色简化预览；确定写入简化几何并记忆容差，取消保留节点不写入，容差 0 原样写入，无效简化结果拒绝写入。新增 test_simplify_dialog.py 与 test_simplify_flow.py。
- 2026-12-16：新增第三种采样模式「自适应（拐弯加密）」并设为默认。三次均匀 B 样条（节点作控制点，开放曲线端点夹持、闭合曲线循环）+ 弦高容差 tolerance 自适应离散（稠密采样 ≤ tolerance×0.05，Douglas-Peucker 抽稀容差 tolerance×0.95）：拐弯处加密圆滑、直线段最少点；曲线不穿过中间点击节点。设置框新增该模式与「弦高容差（地图单位）」数值（默认 0.05，范围 0.0001–10000）；QSettings 键改为 v2，升级后默认进入自适应模式。旧两模式与完成后简化对话框保持不变。新增 test_adaptive_sampling.py 与 test_adaptive_settings.py。
- 2026-12-16 修订（v1.3）：按用户要求改回**插值型样条**：自适应模式不再用 B 样条逼近，改为向心 Catmull–Rom（α=0.5）严格经过全部点击节点；所有原始点击节点保留为锚点，仅对相邻节点之间的弧段做弦高容差（tolerance）自适应重采样（弧段内稠密采样 ≤ tol×0.05 + Douglas-Peucker 抽稀 tol×0.95）；弯道弧段加密、近似直线弧段只留两端锚点。删除 B 样条相关函数（_bspline_value/_bspline_spans/_rdp_ring）；test_adaptive_sampling.py 改写为插值型断言（严格过点、锚点全保留、分弧段误差 ≤ tolerance）。
- 2026-12-16 修订（v1.4）：自适应模式改为三次埃尔米特形式并增加防尖角外鼓切线修正：① 相邻弦转向角 >90°（cosθ<0）切线模长乘 (1+cosθ)；② 节点切线长度 ≤ 1.2×相邻较短弦长；③ 开放曲线首尾自然三次样条边界切线（H''=0）。新增 `_centripetal_intervals/_catmull_rom_derivatives/_attenuate_sharp_corners/_clamp_tangent_lengths/_span_hermite_tangents/_hermite_value`；删除 `_cr_span_quads`。test_adaptive_sampling.py 增加修正相关断言（共 41 项，含外鼓显著减小对照）。
- 2026-12-16 修订（v1.5）：新增子类绘制：在图层面板选中可编辑图层的分类/规则子类（如 植被 → 耕地_18010300）后点击「自动样条绘制」，写入要素自动填充子类属性。新增 `subtype_resolver.py`（图例项 ruleKey → 规则/分类定位；项目属性模板 `AttributeTemplateFiller/templates` 优先，否则解析规则过滤等值条件 + 标签 `名称_代码` 后缀并保守推断 Code1/Name1）；`geometry_adapter.write_feature` 增加可选 `attributes` 覆盖；`SplineMapTool.set_subtype` 携带激活时解析的子类属性；未选子类保持原默认值行为。新增 `test_subtype_resolver.py`（42 项）；全套 11 个测试文件通过（test_gpkg_writeback.py 退出码 -1073741819 为既有 QGIS teardown 问题）。
