通用规范见 docs/PyQGIS开发规范.md；本文件只记项目特有规则。

# auto_spline 项目规则

- 纯算法模块 `spline_algorithm.py` 禁止 import qgis / PyQt；只能使用 Python 标准库。
- 插件名、目录名、metadata name、代码内包名统一为 `auto_spline`。
- 部署只复制 `.py` / `metadata.txt` / `icon.png` / docs；部署目录禁止 `.pyd` 与 `__pycache__`。
- 所有测试必须加载部署目录代码（QGIS 默认 profile），并断言目录存在且无 `.pyd`。
- 写入要素只到编辑缓冲：一次 `beginEditCommand`/`endEditCommand`，失败 `destroyEditCommand()`，绝不自动 `commitChanges()`。
- 图层校验：矢量 + 线/面 + 可编辑 + 投影 CRS + 无 Z/M；任一不满足拒绝激活并提示。
- 无效几何（含自相交面）拒绝写入；不用 `buffer(0)` 或 `makeValid()` 隐式修复。
- 采样模式三种：`adaptive`（默认，向心 Catmull–Rom 插值型样条 + 防尖角外鼓切线修正 + 分弧段弦高容差 tolerance 自适应重采样：严格经过全部点击节点、所有原始节点保留为锚点，仅相邻节点间弧段按 tolerance 加密/抽稀，弯密直疏）、`fixed_count` / `fixed_spacing`（向心 Catmull–Rom 均匀采样，保留回退）。
- 防外鼓切线修正（adaptive）：相邻弦转向角 >90°（cosθ<0）切线乘 (1+cosθ)；节点切线长度 ≤ 1.2×相邻较短弦长；开放曲线首尾用自然边界切线（H''=0：m=(3Δ−m_相邻)/2）。
- 采样设置仅暴露两个参数：采样模式下拉框（自适应 / 固定段数 / 固定间距）与采样数值（自适应时为「弦高容差（地图单位）」，默认 0.05、范围 0.0001–10000）；简化容差属于绘制完成对话框参数，只记忆上次值，不进入设置框。
- 绘制完成后必须弹出简化对话框（仅“按距离简化”），使用 `QgsGeometry.simplify`（Douglas-Peucker）；取消不写入并保留节点，容差 0 表示原样写入；简化后几何无效或顶点不足时拒绝写入，不做隐式修复。
- 字段值取 provider 默认值，不弹属性表单；若激活时图层面板选中了当前活动图层的子类（分类/规则渲染图例项），则用 `subtype_resolver` 解析属性并覆盖默认值：优先项目属性模板 `AttributeTemplateFiller/templates`，否则规则过滤等值条件 + 标签 `名称_代码` 后缀 + Code1/Name1 保守推断；未选子类或子类不属于当前图层时保持默认值行为。
- 用户操作：左键加点、右键完成、Backspace 撤销一点、Esc 取消并恢复上一 map tool。
- 地图工具 deactivate 时必须 `QgsRubberBand.reset()` 且从 scene 移除，避免残留图形项。
