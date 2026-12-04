# PyQGIS 插件 AI 协作开发规程

> 基于 6 个 QGIS 3.40 生产插件的工程约定沉淀  
> 适用：QGIS 3.40+ / PyQt5 / Python 3.12 / Windows  
> 定位：给人看，也给 AI 编码代理执行；重点不是 QGIS API 教程，而是「怎样让人和 AI 稳定地把插件做对」

---

## 目录

- [0. 这份规程解决什么问题](#0-这份规程解决什么问题)
- [1. 第一原则](#1-第一原则)
- [2. 项目基线](#2-项目基线)
- [3. AI 协作流程](#3-ai-协作流程)
- [4. 工程结构与元数据](#4-工程结构与元数据)
- [5. 插件生命周期](#5-插件生命周期)
- [6. RTTI 防护六层](#6-rtti-防护六层)
- [7. 编辑事务与数据安全](#7-编辑事务与数据安全)
- [8. 几何处理](#8-几何处理)
- [9. QGIS API 兼容性与陷阱](#9-qgis-api-兼容性与陷阱)
- [10. 图层、属性与符号化](#10-图层属性与符号化)
- [11. UI 与交互](#11-ui-与交互)
- [12. 性能](#12-性能)
- [13. 测试与诊断](#13-测试与诊断)
- [14. 部署与发布](#14-部署与发布)
- [15. 文档规范](#15-文档规范)
- [16. 代码风格](#16-代码风格)
- [17. 安全与合规](#17-安全与合规)
- [18. 反模式速查表](#18-反模式速查表)
- [19. 检查清单](#19-检查清单)
- [20. 附录](#20-附录)

---

## 0. 这份规程解决什么问题

这 6 个插件——`topologyEditing`（拓扑编辑）、`holeFilling`（孔洞填充）、`AttributeTemplateFiller`（属性模板填充）、`ClipIntersection`（相交区剪切）、`regular_buildings`（建筑物直角化）、`templateimportgeopackage`（模板工程创建）——共同特点是：

- 都运行在 QGIS 主线程，直接操作矢量图层、编辑缓冲区、画布和 Qt 控件；
- 都涉及几何算法或拓扑关系，错误往往不是「报错」，而是「静默写坏数据」；
- 代码量大（核心模块数百到数千行），且长期由 AI 参与修改；
- 都经历过「AI 凭记忆猜 API」「信号断开不干净」「性能卡死」「文档与代码漂移」等问题，并各自沉淀了规则。

本规程把这些规则收敛成一套可执行的开发方式，目标有三个：

1. **让 AI 的输出可预测**：给定同样的需求，AI 按固定流程调查、设计、实施、验证，而不是直接改代码。
2. **让修改可审查**：每次变更都有 spec、plan、测试和验证命令，人可以只看关键决策。
3. **让 QGIS 插件不闯祸**：不丢数据、不写坏几何、不留下悬空 C++ 对象、不冻结界面。

**非目标**：不替代 QGIS 官方 API 文档；不规定具体业务算法；不追求形式上的文档覆盖率。

### 0.1 阅读约定

| 词 | 含义 |
|----|------|
| **必须** | 违反即视为缺陷，代码评审应打回 |
| **应当** | 默认遵守；不遵守需在 spec 或代码注释中说明理由 |
| **可以** | 按场景选择 |
| **AI** | 指参与开发的编码代理（Claude、Copilot、Cursor 等） |
| **人** | 需求方、评审者、最终验收者 |

### 0.2 规程的权威顺序

当规则冲突时，按以下顺序取权威：

1. 用户本次明确指令；
2. 项目根目录 `CLAUDE.md` 中的项目特有规则；
3. 本规程；
4. `docs/plugin-dev-guide.md` 中的架构描述；
5. 历史 spec/plan（只作背景，不作现行规则）。

### 0.3 十条铁律

如果只记住十句话，记这十句：

1. **先取证，再改 API**：不查文档/源码/最小脚本，不动 QGIS 调用。
2. **先复现，再修 bug**：没有稳定复现脚本，不叫修复。
3. **小步改，逐步验**：一次只改一件事，每步都能运行。
4. **只缓存 id，不缓存图层对象**：RTTI 六层是底线。
5. **写操作必包事务**：失败 `destroyEditCommand`，回滚用 undo 栈。
6. **commit 失败不 rollBack**：保留用户编辑缓冲区，报错并重试。
7. **几何每步校验**：`None` / `isNull` / `isEmpty` / `isGeosValid`。
8. **不猜、不伪造、不静默**：验证结果要贴真实输出，错误要可定位。
9. **文档与代码同源**：改行为就改 `dev-guide`，改规则就改 `CLAUDE.md`。
10. **部署纯 `.py`**：无 `.pyd`、无 `__pycache__`、无本机绝对路径。

---

## 1. 第一原则

### 1.1 证据优先，禁止凭记忆猜 API

**规则**：修改任何 QGIS API 调用前，必须至少完成以下一项取证：

- 查 QGIS 官方 API 文档或对应版本文档；
- 读本机 QGIS 安装目录下的 Python 源码/存根；
- 在目标 QGIS 环境运行最小验证脚本，打印签名、返回值或行为；
- 搜索工程内已有的同类调用，确认当前项目实际使用的签名。

**为什么**：QGIS 3.x 小版本之间 API 差异很大。`toMapCoordinates` / `toMapCoordinatesF`、`addFeature` 返回值、`QgsGeometry.transform()` 返回码、`QgsCheckableComboBox` 信号行为都踩过坑。AI 的「记忆」不可靠，必须用现场证据覆盖。

**反面案例**：

- `regular_buildings`：`QgsGeometry.transform()` 成功返回 `0`，代码写成 `if not geom.transform(xform):`，`not 0 == True`，导致全部要素被误判失败跳过。
- `templateimportgeopackage`：QGIS 3.40+ 需要 `toMapCoordinatesF(QgsPointXY)`，旧版是 `toMapCoordinates(QgsPointXY)`；不查版本直接改会编译通过、运行报错。

**取证记录**：在 spec 或提交说明中写一句「已验证：QGIS 3.40.6-Bratislava，`Qgis.QGIS_VERSION` 输出 …，调用签名 …」。

### 1.2 小步、可运行、可回退

**规则**：每次变更必须满足：

- 改动范围可以用一句话说清；
- 改完能立即运行一个诊断脚本或 `py_compile`；
- 失败时可以回退到上一个可运行状态；
- 不把「大重构 + 新功能 + 修 bug」混在一次提交里。

**为什么**：QGIS 插件没有单元测试框架兜底，一次大改后很难定位是哪一步坏的。6 个工程的 plan 都把任务拆到「每步 ≤ 5 分钟」，并要求每步先写失败测试。

### 1.3 数据安全高于功能

**规则**：

- 任何会修改用户图层数据的操作，必须有明确的编辑事务边界和失败回滚路径；
- 批量操作前记录 undo 栈位置，失败时回退到操作前，而不是「用原几何再写一次」；
- `commitChanges()` 失败时**不得** `rollBack()` 丢弃用户编辑缓冲区；
- 未确认的破坏性操作（清空、批量删除、VACUUM、覆盖导出）必须先弹窗确认；
- 调试、诊断脚本默认只读；需要写数据时使用临时副本。

**为什么**：`templateimportgeopackage` 曾因 commit 失败后 `rollBack()` 丢掉用户未提交编辑；`ClipIntersection` 用 undo 栈位置实现整批原子回滚；`topologyEditing` 写回失败时宁可跳过要素也不写坏几何。

### 1.4 单一事实源

**规则**：

- 同一份算法只保留一份本体，其他位置只能是薄封装或显式同步的副本；
- 同一份文档内容只写一处，其他位置用链接引用；
- 同一份配置常量集中在 `config_constants.py`，不在主文件散落魔法数；
- 同一份图层过滤/参与计算规则由一个函数统一实现，新功能不得另起一套。

**为什么**：

- `regular_buildings` 的 `SpsBuildRegular.py` 与管道目录副本必须同步，`build_regular_util.py` 已改为薄封装，避免双份算法漂移。
- `templateimportgeopackage` 的 `template_import_core/` 是渲染/模板/优化的单一事实源，主文件只留薄壳。
- `topologyEditing` 所有工具的「参与计算图层」统一走 `_collect_target_layers`，禁止各工具自设规则。

### 1.5 纯算法与 QGIS 解耦

**规则**：能用纯 Python 表达的算法，必须独立成不依赖 `qgis.core` 的模块：

- 输入/输出用 dataclass 或基础类型；
- QGIS 适配层单独放 `adapter.py` / `*_adapter.py`；
- 纯算法模块可以脱离 QGIS 直接测试；
- 写回、坐标转换、图层访问只在适配层出现。

**为什么**：`topologyEditing` 的 `dcel/graph.py` 是零 QGIS 依赖的 DCEL 算法，`dcel/adapter.py` 才接触 QGIS；`regular_buildings` 的 `overlap_fixer.py` 纯 shapely + numpy，可独立跑管道。这样算法可以快速单测、复用、被 AI 安全修改。

### 1.6 主线程友好

**规则**：

- 不在 QGIS 主线程做无界循环；长循环必须分块并调用 `QApplication.processEvents()`；
- 超过约 200ms 的操作要有进度提示或至少日志；
- 不在信号槽里做长时间同步 I/O；
- 需要延迟到事件栈末尾的状态读取，用 `QTimer.singleShot(0, ...)`；
- 绘制中的保存请求要延迟（defer），不能强行打断。

**为什么**：`topologyEditing` 断点工具在大图层上不加事件泵会「主线程冻结 → 视图卡死/图层消失假象」；`templateimportgeopackage` 的 `featureAdded` 发出时 `isModified` 尚未更新，必须 `singleShot(0)` 刷新按钮。

### 1.7 文档随代码走

**规则**：

- 改了行为，必须同步改 `docs/plugin-dev-guide.md` 对应章节；
- 改了规则/纪律，必须同步改 `CLAUDE.md`；
- 新增功能先写 spec，再写 plan，再写代码；
- 文档中的行号只作辅助，方法名和职责才是主索引；
- 不允许「代码已改、文档说旧行为」。

**为什么**：6 个工程的 `CLAUDE.md` 都明确「CLAUDE.md 只留规则纪律，架构描述只放 `docs/plugin-dev-guide.md`，不重复」。这是防止 AI 读到两份互相矛盾的说明。

### 1.8 不轻易引入依赖

**规则**：默认只使用 QGIS 自带的 `qgis.core`、`qgis.gui`、`qgis.PyQt`、Python 标准库，以及 QGIS Python 环境已有的 `numpy` / `shapely` / `osgeo`。

- 新增第三方依赖必须在 spec 中说明：为什么标准库/QGIS 自带能力做不到、部署环境是否自带、如何回退；
- 不得为了一个小功能引入 `requests`、`Pillow` 等网络/图像库；
- 纯算法管道若必须依赖 `shapely`，要明确「零 QGIS 依赖」边界和安装说明；
- 插件运行时直接使用 QGIS 自带的 `shapely` / `numpy`，不要额外安装；插件测试必须用 QGIS Python，详见 §2.5。

**为什么**：QGIS 插件部署是「拷贝目录」，用户环境不可控。`requests` / `PIL` / `shapely` 在多个工程的 `CLAUDE.md` 中被明确列为「不引入的依赖」；`regular_buildings` 是例外，因为它明确允许 QGIS 自带的 `numpy` / `shapely`。

---

## 2. 项目基线

### 2.1 六个工程的定位与可复用经验

| 工程 | 业务 | 架构关键词 | 最值得复用的经验 |
|------|------|------------|------------------|
| `topologyEditing` | 共点边修形、对齐、融合、断点、延伸修复 | 主协调类 + 五工具 `handler/map_tool/panel` + DCEL 纯算法 + 适配层 | 工具互斥与防重入、DCEL 精度体系、空间索引剪枝、邻居写回、预览对话框 |
| `holeFilling` | 检测并填充面要素围合孔洞 | 主类 + `HoleFillHandler` + `MapTool` + 浮动面板 | 业务委托、ROI 裁切、`polygonize`、主键跳过、ATF 监听集成 |
| `AttributeTemplateFiller` | 属性模板与自动填充 | `TemplateStore` / `ActiveTemplateStore` / Dock / 主类 | 模板持久化、`featureAdded` 负 fid 缓存、编辑表单抑制、图层树同步 |
| `ClipIntersection` | A 组面裁切 B 组面 | 单文件内 `MapTool` + 控制面板 + 主类 | 整批原子回滚、跨 CRS、掩膜缓存、覆盖渲染、拓扑模式冲突拦截 |
| `regular_buildings` | 建筑物直角化与去重叠 | 主类 + `BoxSelectTool` + 纯算法 `SpsBuildRegular` + `overlap_fixer` | 纯算法/薄封装、面积测地计算、邻域冲突修复、管道工具分离 |
| `templateimportgeopackage` | 从 Excel 模板创建 GPKG 与 QGIS 工程 | 主类 + 对话框 + `LayerAutoManager` + `template_import_core` | 自动保存与 WAL、状态双通道持久化、提交失败定位、共享核心库 |

### 2.2 共同技术栈

| 项 | 约定 |
|----|------|
| QGIS | 最低 3.40，开发/验证 `C:\Apps\QGIS340` |
| Python | QGIS 自带 Python 3.12（`apps/Python312/python.exe`） |
| GUI | PyQt5，经 `qgis.PyQt` 导入 |
| 几何 | `qgis.core.QgsGeometry` 为主；纯算法可用 `shapely`（仅限明确允许的工程） |
| 数据 | GeoPackage / Shapefile / GeoJSON；GPKG 为长期编辑首选 |
| 部署 | 纯 `.py` 拷贝到 QGIS 插件目录，禁止 `.pyd` |
| 文档 | 中文；`CLAUDE.md` 规则 + `docs/plugin-dev-guide.md` 架构 + `docs/superpowers/` 规格与计划 |
| 测试 | 部署目录代码 + `importlib` 直载 + 真实 GPKG 回归 + `PASS/FAIL` 诊断脚本 |

### 2.3 标准目录基线

```text
<plugin_name>/
├── __init__.py                     # classFactory 入口，只做导入和实例化
├── metadata.txt                    # 插件元数据
├── icon.png                        # 工具栏图标
├── <plugin_name>.py                # 主插件类（生命周期/工具栏/工具调度）
├── <domain>_handler.py             # 业务协调器（可拆多个）
├── <domain>_map_tool.py            # QgsMapTool 子类（画布交互）
├── <domain>_panel.py               # 停靠/浮动面板
├── <pure_algorithm>.py             # 纯算法（零 QGIS 依赖，可选）
├── <adapter>.py                    # QGIS 适配层（可选）
├── config_constants.py             # 配置常量（可选）
├── utils.py                        # 通用小工具
├── resources.qrc / resources_rc.py # Qt 资源（生成物，不手改）
├── generate_icons.py               # 图标生成脚本
├── docs/
│   ├── plugin-dev-guide.md         # 架构说明（描述性内容唯一入口）
│   ├── <topic>_guide.md            # 专题经验（性能/数据契约等）
│   └── superpowers/
│       ├── specs/                  # 设计规格
│       └── plans/                  # 实施计划
├── test/                           # 诊断/回归脚本
│   ├── conftest.py                 # pytest 收集排除（如使用 pytest）
│   └── test_*.py / diag_*.py
└── CLAUDE.md                       # 项目规则与纪律（只写规则，不写架构）
```

**规模阈值**（经验值，不是硬性）：

- 单文件超过约 1500 行，应评估拆分职责（主类、handler、panel、纯算法）；
- 单文件超过约 3000 行，必须拆分或说明为什么不拆；
- 一个类超过约 40 个公开方法，通常说明职责过多。

### 2.4 六个工程的实际结构对照

| 工程 | 入口 | 主类 | 业务层 | 交互层 | 纯算法/核心 |
|------|------|------|--------|--------|-------------|
| topologyEditing | `topology_editing.py` | `TopologyEditing` | `tools/*/handler.py` | `tools/*/map_tool.py`、`panel.py` | `dcel/graph.py`、`dcel/adapter.py` |
| holeFilling | `hole_filling_plugin.py` | `HoleFilling` | `hole_fill_handler.py` | `map_tools.py`、`guides.py`、`dock_widget.py` | `utils.py` |
| AttributeTemplateFiller | `plugin.py` | `AttributeTemplateFillerPlugin` | `TemplateStore`、`ActiveTemplateStore` | `TemplateDock`、`TemplateEditorDialog` | 模块级 helper |
| ClipIntersection | `clip_intersection.py` | `ClipIntersection` | `ClipIntersectionTool` | `_ControlPanel`、`_InactiveOverlay` | 同文件内几何函数 |
| regular_buildings | `main_plugin.py` | `BuildRegularPlugin` | `_regularize_one` | `BoxSelectTool`、`RegularizeParamsDialog` | `SpsBuildRegular.py`、`overlap_fixer.py`、`dcel_graph.py` |
| templateimportgeopackage | `TemplateImportGeoPackage.py` | `TemplateImportGeoPackageClass` | `LayerAutoManager` | `TemplateImportGeoPackageClassDialog` | `template_import_core/*`、`excel_reader.py`、`symbol_factory.py` |

### 2.5 运行环境隔离（QGIS Python vs 系统 Python）

**规则**：PyQGIS 插件只在 **QGIS 自带 Python 解释器**中运行和测试；系统 Python 只用于独立算法管道/脚本。两者可以共存，但**不要混用**。

QGIS Windows 安装包自带 Python 和常用科学计算库。以本机 QGIS 3.40.6-Bratislava 为例（版本随安装包变化，以实际 `import` 结果为准）：

| 用途 | 解释器 | Python | shapely | numpy |
|------|--------|--------|---------|-------|
| QGIS 插件运行时 | `<QGIS安装目录>\apps\Python312\python.exe`，或 `<QGIS安装目录>\bin\python-qgis-ltr.bat` | 3.12.10 | 2.0.6 | 1.26.4 |
| 独立管道/命令行 | `C:\Users\<user>\AppData\Local\Programs\Python\Python312\python.exe` | 3.12.10 | 2.2.0 | 2.4.6 |

**关键事实**：

- QGIS 自带环境已经包含 `shapely`、`numpy`，插件可以直接 `import shapely`，**不需要再 pip 安装**；
- 系统 Python 是另一个独立环境，`import shapely` 得到的是另一个版本；
- 两个环境的 `site-packages` 互不相通，在系统 Python 里 `pip install` 不会进入 QGIS，反之亦然；
- 插件代码在 QGIS 进程里运行时，`import shapely` 用的是 QGIS 自带版本，不是系统版本。

**必须遵守**：

1. **插件测试/诊断必须用 QGIS Python**：`python-qgis-ltr.bat` 或 QGIS 自带 `python.exe`；禁止用系统 `python` 跑插件测试。
2. **不要全局设置 `PYTHONPATH`** 指向另一个环境的 `site-packages`，尤其 numpy/shapely/GEOS；混用会导致 QGIS 崩溃或几何结果异常。
3. **不要往 QGIS Python 里再装另一个 shapely 版本**；直接用 QGIS 自带版本，按该版本 API 写代码和测试。
4. **独立管道用系统 Python 或专用 venv**，并在 `requirements.txt` 固定版本；若要求与插件行为一致，可安装 `shapely==2.0.6`、`numpy==1.26.4` 对齐 QGIS。
5. **分发插件时不要假设所有 QGIS 安装都有 shapely**；启动时 `try: import shapely` 检查，缺失时提示或降级到 `QgsGeometry`。
6. **路径以实际安装为准**：本文档命令中的 `C:\Apps\QGIS340` 是示例；本机实际为 `C:\Program Files\QGIS 3.40.6`，执行前先替换。

**验证方式**（PowerShell）：

```powershell
# QGIS 自带环境（插件应使用这个）
& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -c "import sys, shapely; print(sys.executable); print(shapely.__version__)"

# 系统 Python（只用于独立管道，不用于插件）
python -c "import sys, shapely; print(sys.executable); print(shapely.__version__)"
```

> 判断标准：输出的 `sys.executable` 在 QGIS 安装目录下，才是插件运行环境；如果指向系统 Python，说明用错了环境。

---

## 3. AI 协作流程

### 3.1 流程总览

```text
需求澄清
  → 现状调查（读规则/架构/代码/测试）
    → 设计规格 spec（写清目标、非目标、方案、错误处理、验证）
      → 实施计划 plan（拆任务、列文件、每步 ≤5 分钟、先写失败测试）
        → TDD 实施（红 → 绿 → 重构）
          → 诊断验证（py_compile / 直载测试 / 真实数据 / UI 截图）
            → 部署回归（部署目录 + Plugin Reloader + 真实工程）
              → 文档与交接（dev-guide / CLAUDE.md / progress）
```

**任务分级**决定走多远：

| 级别 | 典型场景 | 必须做 | 可跳过 |
|------|----------|--------|--------|
| T0 微修 | 改文案、改常量、修 typo | 读相关代码、`py_compile`、部署验证 | spec、plan |
| T1 小修 | 修一个明确 bug、加一个字段 | 现状调查、最小复现、诊断脚本、`py_compile` | 完整 spec（用简短说明代替） |
| T2 功能 | 新增工具、改交互流程、改算法 | spec、plan、测试、真实数据回归 | 无 |
| T3 重构 | 拆模块、换架构、改数据模型 | spec（含非目标/迁移）、plan、回归测试、文档重写 | 无 |

> 规则：**诊断明确、修复方案唯一时立即编辑**，不要在 plan mode 里反复循环。`CLAUDE.md` 在多个工程中明确写了这一条——AI 容易把「已经想清楚的小修」拖成多轮确认。

### 3.2 阶段一：需求澄清

开始写代码前，AI 必须把以下问题问清楚（能从代码/文档得到答案的，自己查，不要问人）：

1. **输入**：哪个图层？什么几何类型？单要素还是框选/批处理？跨图层还是单图层？
2. **输出**：原地修改、新建图层、导出文件，还是只预览？
3. **交互**：工具栏按钮、面板、右键菜单、双击、快捷键？工具是否需要与 QGIS 原生工具互斥？
4. **边界**：空几何、无效几何、MultiPolygon、Z/M、地理坐标系、跨 CRS、只读图层、无编辑权限，分别怎么处理？
5. **失败语义**：跳过、回滚、弹窗、日志、保留缓冲区，哪一种？
6. **性能**：目标数据量级（要素数/顶点数/图层数）？可接受的耗时？
7. **兼容**：最低 QGIS 版本？是否要兼容 3.34/3.40/4.x？
8. **验收**：用什么数据、什么操作、什么结果算通过？

**输出**：一段不超过 15 行的「需求摘要」，放进 spec 的「背景与目标」。

### 3.3 阶段二：现状调查

AI 必须按顺序读：

1. 根目录 `CLAUDE.md`：项目纪律、禁止事项、构建/测试/部署命令；
2. `docs/plugin-dev-guide.md`：模块职责、信号表、处理流程、已知问题；
3. 与需求直接相关的 handler / map_tool / panel / 纯算法；
4. `test/` 中同类诊断脚本，确认现有测试方式和数据；
5. 最近的相关 spec/plan，理解决策历史（只作背景）。

**必须运行的基线命令**：

```bash
# 1. 确认 QGIS 版本
python -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"

# 2. 语法基线
PYTHONPATH="C:/Apps/QGIS340/apps/qgis-ltr/python" \
  "C:/Apps/QGIS340/apps/Python312/python.exe" -m py_compile <相关文件>.py

# 3. 运行现有诊断（如果存在）
cmd //c "C:\Apps\QGIS340\bin\python-qgis-ltr.bat" test/<相关诊断>.py
```

**输出**：在 spec 中写「现状」小节，列出现有调用链、相关信号、已知陷阱。禁止在没有读完 `CLAUDE.md` 和 `dev-guide` 的情况下直接改代码。

### 3.4 阶段三：设计规格（spec）

**路径**：`docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md`

**模板**：

```markdown
# <功能名> 设计规格

## 1. 背景与动机
（为什么做；现状哪里不够；用户场景）

## 2. 目标
（可验证的结果，3–6 条）

## 3. 非目标
（明确不做什么，防止范围蔓延）

## 4. 方案
### 4.1 模块拆分
| 文件 | 职责 | QGIS 依赖 |
### 4.2 数据结构
### 4.3 核心流程
### 4.4 信号与状态
### 4.5 错误处理与回滚
### 4.6 精度/CRS/性能约束

## 5. 影响面
（改哪些文件；是否影响现有工具；是否需要迁移数据/配置）

## 6. 验证标准
| 验证项 | 通过标准 |
（py_compile / 单元测试 / 真实数据 / UI / 性能门槛）

## 7. 备选方案与取舍
（至少写一个被否掉的方案及原因）

## 8. 风险与未决问题
```

**要求**：

- 「非目标」必须写，否则 AI 容易顺手扩大范围；
- 「错误处理」必须写清：失败是跳过、回滚、弹窗还是保留；
- 「验证标准」必须可执行，不能写「功能正常」；
- 涉及几何算法时，必须写精度、CRS、退化几何的处理；
- 涉及数据修改时，必须写事务边界和回滚方式。

### 3.5 阶段四：实施计划（plan）

**路径**：`docs/superpowers/plans/YYYY-MM-DD-<topic>-plan.md`

**模板**：

```markdown
# <功能名> 实施计划

**Goal:** 一句话目标
**Architecture:** 模块拆分与关键决策
**Tech Stack:** QGIS 3.40 / PyQt5 / ...
**Spec:** `docs/superpowers/specs/...-design.md`

## 任务分解
| Task | 内容 | 预计行数 | 测试数 |
|------|------|----------|--------|
| T1 | ... | ... | ... |

## Task 1: <名称>
**Files:**
- Create/Modify: `绝对路径`

### T1.1: <子任务>
- [ ] **Step 1: 写失败测试**
- [ ] **Step 2: 运行，确认失败**
- [ ] **Step 3: 最小实现**
- [ ] **Step 4: 运行，确认通过**
- [ ] **Step 5: 重构 / 更新文档**

## Self-Review
（逐条对照 spec 的目标/非目标/验证标准）
```

**要求**：

- 每个 Step 控制在 5 分钟内可完成；
- 文件路径写绝对路径或项目根相对路径，不写「相关文件」；
- 每个 Task 先写测试，再写实现；
- plan 中的 checkbox 必须真实勾选，不能只写不勾；
- 计划变更时更新 plan，不在对话里口头改。

### 3.6 阶段五：TDD 实施

**红 → 绿 → 重构**：

1. **红**：先写一个能在当前代码上失败的测试/诊断脚本，运行并看到失败；
2. **绿**：写最小实现让测试通过，不顺手加需求；
3. **重构**：在测试通过的前提下整理命名、拆函数、去重复；
4. **回归**：运行同目录全部相关诊断，确认没有破坏既有行为。

**测试优先级**：

| 优先级 | 测试类型 | 说明 |
|--------|----------|------|
| P0 | 纯算法单元测试 | 不启 QGIS，最快，覆盖边界 |
| P0 | 几何/编辑集成测试 | 在 QGIS headless 环境构造图层，验证写回结果 |
| P1 | RTTI 六子测 | 每次涉及图层订阅/缓存/下拉都跑 |
| P1 | 真实 GPKG 回归 | 用生产数据副本，验证端到端 |
| P2 | UI 交互测试 | 面板信号、预览、持久化 |
| P2 | 性能回归 | 目标数据量下的耗时门槛 |

### 3.7 阶段六：诊断与验证

**每次修改后必须运行**：

```bash
# 语法检查（所有改动文件）
PYTHONPATH="C:/Apps/QGIS340/apps/qgis-ltr/python;." \
  "C:/Apps/QGIS340/apps/Python312/python.exe" -m py_compile <改动文件>

# 相关诊断脚本（部署目录代码）
cmd //c "C:\Apps\QGIS340\bin\python-qgis-ltr.bat" test/<相关诊断>.py
```

**验证层级**：

1. **静态**：`py_compile` 通过；
2. **纯算法**：不启 QGIS 的单元测试通过；
3. **QGIS headless**：构造图层、调用业务方法、断言几何/属性/信号；
4. **真实数据**：用 GPKG 副本跑端到端，检查要素数、面积、重叠、有效性；
5. **UI**：真实 QGIS 中操作，截图或录屏确认；
6. **部署**：部署到插件目录后重启/重载，重复 4–5。

**禁止**：只跑了 `py_compile` 就宣称「完成」；只看代码「应该没问题」就交付。

### 3.8 阶段七：部署与回归

```bash
# 部署脚本示例（按项目替换路径）
DEST="C:/Users/<user>/AppData/Roaming/QGIS/QGIS3/profiles/default/python/plugins/<plugin>"
SRC="<项目源目录>"
cp "$SRC"/*.py "$SRC"/metadata.txt "$SRC"/icon.png "$DEST/"
mkdir -p "$DEST/docs" "$DEST/test"
cp "$SRC"/docs/*.md "$DEST/docs/"
cp "$SRC"/test/*.py "$DEST/test/" 2>/dev/null
rm -rf "$DEST/__pycache__"
```

**回归清单**：

- 插件能加载、工具栏按钮出现；
- 激活/取消工具不报错，切其他工具能正确退出；
- 核心操作在真实数据上结果正确；
- 关闭工程、删除图层、重载插件不崩；
- 日志无 `RuntimeError` / `wrapped C/C++ object has been deleted`。

### 3.9 阶段八：文档与交接

**必须更新**：

- `docs/plugin-dev-guide.md`：模块职责、流程、信号表、已知问题；
- `CLAUDE.md`：新增的纪律、禁止事项、命令；
- spec/plan：勾选完成项，补「实际结果 vs 计划」差异；
- `.superpowers/sdd/progress.md`（如使用）：记录任务完成状态。

**交接模板**：

```markdown
## 本次变更
- 目标：
- 改动文件：
- 核心决策：
- 验证命令与结果：
- 未完成/已知问题：
- 下一步建议：
```

### 3.10 AI 行为红线

以下行为一律禁止：

1. **凭记忆猜 API**，不查文档/源码/最小脚本；
2. **伪造验证结果**，没运行就说「测试通过」；
3. **未备份就批量修改用户数据**；
4. **手改生成文件**（`resources_rc.py`、`resources.py`、`*.pyd`、`__pycache__`）；
5. **引入未批准依赖**；
6. **在插件根目录留下临时诊断脚本/日志/测试数据**；
7. **用 `print` 代替 `QgsMessageLog`**，用裸 `except` 吞异常；
8. **绕过 RTTI 防护**，缓存 `QgsMapLayer` 对象；
9. **用 `changeGeometry(original)` 回滚**，而不是 undo 栈；
10. **commit 失败后 `rollBack()`** 丢弃用户编辑缓冲区；
11. **只改一份算法副本**，不同步另一份；
12. **改了行为不更新文档**；
13. **在未确认的情况下执行 VACUUM/清空/覆盖导出**；
14. **把「计划」当成「已完成」**，checkbox 未验证就勾选。

### 3.11 进度台账

中大型任务使用 `.superpowers/sdd/progress.md` 或 plan 内的 checkbox 记录：

```markdown
Task 1: complete (数据结构 + 失败测试)
Task 2: complete (适配层 + 写回)
Task 3: in_progress (UI 面板，剩余信号连接)
Task 4: pending
```

规则：

- 每完成一个 Task 立即更新，不攒到最后；
- 失败/阻塞写清原因和下一步；
- 交接时以台账为准，不以对话记忆为准。

### 3.12 AI 任务执行卡（可直接复制）

每次接到任务，按这张卡执行，交付时逐项说明：

```text
[ ] 1. 读规则：CLAUDE.md + docs/plugin-dev-guide.md
[ ] 2. 定级别：T0 微修 / T1 小修 / T2 功能 / T3 重构
[ ] 3. 查现状：相关模块、信号、测试、历史 spec
[ ] 4. 问清楚：输入/输出/交互/边界/失败语义/性能/验收
[ ] 5. 写 spec（T2+）：目标/非目标/方案/错误处理/验证
[ ] 6. 写 plan（T2+）：任务/文件/每步 ≤5 分钟/先写失败测试
[ ] 7. 复现：最小脚本证明问题存在（修 bug）
[ ] 8. 实现：最小改动，不顺手加需求
[ ] 9. 验证：py_compile → 纯算法 → QGIS headless → 真实数据 → UI
[ ] 10. 部署：源目录 → 部署目录 → 重启/重载 → 冒烟
[ ] 11. 回归：相关旧测试 + RTTI 六子测（如涉及）
[ ] 12. 文档：dev-guide / CLAUDE.md / plan checkbox / progress
[ ] 13. 交接：改动文件、核心决策、验证命令与真实输出、遗留问题
```

**交付时必须回答**：

- 改了哪些文件，为什么；
- 运行了哪些命令，真实输出是什么（贴关键行）；
- 哪些边界没覆盖，为什么；
- 下一步建议是什么。

---

## 4. 工程结构与元数据

### 4.1 入口 `__init__.py`

**必须**保持极薄，只做导入和实例化：

```python
# -*- coding: utf-8 -*-
def classFactory(iface):
    """QGIS 插件入口。"""
    from .my_plugin import MyPlugin
    return MyPlugin(iface)
```

**禁止**：

- 在 `__init__.py` 里做 QGIS 初始化、读配置、建 UI；
- 在模块顶层导入重型依赖（会拖慢 QGIS 启动）；
- 在 `__init__.py` 里写业务逻辑。

### 4.2 `metadata.txt`

**必须**包含：

```ini
[general]
name=插件中文名
qgisMinimumVersion=3.40
description=一句话说明
version=202612021200
author=作者/单位
email=联系邮箱
about=详细说明（支持多行）
category=Plugins
icon=icon.png
experimental=False
deprecated=False
tags=python,qgis
```

**约定**：

- `version` 使用 `YYYYMMDDHHMM` 时间戳格式（6 个工程均采用），避免手工维护语义版本；
- `qgisMinimumVersion` 与代码实际使用的最低 API 一致，不虚标；
- `experimental` / `deprecated` 显式写 `False`，避免 QGIS 插件管理器误判；
- `category` 按插件性质选 `Plugins` / `Vector` / `Digitizing` / `Database` / `Web`；
- 不在 `metadata.txt` 中写无法维护的假 URL；`tracker` / `repository` 要么真实，要么留空。

### 4.3 主类职责边界

主类只做：

- 持有 `iface` / `canvas`；
- 创建/移除工具栏按钮、菜单项；
- 创建/销毁业务 handler、map tool、panel；
- 连接/断开工程级与画布级信号；
- 工具激活/反激活调度；
- 对外暴露少量查询方法。

主类**不做**：

- 具体几何算法；
- 逐要素写回细节；
- 复杂 UI 布局；
- 数据持久化细节（交给 store / manager）。

**判断标准**：如果一段代码只被某个工具使用，它应该在该工具的 handler 里，而不是主类里。`holeFilling` 把约 30 个业务方法委托给 `HoleFillHandler`，主类只留同名委托桩；`topologyEditing` 主类只做五工具切换和共享状态。

### 4.4 模块拆分建议

| 模块 | 职责 | 不应包含 |
|------|------|----------|
| `<plugin>.py` | 生命周期、工具栏、工具调度 | 几何算法、复杂 UI |
| `<domain>_handler.py` | 业务编排、检测、写回、错误汇总 | Qt 控件创建、画布事件 |
| `<domain>_map_tool.py` | 画布事件、状态机、rubber band、信号发射 | 直接改图层数据（交给 handler） |
| `<domain>_panel.py` | 控件、布局、信号定义 | 业务计算、图层写回 |
| `<pure_algorithm>.py` | 纯算法、数据结构 | 任何 `qgis` 导入 |
| `<adapter>.py` | QGIS ↔ 纯算法转换、写回 | 业务规则 |
| `config_constants.py` | 常量、映射表、默认值 | 运行时状态 |
| `utils.py` | 通用小函数（几何、字段、日志） | 业务分支 |

### 4.5 生成文件与禁止手改

| 文件 | 生成方式 | 规则 |
|------|----------|------|
| `resources_rc.py` | `pyrcc5` 编译 `.qrc` | 不手改；改 `.qrc` 后重新编译 |
| `resources.py` | `pyrcc5` 生成的加载器桩 | 不手改 |
| `*.pyd` | Cython/编译产物 | **禁止部署**；QGIS 优先加载 `.pyd` 会掩盖 `.py` 修复 |
| `__pycache__/` | Python 字节码 | 部署前删除 |
| `icon_*.png` | `generate_icons.py` | 可重新生成，不手绘覆盖 |

**资源编译命令**：

```bash
cd <项目目录>
"C:/Apps/QGIS340/apps/Python312/python.exe" -m PyQt5.pyrcc_main -o resources_rc.py resources.qrc
```

**`.pyd` 事故记录**：`regular_buildings` 曾因部署目录残留 3 个旧 `.pyd`，新 `.py` 改动完全不生效；`templateimportgeopackage` 于 2026-08-08 删除全部 `.pyd`，改为纯 `.py` 部署。部署脚本必须包含 `find "$DEST" -name "*.pyd" -delete` 或人工确认无 `.pyd`。

### 4.6 配置常量集中化

**规则**：

- 颜色、尺寸、默认参数、字段名、映射表放 `config_constants.py`；
- 主文件不出现魔法数/魔法字符串；
- 常量命名用 `UPPER_SNAKE_CASE` 或命名空间类（如 `Config` / `SymbolDefaults` / `GeometryTypeMapping`）；
- 改默认值只改一处，测试引用同一常量。

**示例**：

```python
class Config:
    PLUGIN_NAME = "MyPlugin"
    DEFAULT_TOLERANCE = 0.001       # 1mm，投影 CRS
    MAX_SHIFT = 2.0                 # 米
    LABEL_FONT_SIZE = 9

class GeometryTypeMapping:
    CHINESE_TO_QGIS = {
        "点": "Point",
        "线": "LineString",
        "面": "Polygon",
        "多部件面": "MultiPolygon",
    }
```

### 4.7 独立管道工具

当同一算法既要在插件里用，又要能脱离 QGIS 批处理时：

- 管道代码放 `test/<tool_name>/` 或独立目录，整体可分发；
- 管道目录零 QGIS 依赖，只依赖 `numpy` / `shapely` / `osgeo`；
- 插件目录只保留插件共用文件；
- 共用文件（如 `overlap_fixer.py`、`dcel_graph.py`）改动必须同步两处；
- 管道入口提供 CLI，参数和输出约定写进 `README.md`。

**示例**：`regular_buildings/test/regularize_dedup_tool/` 的 `run_gpkg.py`，输入输出 GPKG，保留原字段并追加 `src_fid` 便于核对。

### 4.8 命名约定

| 对象 | 约定 | 示例 |
|------|------|------|
| 插件目录 | 小写/驼峰与插件名一致 | `holeFilling`、`topologyEditing` |
| 模块 | 小写 + 下划线 | `hole_fill_handler.py` |
| 类 | PascalCase | `HoleFillHandler`、`ClipIntersectionTool` |
| 函数/方法 | 小写 + 下划线 | `_on_layers_removed` |
| 私有成员 | 单下划线前缀 | `_active_tool_key` |
| 信号 | 小写 + 下划线，过去式/名词 | `reshape_committed`、`holes_selected` |
| 槽 | `_on_<事件>` / `_do_<动作>` | `_on_layers_added`、`_do_feature_added` |
| 常量 | UPPER_SNAKE_CASE | `MAX_SHIFT` |
| 测试脚本 | `test_<主题>.py` / `diag_<主题>.py` | `test_verify_rtti_protection.py` |

---

## 5. 插件生命周期

### 5.1 生命周期骨架

```python
# -*- coding: utf-8 -*-
import os
from qgis.core import QgsProject, QgsMapLayer, QgsVectorLayer
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt import sip


class MyPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()   # 注意：是方法，不是属性
        self.action = None
        self.tool = None
        self.panel = None
        self._active = False
        self._tracked_layer_ids = set()   # L1：只缓存 id 字符串
        self._connections = []            # (signal, slot)，统一断开

    # ── 连接登记：所有连接走这里，便于 unload 完整断开 ──
    def _connect(self, signal, slot):
        try:
            signal.connect(slot)
            self._connections.append((signal, slot))
        except (TypeError, RuntimeError):
            pass

    def _disconnect_all(self):
        for signal, slot in self._connections:
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError):
                pass
        self._connections.clear()

    # ── 生命周期 ──
    def initGui(self):
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.png"))
        self.action = QAction(icon, "我的工具", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.toggled.connect(self._toggle)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("我的插件", self.action)

        proj = QgsProject.instance()
        self._connect(proj.layersAdded, self._on_layers_added)
        self._connect(proj.layersWillBeRemoved, self._on_layers_will_be_removed)
        self._connect(proj.layersRemoved, self._on_layers_removed)
        self._connect(proj.cleared, self._on_project_cleared)
        self._connect(proj.readProject, self._on_project_read)
        self._connect(self.canvas.mapToolSet, self._on_map_tool_changed)

    def unload(self):
        self._deactivate()
        self._disconnect_all()
        if self.action is not None:
            self.iface.removePluginMenu("我的插件", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        self._tracked_layer_ids.clear()

    # ── 工具切换 ──
    def _toggle(self, checked):
        if checked:
            self._activate()
        else:
            self._deactivate()

    def _activate(self):
        if self.tool is None:
            self.tool = MyMapTool(self.canvas, self.iface)
        self.canvas.setMapTool(self.tool)
        self._active = True

    def _deactivate(self):
        if not self._active:
            return
        self._active = False
        if self.canvas.mapTool() is self.tool:
            self.iface.actionPan().trigger()   # 切回 QGIS 原生 Pan
```

> 更稳妥的做法是激活前保存当前 map tool，反激活时恢复；`holeFilling` / `topologyEditing` 都采用「记录原工具再恢复」，避免硬编码具体工具。

### 5.2 `initGui` 的幂等性

Plugin Reloader 会重复调用 `initGui`。**必须**在连接前断开旧连接，否则信号会重复触发：

```python
def initGui(self):
    self._disconnect_all()   # 先断，再连
    ...
```

`AttributeTemplateFiller` 的 `initGui` 明确采用「先 disconnect 再 connect」防重复连接。

### 5.3 工具激活/反激活与递归防护

**问题**：`_deactivate_tool()` 里调用 `canvas.setMapTool(Pan)` 会触发 `mapToolSet` 信号 → `_on_map_tool_changed` → 再次调用 `_deactivate_tool` → 递归，导致状态错乱/卡死。

**正确做法**：入口先置空当前工具 key，再执行清理：

```python
def _deactivate_tool(self):
    if self._active_tool_key is None:
        return
    self._active_tool_key = None      # 先置空，后续 mapToolSet 回调直接返回
    self._cleanup_tool()
    self._cleanup_panel()
    self._restore_default_tool()
```

`topologyEditing` 在 2026-08-11 专门修复过这个递归问题。

### 5.4 懒初始化

重型资源（面板、大索引、DCEL）不要放在 `__init__` 或 `initGui`，首次使用时再建：

```python
def _ensure_panel(self):
    if self.panel is None:
        self.panel = MyPanel(self.iface.mainWindow())
        self._connect_panel_signals(self.panel)
    return self.panel
```

**适用**：Dock、对话框、空间索引、全量 DCEL、模板库。

**不适用**：轻量状态字段、信号连接、动作创建（这些应在 `initGui` 完成）。

### 5.5 工程级信号清单

| 信号 | 时机 | 典型用途 |
|------|------|----------|
| `readProject` | 工程加载完成 | 恢复 UI 状态、重建图层缓存、重连图层信号 |
| `layersAdded` | 图层加入 | 重建下拉、挂逐层信号、刷新面板 |
| `layersWillBeRemoved` | 图层即将移除（对象仍有效） | 清理 id 缓存、保存勾选状态 |
| `layersRemoved` | 图层已移除 | 重建 UI、刷新下拉 |
| `cleared` | 工程关闭/新建 | 清空所有缓存、重置 UI、断开逐层信号 |
| `projectSaved` | 工程保存 | 持久化 UI 状态、同步工程 entry |
| `layerWillBeRemoved` | 单图层即将移除 | 单层信号断开、缓存清理 |
| `currentLayerChanged`（iface） | 当前图层变化 | 面板跟随、模板切换 |
| `mapToolSet`（canvas） | 地图工具变化 | 同步按钮状态、退出当前工具 |

**必须注意**：

- `QgsProject.cleared` 必连，否则新建工程后旧图层数据残留（`AttributeTemplateFiller` 明确记录）。
- `layersWillBeRemoved` 与 `layersRemoved` 都要订阅：前者对象仍可访问，适合清理 id 和保存状态；后者适合重建 UI。
- `layerTreeView().clicked` 可能被 QGIS 内部随机断开，工程加载/清空后要重新连接（`AttributeTemplateFiller` 的 `_connect_layer_tree_click`）。

### 5.6 信号槽委托模式

所有可能访问已删除 C++ 对象的槽，外层只做异常兜底，业务放 `_do_*`：

```python
def _on_feature_added(self, layer_id, fid):
    try:
        self._do_feature_added(layer_id, fid)
    except RuntimeError:
        # QGIS 对象已删除 / 信号在卸载过程中触发
        pass

def _do_feature_added(self, layer_id, fid):
    layer = self._safe_layer(layer_id)
    if layer is None:
        return
    ...
```

**好处**：

- `RuntimeError: wrapped C/C++ object of type ... has been deleted` 不会冒泡到 QGIS；
- 业务逻辑可单独测试；
- 日志和错误处理集中。

### 5.7 定时器

**规则**：

- 定时器持有在插件对象上，`unload` 时 `stop()` + `deleteLater()`；
- 槽内第一行检查 `sip.isdeleted(self)` 或目标控件；
- 不要用定时器轮询状态，优先用信号；
- 延迟执行用 `QTimer.singleShot(0/500, ...)`，不要 `time.sleep()`。

```python
self._timer = QTimer()
self._timer.setInterval(5 * 60 * 1000)
self._timer.timeout.connect(self._on_auto_save)
self._timer.start()

def _on_auto_save(self):
    if sip.isdeleted(self.panel):
        return
    ...
```

### 5.8 卸载检查清单

`unload()` 必须完成：

- [ ] 停止并销毁所有 `QTimer`；
- [ ] 断开所有 `QgsProject` / `iface` / `canvas` 信号；
- [ ] 断开所有逐图层信号（`featureAdded`、`editingStarted`、`geometryChanged` 等）；
- [ ] 断开所有面板/对话框信号；
- [ ] 移除 `QAction`、菜单项、工具栏图标；
- [ ] 移除 Dock / 关闭浮动面板；
- [ ] 清理 `QgsRubberBand`、`QgsVertexMarker`、临时图形项；
- [ ] 清理缓存（`layer_id` 集合、模板缓存、索引）；
- [ ] 恢复被插件修改的全局状态（拓扑编辑开关、地图工具、标注开关）；
- [ ] 每个 disconnect 独立 `try/except (TypeError, RuntimeError)`；
- [ ] 重载插件后不重复连接、不重复弹窗。

---

## 6. RTTI 防护六层

### 6.1 为什么需要

QGIS 的 `QgsMapLayer`、`QgsFeature`、`QgsProject` 等是 C++ 对象，Python 侧只是包装。图层被删除、工程被关闭后，Python 变量仍指向已释放的 C++ 对象，访问即抛：

```text
RuntimeError: wrapped C/C++ object of type QgsVectorLayer has been deleted
```

或更隐蔽地返回无效值，导致崩溃、错改其他图层、下拉框残留已删除图层。

**根本原则**：**永远不要长期持有 layer 对象；只持有 `layer_id` 字符串，用时重新 `mapLayer(id)` 并校验。**

### 6.2 六层防护

| 层 | 规则 | 实现 |
|----|------|------|
| **L1 只缓存 ID** | 成员变量、信号参数、UI item data 全部存 `layer_id` 字符串 | `self._tracked_layer_ids: set[str]`；`item.setData(layer.id(), Qt.UserRole)` |
| **L2 解析 + 双重校验** | `mapLayer(id)` 后必须 `isinstance` + `sip.isdeleted` + `isValid` | 统一 `_safe_layer(layer_id)` |
| **L3 双订阅** | 同时订阅 `layersWillBeRemoved`（清 id）和 `layersRemoved`（重建 UI） | `_on_layers_will_be_removed` / `_on_layers_removed` |
| **L4 guard flag** | 程序化改 UI/状态时置 guard，防信号回环 | `_suppress_*` 布尔字段 |
| **L5 完整断开** | `unload`/`cleanup` 每个 disconnect 独立 try/except | `(TypeError, RuntimeError)` 都要挡 |
| **L6 测试验证** | RTTI 六子测：基本/持久化/防护/动态增删/过滤/cleanup | `test_verify_rtti_protection.py` |

### 6.3 统一安全解析函数

```python
from qgis.core import QgsProject, QgsMapLayer, QgsVectorLayer
from qgis.PyQt import sip

def safe_vector_layer(layer_id: str):
    """L2：id → live layer，任何一步不满足都返回 None。"""
    if not isinstance(layer_id, str) or not layer_id:
        return None
    try:
        layer = QgsProject.instance().mapLayer(layer_id)
    except RuntimeError:
        return None
    if layer is None:
        return None
    if not isinstance(layer, QgsMapLayer):
        return None
    if sip.isdeleted(layer):
        return None
    if layer.type() != QgsMapLayer.LayerType.VectorLayer:
        return None
    if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        return None
    return layer
```

**调用规则**：

- 任何从 id 取图层的地方都必须走这个函数；
- 取到后立即使用，不跨事件循环保存；
- 如果一次操作中多次使用，可在函数内部局部持有，但不要放到 `self`。

### 6.4 guard flag 与 `blockSignals` 的边界

`blockSignals(True)` 只对控件自身发出的信号有效。以下场景**不能**依赖它：

- `QgsCheckableComboBox.checkedItemsChanged` 源自内部 model，`blockSignals` 拦不住（`ClipIntersection` 实测）；
- 图层树 model 的 `dataChanged`；
- 某些 QGIS 内部信号在 `setChecked` / `setItemCheckState` 时仍会发射。

**正确做法**：用显式 guard：

```python
def _restore_state(self):
    self._suppress_save = True
    try:
        self.checkbox.setChecked(True)
        self.combo.setItemCheckState(0, Qt.Checked)
    finally:
        self._suppress_save = False

def _on_state_changed(self):
    if self._suppress_save:
        return
    self._save_state()
```

### 6.5 L1 的常见遗漏

| 场景 | 错误 | 正确 |
|------|------|------|
| 信号槽参数 | `lambda fid, lyr=layer: ...` 捕获 layer | `lambda fid, lid=layer.id(): self._do(lid, fid)` |
| UI item | `item.setData(layer)` | `item.setData(layer.id(), Qt.UserRole)` |
| 缓存 | `self._layers[layer.id()] = layer` | `self._layer_ids.add(layer.id())` |
| 渲染器信号 | 捕获 renderer 对象不清理 | 存 `(renderer, slot)`，图层移除/渲染器替换时断开 |
| 逐层信号 | 不记录连接句柄，unload 无法断 | `self._layer_slots[lid][signal_name] = slot` |

### 6.6 RTTI 六子测

每次涉及图层订阅/缓存/下拉的功能，必须补/跑以下六项：

1. **基本行为**：插件 `initGui` / `unload` 不抛异常；
2. **持久化**：工程保存/重载后状态正确；
3. **防护**：删除图层后，缓存/下拉/信号不访问已删除对象；
4. **动态增删**：运行中新增/删除图层，UI 与缓存同步；
5. **过滤完备性**：候选图层过滤不包含非矢量、不可见、不可编辑、已删除图层；
6. **cleanup 不抛**：重复 `unload`、工程关闭时 `unload` 均不抛。

### 6.7 特殊陷阱

- `QgsProject.instance().mapLayer(id)` 本身可能抛 `RuntimeError`，必须包 try；
- `sip.isdeleted(obj)` 对 `None` 会抛异常，先判空；
- 图层被删除后，`layer.id()` 仍可读，但其他方法可能崩；缓存 id 是安全的；
- 工程关闭/新建时不要依赖逐层信号，`cleared` 必须兜底清理；
- `QgsLayerTreeView` 的 model 在工程切换后可能换对象，缓存 model 会悬空。

---

## 7. 编辑事务与数据安全

### 7.1 编辑状态检查

```python
def _ensure_editable(layer):
    if layer is None or not layer.isValid():
        return False
    if not layer.isEditable():
        if not layer.startEditing():
            return False
    return True
```

**规则**：

- 写回前必须确认图层可编辑；
- 如果插件自己开启了编辑，操作结束后是否关闭要明确（通常保持开启，交给用户）；
- 不要假设 `startEditing()` 一定成功（只读数据源、锁冲突会失败）。

### 7.2 标准编辑事务

```python
def apply_changes(layer, changes):
    """changes: [(fid, new_geom or None)]，None 表示删除。"""
    if not _ensure_editable(layer):
        return False

    if not layer.beginEditCommand("批量修改"):
        return False

    ok = True
    try:
        for fid, geom in changes:
            if geom is None:
                if not layer.deleteFeature(fid):
                    ok = False
                    break
            else:
                if not layer.changeGeometry(fid, geom):
                    ok = False
                    break
    except Exception:
        ok = False
    finally:
        if ok:
            layer.endEditCommand()
        else:
            layer.destroyEditCommand()
    return ok
```

**规则**：

- 一个逻辑操作 = 一个 `beginEditCommand` / `endEditCommand`；
- 中途失败用 `destroyEditCommand()` 撤销该命令内所有修改；
- 不要把整个插件会话包成一个命令（undo 粒度太粗）；
- `changeGeometry` / `deleteFeature` / `addFeature` 的返回值必须检查。

### 7.3 整批原子回滚

当一次操作跨多个图层、多个要素，要求「要么全成功，要么全回退」时，记录 undo 栈位置：

```python
start_positions = {
    lid: layer.undoStack().index()
    for lid, layer in layers.items()
}

try:
    for layer in layers.values():
        layer.beginEditCommand("整批处理")
        ...
        layer.endEditCommand()
except Exception as exc:
    # 1. 先销毁当前未结束的命令
    if active_layer is not None:
        active_layer.destroyEditCommand()

    # 2. 每个图层回退到操作前的位置
    for lid, layer in layers.items():
        stack = layer.undoStack()
        target = start_positions[lid]
        while stack.canUndo() and stack.index() > target:
            stack.undo()

    # 3. 提示用户
    ...
```

**禁止**：用 `changeGeometry(fid, original_geom)` 逐要素还原。原因：

- 会再产生一次编辑命令，undo 栈变脏；
- 原几何可能已被其他操作改变；
- 多部件/属性/删除操作无法完整还原。

**参考**：`ClipIntersection._execute_clip` 的 `_undo_positions` + `destroyEditCommand` + `stack.undo()` 整批回滚。

### 7.4 `commitChanges()` 失败的语义

**必须**：

- 失败后**不要** `rollBack()`；
- 保留编辑缓冲区，图层保持编辑状态；
- 记录 `layer.commitErrors()`，提取失败 FID；
- 下次保存/提交时重试；
- 向用户显示可定位的失败列表。

```python
def _commit_layer(layer):
    if not layer.isModified():
        return True
    if layer.commitChanges():
        return True

    errors = layer.commitErrors()
    failed_fids = _extract_failed_fids(errors, layer)
    _show_commit_error_dialog(layer, failed_fids)
    # 关键：不 rollBack，不 stopEditing 丢弃缓冲区
    return False
```

**为什么**：`templateimportgeopackage` 曾在 7 处 commit 失败路径调用 `rollBack()`，导致用户未提交编辑全部丢失。QGIS 原生语义是「提交失败保留缓冲区，用户修正后重试」。

### 7.5 负 FID 与提交后重映射

QGIS 新增要素在提交前使用负 FID。涉及「新增后还要引用该要素」的功能必须处理：

- 用负 FID 作为临时 key 缓存状态（如模板名）；
- 提交后 `committedFeaturesAdded` 信号会给出正式 FID，需要重映射；
- `FID_NULL`（`-2^63`）表示提交时未能生成 FID，需要映射到编辑缓冲区中的 `addedFeatures`；
- 提交失败时，失败 FID 可能是负值或 `FID_NULL`，弹窗定位要用缓冲区 FID。

`AttributeTemplateFiller` 用 `_feature_template_cache[layer_id][fid]` 按负 FID 锁定模板；`templateimportgeopackage` 的 `_extract_fids_from_commit_errors` 处理 `FID_NULL` 映射。

### 7.6 `addFeature` / `updateFeature` 陷阱

| 陷阱 | 后果 | 正确做法 |
|------|------|----------|
| `addFeature` 后再 `updateFeature` 补字段 | 覆盖 ATF 等 `featureAdded` 监听器已写入的字段 | 直接 `addFeature`，属性一次给全；失败再回退 |
| `setAttribute(fid, None)` 期望数据库自增 | 被 `addFeature` 覆盖，主键冲突 | 跳过主键/类主键字段，让数据库自增 |
| 用 `layer.addFeature()` 的返回值当要素 | 返回 `bool`，不是要素 | 需要要素时用 `addFeatures()` 返回的列表，或提交后按 FID 查 |
| `provider.addFeature()` 与 `layer.addFeature()` 混用 | 返回值/编辑栈行为不同 | 明确用哪一层；插件编辑优先 `layer.addFeature()` |
| 复制属性时连主键一起复制 | `UNIQUE constraint failed: fid` | `_copy_attrs_skipping_keys` 跳过主键和类主键名 |

### 7.7 主键与类主键字段

**必须跳过**：

- `dataProvider().pkAttributeIndexes()` 返回的主键索引；
- 命名启发式：`fid` / `id` / `ogc_fid` / `objectid` / `object_id` / `pk`（不区分大小写）。

```python
def is_key_field(layer, name):
    idx = layer.fields().indexOf(name)
    if idx in set(layer.dataProvider().pkAttributeIndexes()):
        return True
    return name.strip().lower() in {"fid", "id", "ogc_fid", "objectid", "object_id", "pk"}
```

**用途**：属性模板、孔洞填充继承、融合复制属性、任何 `addFeature` 前的字段拷贝。

### 7.8 编辑状态变化会切换地图工具

QGIS 在 `editingStopped` / `editingStarted` 时会自动切换地图工具（例如提交后切回 Pan，开始编辑后切到编辑工具）。插件如果在这两个信号前后需要保持自己的工具，必须：

1. 在触发 commit/startEditing **之前**捕获当前 map tool；
2. 操作完成后 `setMapTool(pre_tool)` 恢复；
3. 用 `blockSignals` + `RuntimeError` 防护。

`templateimportgeopackage` 的 `_restore_map_tool` 就是为此新增；`holeFilling` / `topologyEditing` 也都有类似恢复逻辑。

### 7.9 GPKG 长期编辑维护

| 问题 | 处理 |
|------|------|
| WAL 膨胀 | 定期 `wal_checkpoint(TRUNCATE)`；崩溃后无残留帧 |
| RTree 碎片 | 编辑密集期结束后 `VACUUM` |
| BLOB 页面碎片 | `VACUUM` |
| 撤销栈膨胀 | `commitChanges()` 会清空撤销临时表；或提供「清理撤销历史」 |
| 提交失败 | 保留缓冲区，定位失败 FID，下次重提 |

**规则**：

- `VACUUM` 需要独占锁，必须在无编辑、无渲染读锁时执行；
- 优先用 GDAL `ExecuteSQL("VACUUM")` + `busy_timeout`，比 raw `sqlite3` 更可靠；
- 不要在自动保存定时器里做 `VACUUM`；
- `wal_checkpoint(TRUNCATE)` 让 WAL 归零，复制文件更安全；
- 任何 VACUUM/清理操作前必须弹窗确认，并记录/恢复编辑状态。

### 7.10 数据安全红线

- 不修改用户原始数据文件；调试用副本；
- 批量删除/清空/覆盖导出必须二次确认；
- 写回前验证新几何有效；无效则跳过并记录，不写坏数据；
- 失败时优先「保留原数据 + 报告」，而不是「尽力写入部分结果」；
- 任何 `rollBack()` 调用都要问一句：这是丢弃用户编辑，还是回退插件自己的临时操作？

---

## 8. 几何处理

### 8.1 每一步都校验

QGIS 几何操作可能返回 `None`、`NULL`、空几何、无效几何。**必须**在每个操作后检查：

```python
def is_usable(geom):
    return (
        geom is not None
        and not geom.isNull()
        and not geom.isEmpty()
        and geom.isGeosValid()
    )
```

**检查顺序**：

1. `geom is None`；
2. `geom.isNull()`；
3. `geom.isEmpty()`；
4. `geom.isGeosValid()`（需要 GEOS 的操作前）；
5. 操作后重复 1–4。

### 8.2 常用操作语义

| 操作 | 语义 | 注意 |
|------|------|------|
| `geom.combine(other)` | **并集（UNION）** | 不是「合并相邻几何」；边界点接触可能产生 MultiPolygon |
| `geom.difference(other)` | 差集 | 结果空 → 通常删除要素 |
| `geom.intersection(other)` | 交集 | 结果可能为空/多部件 |
| `geom.buffer(0, 5)` | 修复无效几何 | 优先于 `makeValid()`，避免 GEOS 死锁 |
| `QgsGeometry.unaryUnion(list)` | 多个几何并集 | 掩膜/合并模板时用；结果需再校验 |
| `geom.polygonize()` | 线→面 | 孔洞检测、围合区域提取 |
| `geom.makeValid()` | 修复 | 可能死锁/改变形状；项目经验优先 `buffer(0, 5)` |
| `geom.closestSegmentWithContext(pt)` | 最近段查找 | O(log N)，替代暴力扫环 |
| `geom.isGeosEqual(other)` | 几何等价 | 判断操作是否实际改变几何 |

### 8.3 无效几何策略

```python
def repair_or_none(geom):
    if geom is None or geom.isNull() or geom.isEmpty():
        return None
    if geom.isGeosValid():
        return geom
    fixed = geom.buffer(0, 5)
    if fixed is None or fixed.isNull() or fixed.isEmpty() or not fixed.isGeosValid():
        return None
    return fixed
```

**规则**：

- 修复失败 → 跳过该要素并记录，不写回；
- 修复后的几何要与原几何做面积/覆盖范围对比，偏差过大要拒绝；
- 原始数据本身退化/自交时，提前 `isGeosValid` 预筛，避免后续算法崩溃；
- 不把「修复成功」等同于「语义正确」，拓扑结果还要验证。

### 8.4 MultiPolygon / 多部件

**处理原则**：

- 算法通常只处理一个部件：取最大部件（`max(parts, key=area)`），并明确告知用户；
- 写回时检查图层几何类型：单部件图层 + 多部件结果，要么拆分逐个 `addFeature`，要么拒绝；
- 拆分写回时，每个新要素复制原属性（跳主键），并验证所有部件并集等于原结果；
- 不要静默把 MultiPolygon 写进 Polygon 图层。

**代码骨架**：

```python
def explode_if_needed(layer, fid, geom):
    if not geom.isMultipart():
        return [(fid, geom)]

    parts = [QgsGeometry.fromPolygonXY(poly) for poly in geom.asMultiPolygon()]
    if not QgsWkbTypes.isMultiType(layer.wkbType()):
        return [(fid, parts[0])] + [(None, p) for p in parts[1:]]
    return [(fid, geom)]
```

> 实际工程中，`ClipIntersection._write_clip_result` 对单部件图层做了「首部件 changeGeometry + 其余 addFeature 复制属性 + 并集校验」。

### 8.5 Z / M 维度

- 计算几何（面积、缓冲、规则化、求交）前，先降为 2D；
- 写回时是否保留 Z 要明确：多数插件输出 2D；
- `shapely` 不支持 Z 的布尔运算，`regular_buildings` 在转换时取 `(x, y)`；
- 不要假设 `asWkt()` 一定可被 shapely 解析（3D/M/曲线类型可能失败），失败要捕获。

### 8.6 CRS 与投影

**规则**：

- 距离、面积、缓冲、容差等物理量，必须在**投影坐标系**下计算；
- 地理坐标系（4326）先投影到米制 CRS（3857 或本地 UTM/工程 CRS），算完再转回；
- 跨 CRS 图层求交/裁切，先统一到同一 CRS；
- 面积用 `QgsDistanceArea` 测地面积，不能用平面面积代替（3857 在高纬度会虚高）；
- 精度容差 CRS 感知：地理 CRS 下 1° 与投影 CRS 下 1m 完全不同。

```python
def to_metric(geom, src_crs, dst_crs, project):
    xform = QgsCoordinateTransform(src_crs, dst_crs, project)
    g = QgsGeometry(geom)
    if g.transform(xform) != Qgis.GeometryOperationResult.Success:
        return None
    return g
```

**陷阱**：`QgsGeometry.transform()` 成功返回 `0`。判断必须写 `!= Qgis.GeometryOperationResult.Success` 或 `!= 0`，不能写 `if not g.transform(...)`。

### 8.7 精度与容差

**经验体系**（`topologyEditing`）：

- 统一精度 `_prec = 0.001`（投影米，1mm）；
- `_round_coord(coord, prec)` 把坐标舍入到网格；
- `_dedup_ring(ring, prec)` 去除环内连续重复顶点；
- 写回时，相邻要素共享节点也要 round 到同一网格，消除 0.1mm 级缝隙；
- 精度参数直接取 `prec`，不要从 `tol` 反推（曾因 `prec = tol * 0.001` 在网格边界产生零长段/自交）；
- 平方距离函数返回平方值，比较阈值要 `** 2`；
- 地理 CRS 下有效阈值会被放大，比较前要 `/ scale` 平面化。

**规则**：

- 容差是业务决策，不是魔法数；写进 spec 和配置常量；
- 不同工具使用同一套精度体系，不各自定义；
- 精度变化必须回归真实数据（微小面片、共点边、T 型接头）。

### 8.8 拓扑写回

当修改一个要素的共享边时，相邻要素必须同步修改：

1. 建立共享顶点/边索引（DCEL 或空间索引）；
2. 找到所有引用该边的要素；
3. 计算每个要素的新环；
4. 所有受影响要素在同一事务/同一批写回；
5. 写回后验证：
   - 每个新几何 `isGeosValid()`；
   - 共享节点坐标完全一致；
   - 相邻要素无缝隙/无重叠；
   - 要素数、面积在合理范围。

**规则**：宁可跳过无法安全写回的要素，也不写坏拓扑。`topologyEditing` 的 `_writeback_with_transaction` 在任一要素失败时 `undoStack().undo()` 并回滚该图层本次命令。

### 8.9 几何代码模板

```python
def process_feature(layer, fid, mask):
    feat = layer.getFeature(fid)
    if not feat.isValid() or not feat.hasGeometry():
        return "skip"

    geom = feat.geometry()
    if not is_usable(geom):
        return "invalid"

    result = geom.difference(mask)
    if result is None or result.isNull():
        return "failed"

    if result.isEmpty():
        # 完全被裁掉 → 删除
        return "delete" if layer.deleteFeature(fid) else "failed"

    if not result.isGeosValid():
        result = result.buffer(0, 5)
    if not is_usable(result):
        return "failed"

    # 可选：与理论结果对比，防止 GEOS 异常
    if mask is not None and not mask.isEmpty():
        overlap = result.intersection(mask)
        if overlap is not None and not overlap.isEmpty() and overlap.area() > 1e-6:
            return "topology_error"

    return "ok" if layer.changeGeometry(fid, result) else "failed"
```

### 8.10 几何陷阱速查

| 陷阱 | 后果 | 正确做法 |
|------|------|----------|
| 不检查 `None` / `isNull` / `isEmpty` | 崩溃或写空几何 | 每步校验 |
| 用 `combine()` 当「合并相邻」 | 得到 MultiPolygon/意外并集 | 明确并集语义，检查多部件 |
| 用 `makeValid()` 修复杂几何 | GEOS 死锁/卡死 | 优先 `buffer(0, 5)` |
| 地理 CRS 直接算距离/面积 | 数值荒谬 | 投影到米制 |
| 平面面积当真实面积 | 高纬度虚高 | `QgsDistanceArea` + `setSourceCrs` |
| 精度从 `tol` 反推 | 网格边界零长段/自交 | 直接使用 `prec` |
| 平方距离与普通阈值比较 | 阈值放大平方倍 | `resolve_tol ** 2` |
| 共享节点不统一 round | 邻接缝隙 0.1mm | 邻居要素一起 round |
| 多部件结果写单部件图层 | 数据损坏/渲染异常 | 拆分或拒绝 |
| 3D 几何直接参与布尔运算 | 异常/丢 Z | 先降 2D |

---

## 9. QGIS API 兼容性与陷阱

### 9.1 版本基线

- 最低：QGIS **3.40**（`metadata.txt` `qgisMinimumVersion=3.40`）；
- 开发/验证：`C:\Apps\QGIS340`；
- Python：QGIS 自带 `apps/Python312/python.exe`；
- 改 API 前先查：

```bash
python -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"
grep -rn "toMapCoordinates" <项目目录>
```

### 9.2 高频 API 约定

| API | 正确用法 | 备注 |
|-----|----------|------|
| `iface.mapCanvas()` | 方法调用 | 不是属性 |
| `canvas.mapSettings().destinationCrs()` | 取画布 CRS | 跨 CRS 转换用 |
| `QgsCoordinateTransform(src, dst, project)` | 构造转换 | 第三参数传 `QgsProject.instance()` 或 `transformContext()` |
| `layer.addFeature(feature)` | 返回 `bool` | 需检查 |
| `layer.addFeatures(features)` | 返回 `(bool, list)` | 解构 |
| `provider.addFeature(feature)` | 返回 `bool`，不返元组 | 与 layer 层不同 |
| `QgsSpatialIndex.addFeature(feature)` | 加索引 | `intersects(rect)` 返回 FID 列表 |
| `QgsVectorFileWriter.writeAsVectorFormatV3` | `SaveVectorOptions` + `QgsCoordinateTransformContext` | QGIS 3.x 标准写法 |
| `QgsGeometry.transform(xform)` | 成功返回 `0` | 判断 `!= Qgis.GeometryOperationResult.Success` |
| `QgsDistanceArea.measureArea(geom)` | 先 `setSourceCrs` + `setEllipsoid` | 可能返 `NaN`，要 `isfinite` |
| `QgsGeometry.combine()` | 并集 | 不是「合并相邻」 |
| `QgsTolerance.defaultTolerance(layer, mapSettings)` | CRS 感知容差 | 替代手写像素换算 |
| `QgsRubberBand` | `reset()` + `scene().removeItem()` | 只 `reset()` 可能留图形项 |
| `QgsCheckableComboBox` | guard flag | `blockSignals` 拦不住 `checkedItemsChanged` |
| `QgsEditFormConfig` | `setSuppress(...)` 后 `layer.setEditFormConfig(config)` | 改前后都要设置 |
| `QgsCategorizedSymbolRenderer` | `classAttribute()` / `categories()` | 分类字段和类别列表 |
| `QgsLayerTreeModelLegendNode.RuleKeyRole` | `ruleKey()` 与 `category.uuid()` 比对 | 定位图例分类 |
| `QgsProject.writeEntry/readEntry` | `readEntry` 返回 `(value, ok)` | 取 `[0]` 并判空 |
| `QSettings` | `QSettings().value(key, default, type=str)` | 跨版本用字符串 |
| `QgsProject.instance().ellipsoid()` | 可能返回 `NONE` | 兜底 `WGS84` |

### 9.3 API 陷阱表

| # | 错误做法 | 后果 | 正确做法 | 出处 |
|---|----------|------|----------|------|
| 1 | `if not geom.transform(xform):` | 成功返回 0，`not 0` 为 True，全部跳过 | `if geom.transform(xform) != 0:` | regular_buildings |
| 2 | `iface.mapCanvas`（不加括号） | 拿到绑定方法，后续全错 | `iface.mapCanvas()` | ClipIntersection |
| 3 | `ok = layer.addFeatures(features)` 当 bool | 实际是元组，恒真 | `ok, added = layer.addFeatures(...)` | 通用 |
| 4 | `provider.addFeature()` 期待元组 | 属性错误 | provider 返回 bool | templateimportgeopackage |
| 5 | `QgsCheckableComboBox.blockSignals(True)` 防回环 | 信号仍发，状态被覆盖 | guard flag | ClipIntersection |
| 6 | `QgsDistanceArea` 不 `setSourceCrs` | 投影坐标当经纬度，NaN/巨错 | `setSourceCrs(layer.crs(), ctx)` | regular_buildings / topologyEditing |
| 7 | `measureArea` 结果不判 `NaN` | NaN 参与比较，静默错误 | `math.isfinite` 兜底平面面积 | regular_buildings |
| 8 | `combine()` 当「合并相邻面」 | 得到 MultiPolygon | 明确并集，检查 `isMultipart()` | ClipIntersection |
| 9 | `setAttribute(fid, None)` 期望自增 | 被 addFeature 覆盖/主键冲突 | 跳过主键字段 | holeFilling |
| 10 | `addFeature` 后 `updateFeature` 补字段 | 覆盖 ATF 已写字段 | 一次给全属性 | holeFilling |
| 11 | `QgsRubberBand.reset()` 不 removeItem | 画布残留图形项 | `reset()` + `scene().removeItem()` | ClipIntersection |
| 12 | `visibilityChanged` 判断 Dock 关闭 | 拖拽浮动触发 hide/show，误停功能 | `closeEvent` 拦截 | templateimportgeopackage |
| 13 | `restoreGeometry` 在 `setVisible` 前 | 布局重排覆盖位置 | `restoreDockWidget` 优先 | templateimportgeopackage |
| 14 | 创建 Dock 时立刻 `addDockWidget` | 锁定区域，无法切换 | 恢复时再 add | templateimportgeopackage |
| 15 | 不连 `QgsProject.cleared` | 新建工程后旧数据残留 | 必连 | AttributeTemplateFiller |
| 16 | `layerTreeView().clicked` 只连一次 | QGIS 内部断开后失效 | 工程加载/清空时重连 | AttributeTemplateFiller |
| 17 | 缓存 `QgsMapLayer` 对象 | 删除后访问崩溃 | 只缓存 id | 全部 |
| 18 | `commitChanges()` 失败后 `rollBack()` | 丢用户编辑 | 保留缓冲区 + 报错 | templateimportgeopackage |
| 19 | `changeGeometry(original)` 回滚 | undo 栈脏/还原不全 | `undoStack().undo()` | ClipIntersection |
| 20 | 长循环不 `processEvents()` | 主线程冻结/图层消失假象 | 每 N 次调用 | topologyEditing |
| 21 | 用 `toMapCoordinates` 不查版本 | 3.40+ 签名不符 | `toMapCoordinatesF` | templateimportgeopackage |
| 22 | 手改 `resources_rc.py` | 下次编译被覆盖 | 改 `.qrc` 后重编译 | 全部 |
| 23 | 部署目录留 `.pyd` | 旧 `.pyd` 优先于 `.py`，修复无效 | 删除 `.pyd`，纯 `.py` | regular_buildings / templateimportgeopackage |
| 24 | `QgsProject.instance().mapLayer(id)` 不包 try | 工程关闭时抛 RuntimeError | try + isinstance + sip | 全部 |
| 25 | `sip.isdeleted(None)` | 抛异常 | 先判空 | 全部 |
| 26 | 用 `QSettings` 存 bool 对象 | PyQt 跨版本行为不一致 | 存 `"true"/"false"` 字符串 | templateimportgeopackage |
| 27 | 用 `QgsApplication.setMaxUndoDepth` | QGIS 3.40 不存在 | `QSettings /undo/maxUndoDepth` | templateimportgeopackage |
| 28 | 在 `featureAdded` 槽里立即读 `isModified` | 尚未更新 | `QTimer.singleShot(0, ...)` | templateimportgeopackage |
| 29 | 在编辑状态变化后不恢复 map tool | 工具被 QGIS 切走 | 操作前捕获、finally 恢复 | templateimportgeopackage |
| 30 | 跨 CRS 直接 `intersects` | 结果错误/漏检 | 先统一 CRS | ClipIntersection |

### 9.4 API 取证流程

改任何不确定的 API 前：

1. `python -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"`；
2. `grep -rn "<api_name>" <项目目录>` 看现有用法；
3. 查官方文档/本机源码；
4. 写 10 行最小脚本，在 QGIS headless 环境打印签名/返回值；
5. 把结论写进 spec 或代码注释。

**禁止**：把「我觉得应该是」写进代码；把「网上某版本」当成当前版本。

---

## 10. 图层、属性与符号化

### 10.1 候选图层过滤链

任何「选择/框选/批处理」功能的候选图层必须统一过滤：

```text
矢量图层
  ∧ 几何类型匹配工具（面 / 线 / 线+面 / 点）
  ∧ 图层树可见（node.isVisible()）
  ∧ 可编辑（layer.isEditable()）
  ∧ 未被用户排除（exclude combo 未勾选）
  ∧ 不是已删除/无效图层
```

**规则**：

- 过滤链只实现一次，所有工具复用；
- 新功能不得自设一套「参与图层」规则；
- 读取候选前强制刷新一次面板下拉，消除信号时序窗口；
- 下拉存在但为空时返回空，不要静默 fallback 到全图层；
- 无面板（未激活/测试）时才 fallback 到图层树读取。

**参考**：`topologyEditing._collect_target_layers` 是所有工具统一的参与图层入口；`ClipIntersection._iter_candidate_layers` 是单插件内的统一候选生成器。

### 10.2 排除图层下拉的语义

- 下拉列出「候选池」；
- **勾选 = 排除**，未勾选 = 参与计算；
- 勾选状态要跨刷新保持（记录 id 集合，刷新后恢复）；
- 图层删除时同步清理勾选状态；
- 下拉候选随图层树增删、显隐、编辑状态变化实时刷新；
- 刷新时用 guard flag 防 `setItemCheckState` 信号回环。

**常见错误**：

- 把「勾选」理解成「选中参与」，导致语义反转；
- 图层删除后勾选集合残留旧 id；
- 刷新下拉时触发 `checkedItemsChanged`，把程序状态写回工程；
- 面板打开期间新图层加入，编辑信号未连接，切换编辑状态不刷新（`topologyEditing` 2026-08-11 修复）。

### 10.3 字段处理

**字段名匹配**：

- 大小写不敏感；
- 不用手工 `split('_')[0]` 猜模板名；
- 字段缺失/类型不符时降级，不崩溃；
- 多图层字段交集要排除系统主键（`fid` / `ogc_fid` / `id` / `objectid`）。

**字段复制**：

```python
def copy_attrs_skipping_keys(target, source_layer, source_feature):
    for field in source_layer.fields():
        name = field.name()
        if is_key_field(source_layer, name):
            continue
        idx = target.fields().indexOf(name)
        if idx >= 0:
            target.setAttribute(idx, source_feature[name])
```

**字段默认值**：

- 新增要素的默认值可来自图层默认值表达式、模板、或插件逻辑；
- 默认值写入后不要再用 `updateFeature` 覆盖；
- 时间戳字段要明确时区（工程中统一东八区 `+0800`）；
- 空值是否保留要明确：属性模板「空值保留」是业务决策，不是默认行为。

### 10.4 模板 / 分类标签匹配

**规则**：

- 标签 → 模板名的匹配必须走统一谓词，不在各处手写 `split`；
- 精确匹配优先，去序号兜底；
- 匹配失败返回 `None`，不要抛异常；
- 匹配规则写进文档和测试。

**示例**（`AttributeTemplateFiller`）：

```python
import re

def label_matches_template(label, template_name):
    # 1. 精确：河流_12010000 ↔ 河流
    if label.split("_")[0] == template_name:
        return True
    # 2. 去首部数字：要素自重合_重合 ↔ 1要素自重合
    stripped = re.sub(r"^\d+", "", template_name)
    return label.split("_")[0] == stripped
```

### 10.5 渲染器与标注

| 任务 | API | 注意 |
|------|-----|------|
| 分类渲染 | `QgsCategorizedSymbolRenderer` | `classAttribute()`、`categories()`、`category.label()` |
| 规则渲染 | `QgsRuleBasedRenderer` | 递归 `rootRule().children()`，`ruleKey()` |
| 符号预览 | `QgsSymbolLayerUtils.symbolPreviewPixmap` | 32x32，失败给占位符 |
| 标注 | `QgsPalLayerSettings` + `QgsVectorLayerSimpleLabeling` | 字体/颜色/位置统一配置 |
| 标注开关 | `layer.setLabelsEnabled(bool)` | 改后 `triggerRepaint()` |
| 符号序列化 | `QDomDocument` + `QgsSymbol.exportNamedStyle` | 失败返回 None |

**规则**：

- 渲染器替换后要 `triggerRepaint()`，图层树图标才会刷新；
- 规则渲染的「其他」类别要显式兜底，不能只写 `NOT IN`；
- 标注字段为空时不要留下分隔符（如 `字段1_字段2` 中字段2为空 → 仅字段1）；
- 符号配置来自外部 JSON/Excel 时，字段/符号缺失要降级，不崩溃；
- 图例图标与模板匹配要用同一套标签规则。

### 10.6 状态持久化双通道

| 通道 | 作用域 | 用途 | 恢复顺序 |
|------|--------|------|----------|
| `QgsProject.writeEntry` | 跟随工程 | 工程特有配置（模板、图层列表、标注字段） | 优先 |
| `QSettings` | 全局（跨工程/重启） | 用户偏好（面板位置、默认开关、上次字段） | 兜底 |

**规则**：

- 工程值优先，缺失时回退 `QSettings`，再回退硬编码默认；
- 布尔值存 `"true"/"false"` 字符串；
- `readEntry` 返回 `(value, ok)`，取 `[0]` 并判空；
- 程序化恢复 UI 时用 guard flag，防回写；
- 面板关闭只保存状态，不停止后台功能（`templateimportgeopackage` 的 `closeEvent` 模式）；
- Dock 位置恢复优先 `restoreDockWidget`，失败再 `addDockWidget` + `restoreGeometry`；
- `addDockWidget` 只在恢复时调用一次，创建时不加区域；
- `setObjectName()` 是 `restoreDockWidget` 生效的前提。

### 10.7 新增几何类型支持清单

以 `templateimportgeopackage` 为例，新增一种几何类型必须同步：

1. `config_constants.py` 的 `GeometryTypeMapping.CHINESE_TO_QGIS` 增加映射；
2. `symbol_factory.py` 的 `create_symbol()` 增加符号分支；
3. 主文件的 `_apply_single_symbol()` / 分类渲染分支增加 case；
4. `_apply_labeling()` 的几何分组分支；
5. `layer_auto_manager.py` 的标注/可见图层过滤（如涉及）；
6. 用 `QgsWkbTypes.LineGeometry` / `PolygonGeometry` / `PointGeometry` 分组自动覆盖 Multi* 派生类型；
7. 更新 `docs/plugin-dev-guide.md` 的几何类型表；
8. 补一个最小诊断：构造该类型图层 → 应用符号 → 断言渲染器类型/符号非空。

**禁止**：只改一处映射就宣称支持；不测试 Multi* / 曲线 / 3D 变体。

### 10.8 数据契约

当插件与外部系统（Web、协同插件、Excel 模板）交换数据时：

- 契约文档独立成 `docs/web_api_json_template.md` 或类似文件；
- 写端和读端使用同一套键名、类型、默认值；
- 提供 `test/test_core_parity.py` 之类的等价性测试；
- 契约变更要版本化，旧数据要能降级读取；
- 示例 JSON 放进文档，字段含义写清楚；
- 不在代码里硬编码「另一端的字段名」，用映射表。

---

## 11. UI 与交互

### 11.1 面板选型

| 类型 | 适用 | 优点 | 缺点 |
|------|------|------|------|
| `QDockWidget` | 常驻工具面板 | 可停靠、可浮动、可保存布局 | 占空间、布局恢复复杂 |
| 浮动 `QWidget`（canvas viewport 子控件） | 轻量工具条、引导提示 | 不占 Dock 区域、贴近画布 | 需自己处理拖动/定位/缩放 |
| `QDialog` | 参数配置、预览确认 | 模态聚焦、易布局 | 阻塞交互 |
| 非模态 `QDialog` | 预览表、批量结果 | 可同时看画布 | 需管理生命周期/关闭 |

**经验**：

- 需要长期常驻、用户会拖拽布局 → Dock；
- 只需要几个开关、且要贴着画布 → 浮动面板；
- 一次性参数 → 对话框；
- 需要边看预览边操作 → 非模态对话框 + `WA_DeleteOnClose`。

### 11.2 布局与视觉

- 单行工具条：`QHBoxLayout`，`spacing=1`，边距 `(8,4,8,4)`；
- 引导面板：`QVBoxLayout`，`spacing=4`，边距 `(12,8,12,8)`，圆角 8px；
- 最小宽度：工具条 350px，引导 200px（按内容调整）；
- 分隔用 `QLabel("│")` 或 `QFrame` 横线，不滥用；
- 颜色用语义色（成功绿、失败红、警告橙），集中定义；
- 高 DPI：用 `QIcon` 多尺寸或矢量生成，不硬编码像素；
- 中文界面文案集中管理（`STRINGS` + `tr()`），便于统一修改。

### 11.3 信号设计

**规则**：

- 面板只发射「用户意图」信号，不直接操作图层；
- 信号参数用基础类型/id，不传 QGIS 对象；
- 信号名用过去式/名词：`clip_requested`、`holes_selected`、`source_layers_changed`；
- 面板内部状态变化 → `*_changed`；用户动作 → `*_requested` / `*_clicked`；
- 跨层通信优先信号，不要面板直接持有 handler。

**示例**：

```python
class MyPanel(QWidget):
    run_requested = pyqtSignal()
    layer_filter_changed = pyqtSignal()

    def _on_run_clicked(self):
        self.run_requested.emit()
```

### 11.4 程序化 UI 更新的 guard

任何「代码改 UI → UI 发信号 → 又改状态」的链路都要 guard：

```python
self._syncing = True
try:
    self.combo.clear()
    for layer in layers:
        self.combo.addItem(layer.name(), layer.id())
    self.combo.setCurrentIndex(index)
finally:
    self._syncing = False

def _on_combo_changed(self, index):
    if self._syncing:
        return
    ...
```

**注意**：`blockSignals` 不是万能的（见 §6.4），guard 更可靠。

### 11.5 预览对话框

批量操作的结果预览：

- 非模态：`setModal(False)`；
- 关闭即销毁：`setAttribute(Qt.WA_DeleteOnClose)`；
- 表格列：序号 / 源 / 目标 / 指标 / 状态；
- 单击行 → 画布高亮（源红、目标蓝），再点取消；
- 双击 FID → 缩放定位；
- 宽度贴合列宽 + 边距 + 滚动条；
- 执行按钮只对勾选行生效；
- 关闭/切工具时清理高亮和临时图形。

**宽度贴合**：

```python
QTimer.singleShot(0, self._fit_width_to_columns)
# 宽度 = 列宽和 + 布局边距 + 可见滚动条宽 + 边框
```

### 11.6 反馈与日志

| 场景 | 方式 |
|------|------|
| 操作成功 | `iface.messageBar().pushSuccess(...)` 或状态标签 |
| 操作失败 | `pushWarning` / `pushCritical` + 详细日志 |
| 过程信息 | `QgsMessageLog.logMessage(msg, "PluginName", Qgis.Info)` |
| 调试 | `QgsMessageLog`，不用 `print` |
| 长任务 | 进度条 / `processEvents` / 状态文本 |
| 批量结果 | 汇总「N 成功, M 失败, K 跳过」 |

**规则**：

- 日志通道名用插件名，便于过滤；
- 异常日志带 `traceback.format_exc()`；
- 用户可见错误要能定位（FID、图层名、操作）；
- 不要用弹窗报「正常跳过」的信息，避免打扰。

### 11.7 进度与事件泵

```python
from qgis.PyQt.QtWidgets import QApplication

for i, item in enumerate(items):
    process(item)
    if i % 1000 == 0:
        QApplication.processEvents()
```

**规则**：

- 构建/查询空间索引：每 1000 段/要素调用一次；
- 大批量写回：每 N 个要素调用一次；
- 事件泵可能重入（用户点击按钮），要禁用执行按钮/加 `_running` guard；
- 不要在每个要素循环里都 `processEvents`，开销大。

### 11.8 RubberBand 与临时图形

```python
self.band = QgsRubberBand(self.canvas, QgsWkbTypes.PolygonGeometry)
self.band.setColor(QColor(255, 0, 0, 80))
self.band.setWidth(2)
self.band.setToGeometry(geom, None)

# 清理
self.band.reset()
scene = self.canvas.scene()
if scene is not None and self.band.scene() is scene:
    scene.removeItem(self.band)
self.band = None
```

**规则**：

- 一个工具的生命周期内复用 band，不要每次新建；
- 工具反激活/卸载时清理；
- 高亮多个要素时用列表管理；
- 不要用 band 显示大量要素（性能差），用临时图层或渲染缓存。

### 11.9 UI 刷新

编辑后必须刷新：

```python
layer.triggerRepaint()
self.canvas.refresh()
widget.update()
```

**注意**：

- `triggerRepaint()` 是异步的，不要期待立即重绘；
- 图层树图标变化要 `layer.emitStyleChanged()` 或重建 model；
- 标注开关后要 `triggerRepaint()`；
- 面板状态标签更新不依赖重绘。

### 11.10 交互细节

- `ESC` 退出当前选择/绘制模式；
- 右键菜单提供「仅选 / 取消 / 清除」；
- 单击 vs 双击的语义要明确（单击选择、双击执行/定位）；
- 小位移（<5px）当单击，不触发框选；
- 拖拽中途右键要清理起点和 band，防残留；
- 工具切换/工程关闭时清理所有临时状态；
- 鼠标光标用 `CrossCursor` / `PointingHandCursor` 提示模式；
- 禁用按钮要有 tooltip 说明原因。

### 11.11 UI 检查清单

- [ ] 面板/对话框在无工程、无图层时也能打开，不崩；
- [ ] 图层增删/显隐/编辑状态变化后面板同步；
- [ ] 程序化更新不触发回写（guard）；
- [ ] 关闭/重开面板状态保持；
- [ ] 工具切换/卸载后无残留 band/高亮；
- [ ] 长任务有进度/可取消/不冻结；
- [ ] 错误提示可定位（FID/图层/操作）；
- [ ] 中文文案无乱码，字体/图标在高 DPI 下正常。

---

## 12. 性能

### 12.1 先测量，再优化

**规则**：

- 任何性能优化前，先用 `TimeLogger` / `time.perf_counter()` / `QgsMessageLog` 记录基线；
- 明确目标数据量（要素数、顶点数、图层数、段数）；
- 优化后用同一数据复测，记录提升倍数；
- 不凭感觉优化，不为「看起来更快」引入复杂度。

```python
class TimeLogger:
    def __init__(self, name, log=print):
        self.name, self.log = name, log
    def __enter__(self):
        self.t0 = time.perf_counter()
    def __exit__(self, *exc):
        self.log(f"{self.name}: {time.perf_counter() - self.t0:.3f}s")
```

### 12.2 空间索引优先

**规则**：

- 任何「图层内找附近/相交要素」都用 `QgsSpatialIndex`；
- 任何「线段对求交」先用 bbox/空间索引粗筛，再精确求交；
- 段级索引用单 `QgsFeature` 复用 + 显式 `setId` 映射；
- 段索引按层缓存复用，同一层出现在多个层对只建一次；
- 查询侧每段一次 bbox 查询，避免手写网格的重复命中。

**实测**：

- `topologyEditing` 融合：全 DCEL 扫描 `O(S×E)` → `feature→edge` 索引 `O(1)`，140s → 0.09s；
- `topologyEditing` 大要素 ref 修正：暴力扫全环 0.436s → `closestSegmentWithContext` 0.005s；
- `topologyEditing` 修形：大要素优化 3.4s → 1.1s；
- 手写网格 cell 重叠导致同段对重复命中约 79×，段级索引后 1:1。

### 12.3 索引与缓存

| 缓存 | 失效时机 | 注意 |
|------|----------|------|
| 图层空间索引 | 要素增删/几何变化 | 用 `featureAdded`/`featureDeleted`/`geometryChanged` 失效 |
| 段级索引 | 图层几何变化 | 按 layer_id 缓存，写回后清 |
| DCEL | 写回/图层变化 | 全量重建约 0.1s，可接受则不做增量 |
| 掩膜并集 | 模板组合变化 | 用组合 key 缓存 |
| 模板/符号图标 | 渲染器变化 | 监听 `rendererChanged` / `symbolsChanged` |
| 字段交集/下拉候选 | 图层增删/显隐/编辑态 | 面板刷新时重建 |

**规则**：

- 缓存 key 必须包含所有影响结果的维度；
- 写回后主动失效，不要依赖「下次应该会重建」；
- 缓存不要持有 layer 对象，只存 id 或纯数据；
- 缓存大小有上限，避免无限增长。

### 12.4 避免 O(N²)

常见 O(N²) 场景：

- 每个要素与全部要素求交；
- 每个图层与全部图层两两比较；
- 每次查询都重建索引；
- 每次 UI 刷新都遍历全图层树。

**替代**：

- 空间索引粗筛候选；
- 面积降序 + 已定稿索引（`FixedIndex`）限制比较范围；
- 按层对循环，层内用索引；
- 增量缓存。

### 12.5 批量操作

- 一个逻辑批处理一个 `beginEditCommand`，不要逐要素一个命令；
- 批量 `addFeatures` 优于逐个 `addFeature`（注意返回值）；
- 批量写 GPKG 时用事务，避免逐要素隐式提交；
- 批量符号/标注设置后一次性 `triggerRepaint`；
- 批量查询用 `QgsFeatureRequest` 限制字段/范围，不取全表。

### 12.6 几何访问效率

```python
# 推荐：直接读 C++ double 数组，避免创建 QgsPointXY
from qgis.core import QgsLineString
for part in geom.constGet().parts():
    ring = part.exteriorRing()
    if isinstance(ring, QgsLineString):
        pts = [(ring.xAt(i), ring.yAt(i)) for i in range(ring.numPoints())]

# 不推荐：asMultiPolygon() 创建大量临时对象
```

**规则**：

- 大几何遍历用 `constGet().parts()` + `xAt/yAt`；
- 写回时复用未修改环的原始 `QgsPointXY`；
- 用 `isdisjoint` / bbox 跳过不相交的环；
- 超大要素（>5000 顶点）先按视域裁切，再参与算法；
- 裁切后要修正 ref 指向全环的 ring_idx/seg_idx。

### 12.7 主线程与事件泵

- 构建索引每 1000 段 `processEvents`；
- 查询每 2 万段 `processEvents`；
- 大批量写回每 N 个要素刷新一次状态；
- 事件泵期间禁用重复执行按钮；
- 不要在事件泵里弹模态框。

### 12.8 性能门槛

每个工程应为关键路径设定门槛，写进测试：

| 场景 | 数据量 | 门槛（示例） |
|------|--------|--------------|
| 单要素查询 | 1000 要素 × 1 图层 | < 50ms |
| 全图层规则化 | 3982 要素 | < 10s |
| 融合邻接查找 | 3725 要素 / 30.7 万边 | < 1s |
| 修形单次 | 大要素 4 万顶点裁切后 | < 2s |
| UI 面板刷新 | 100 图层 | < 200ms |

**规则**：门槛按项目实际调整；回归测试记录实际耗时；明显退化要定位原因。

### 12.9 性能检查清单

- [ ] 是否用空间索引替代全表扫描？
- [ ] 是否避免每要素重建索引？
- [ ] 是否缓存了可复用的并集/掩膜/规则？
- [ ] 是否有 O(N²) 的两两比较？
- [ ] 大几何是否裁切/降维？
- [ ] 长循环是否事件泵？
- [ ] 批量写回是否单事务？
- [ ] 是否测量并记录优化前后耗时？
- [ ] 是否设置了性能回归门槛？

---

## 13. 测试与诊断

### 13.1 测试原则

1. **测部署代码**：诊断脚本加载的是部署目录的模块，不是源码目录的内嵌副本。避免「测试的是旧代码/另一份代码」。
2. **真实数据优先**：纯算法用构造数据，端到端用真实 GPKG 副本。
3. **可重复**：脚本自带数据构造/清理，不依赖人工准备。
4. **可判定**：每个断言输出 PASS/FAIL，最后汇总并 `sys.exit(0/1)`。
5. **最小复现**：修 bug 先写一个能稳定复现的最小脚本，再改代码。
6. **覆盖失败路径**：不只测成功，测空几何、无效几何、只读图层、删除图层、重复卸载。

### 13.2 部署代码加载模板

```python
# -*- coding: utf-8 -*-
import os, sys, types, importlib.util

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

PLUGIN_DIR = r"C:\Users\<user>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\<plugin>"
sys.path.insert(0, os.path.dirname(PLUGIN_DIR))

pkg = types.ModuleType("<plugin>")
pkg.__path__ = [PLUGIN_DIR]
sys.modules["<plugin>"] = pkg

def load(name):
    full = f"<plugin>.{name}"
    spec = importlib.util.spec_from_file_location(full, os.path.join(PLUGIN_DIR, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod

# 按依赖顺序预加载子模块
for sub in ("resources_rc", "resources", "utils", "my_handler", "my_map_tool", "my_panel"):
    load(sub)

plugin_mod = load("<plugin>")
```

### 13.3 Headless QGIS 环境

```python
from qgis.core import QgsApplication, QgsProject, QgsVectorLayer, QgsGeometry, QgsFeature, QgsPointXY
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QApplication, QMainWindow

QgsApplication.setPrefixPath("C:/Apps/QGIS340/apps/qgis-ltr", True)
qgs = QgsApplication([], False)
qgs.initQgis()

# QgsApplication 本身是 QApplication 子类；已有实例就复用，避免重复创建
app = QApplication.instance() or QApplication([])
main = QMainWindow()
canvas = QgsMapCanvas(main)
main.setCentralWidget(canvas)
```

**环境变量**：

```bash
QGIS_PREFIX_PATH=C:/Apps/QGIS340/apps/qgis-ltr
QT_QPA_PLATFORM=offscreen
QGIS_DISABLE_MESSAGE_HOOK=1
```

**Mock iface**：至少实现 `mapCanvas()`、`layerTreeView()`、`mainWindow()`、`activeLayer()`、`setActiveLayer()`、`messageBar()`、`addDockWidget()`、`removeDockWidget()`、`addToolBarIcon()`、`removeToolBarIcon()`、`addPluginToMenu()`、`removePluginMenu()`。

### 13.4 直接运行型诊断脚本模板

```python
"""诊断：<主题>

覆盖：
- 1a ...
- 1b ...
"""
import os, sys, traceback

OUT = os.path.join(os.path.dirname(__file__), "result.txt")
log = open(OUT, "w", encoding="utf-8")

def L(msg):
    print(msg)
    log.write(msg + "\n")
    log.flush()

stats = []
def check(name, cond, detail=""):
    stats.append((name, bool(cond)))
    L(f"  {'PASS' if cond else 'FAIL'} {name} {detail}")

L("=" * 70)
L("诊断：<主题>")
L("=" * 70)

try:
    # 构造数据 / 调用业务 / 断言
    check("1a 基本行为", True)
    check("1b 边界", some_result is not None)
except Exception:
    L(traceback.format_exc())
    stats.append(("exception", False))

passed = sum(1 for _, ok in stats if ok)
total = len(stats)
L(f"Summary: {passed}/{total} passed")
log.close()
sys.exit(0 if passed == total else 1)
```

**规则**：

- 文件头 docstring 列出覆盖项；
- 输出同时写控制台和结果文件，便于 AI/人复查；
- 每个断言有唯一名称；
- 失败不中断（除非环境初始化失败），跑完汇总；
- 退出码反映结果。

### 13.5 pytest 使用边界

- 纯静态分析/纯算法可以用 pytest；
- 需要 QGIS 环境的测试，`pytest test/` 全目录收集可能崩（C++ access violation），要配置 `conftest.py` 的 `collect_ignore`；
- 直接运行型脚本（顶层创建 `QApplication` / 写 `sys.stdout`）不要被 pytest 收集；
- pytest 风格测试也必须在 QGIS 环境运行，不能用系统 Python。

### 13.6 测试矩阵

| 类型 | 是否启 QGIS | 数据 | 示例 |
|------|-------------|------|------|
| 纯算法单元 | 否 | 构造 dataclass/几何 | DCEL 构建、规则化、去重叠 |
| 适配层 | 是 | 内存图层 | 几何↔快照、写回 |
| 业务流程 | 是 | 内存图层 + mock iface | 检测→预览→执行 |
| RTTI 六子测 | 是 | 内存图层 + 工程增删 | 缓存/下拉/卸载 |
| UI 交互 | 是 | 真实 QGIS/offscreen | 面板信号、持久化、拖动 |
| 真实数据回归 | 是 | GPKG 副本 | 端到端要素数/面积/重叠 |
| 性能回归 | 是 | 目标量级数据 | 耗时门槛 |

### 13.7 真实数据回归

**规则**：

- 使用数据副本，不直接改原始数据；
- 记录输入要素数、输出要素数、面积范围、重叠对数；
- 几何结果断言用「无重叠」「面积保持区间」「顶点数范围」，不要用浮点全等；
- 失败样例保留 FID，便于复查；
- 回归脚本命名带数据/FID：`diagnose_fid3959.py`、`diag_break_fid8_2.py`。

### 13.8 性能回归

- 固定数据、固定参数、固定环境；
- 记录基线耗时和当前耗时；
- 门槛用「不超过基线 X 倍」或绝对上限；
- CI/本地运行时间过长时，标记为手动回归。

### 13.9 RTTI 测试

必须覆盖：

1. 基本 init/unload；
2. 工程保存/重载状态；
3. 删除图层后访问缓存；
4. 运行中增删图层；
5. 候选过滤完备性；
6. 重复 unload / 工程关闭 unload 不抛。

### 13.10 调试协议

遇到 bug：

1. **复现**：写最小脚本/步骤，稳定复现；
2. **取证**：日志、打印关键状态、检查几何/字段/信号；
3. **假设**：写出「如果 X 则 Y」的可验证假设；
4. **验证**：用最小脚本验证假设，不直接改生产代码；
5. **修复**：最小改动；
6. **回归**：跑相关测试 + 真实数据；
7. **记录**：把根因写进 dev-guide 的「已知问题/历史变更」。

**禁止**：

- 凭猜测连续改多个地方；
- 一次改多个变量，无法判断哪个生效；
- 不写复现脚本就宣称修复；
- 删除/绕过失败测试。

### 13.11 验证命令速查

```bash
# 语法
PYTHONPATH="C:/Apps/QGIS340/apps/qgis-ltr/python;." \
  "C:/Apps/QGIS340/apps/Python312/python.exe" -m py_compile <files>

# QGIS 环境诊断
cmd //c "C:\Apps\QGIS340\bin\python-qgis-ltr.bat" test/<script>.py

# QGIS Python 直接跑
PYTHONPATH="C:/Apps/QGIS340/apps/qgis-ltr/python;." \
  "C:/Apps/QGIS340/apps/Python312/python.exe" test/<script>.py

# 版本
python -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"
```

### 13.12 测试数据管理

- 测试数据放 `test/data/` 或项目外部固定路径；
- 不把大 GPKG 提交到插件包；
- 脚本中数据路径用常量，便于换机；
- 数据缺失时脚本输出「跳过」并返回成功/明确状态，不崩溃；
- 不修改原始数据；需要写时复制到临时目录。

---

## 14. 部署与发布

### 14.1 源目录 vs 部署目录

- **源目录**：开发、编辑、测试脚本、文档；
- **部署目录**：`.../QGIS/QGIS3/profiles/default/python/plugins/<plugin>`；
- 永远在源目录改代码，部署后验证；
- 不要在部署目录直接改代码（会被下次部署覆盖，且容易丢失）。

### 14.2 部署脚本模板

```bash
#!/usr/bin/env bash
set -e

SRC="<项目源目录>"
DEST="C:/Users/<user>/AppData/Roaming/QGIS/QGIS3/profiles/default/python/plugins/<plugin>"

mkdir -p "$DEST/docs" "$DEST/test"

# 1. 复制代码与元数据
cp "$SRC"/*.py "$SRC"/metadata.txt "$SRC"/icon*.png "$DEST/"

# 2. 复制子包（如有）
for dir in core common dcel tools template_import_core; do
  if [ -d "$SRC/$dir" ]; then
    mkdir -p "$DEST/$dir"
    cp -r "$SRC/$dir/"* "$DEST/$dir/"
  fi
done

# 3. 文档与测试
cp "$SRC"/docs/*.md "$DEST/docs/" 2>/dev/null || true
cp "$SRC"/test/*.py "$DEST/test/" 2>/dev/null || true

# 4. 清理生成物与旧编译产物
rm -rf "$DEST/__pycache__" "$DEST"/*/__pycache__
find "$DEST" -name "*.pyd" -delete
```

### 14.3 禁止 `.pyd`

QGIS 的 Python 扩展模块加载优先级：`.pyd` > `.py`。部署目录残留旧 `.pyd` 会让所有 `.py` 修复失效。

**规则**：

- 发布包只含 `.py`；
- 部署脚本显式删除 `.pyd`；
- 不使用 Cython/`encryptPlugins` 编译流程（除非有明确的源码保护需求并接受维护成本）；
- 部署后确认目录无 `.pyd`。

### 14.4 资源编译

- 改 `resources.qrc` 后重新编译 `resources_rc.py`；
- 不手改 `resources_rc.py` / `resources.py`；
- 图标优先程序化生成（`generate_icons.py`），便于统一风格和多尺寸；
- 图标文件控制在合理大小（避免 2MB 级 PNG）。

### 14.5 版本与变更记录

- `metadata.txt` 的 `version` 每次发布递增（时间戳）；
- `docs/plugin-dev-guide.md` 末尾「历史变更」记录日期 + 变更 + 影响；
- 破坏性变更（配置键、数据格式、API）要写迁移说明；
- 不删除旧配置键的读取逻辑，先兼容再淘汰。

### 14.6 生效方式

- 重启 QGIS；
- 或 Plugin Reloader `Ctrl+F5`；
- 重载后检查：工具栏按钮、菜单项、信号是否重复、面板是否残留；
- 重载失败时看 QGIS 日志/ Python 错误面板。

### 14.7 发布包检查

- [ ] 只含运行所需文件（`.py`、`metadata.txt`、`icon.png`、`resources_rc.py`、docs）；
- [ ] 无 `__pycache__`、`.pyd`、`.pyc`、测试数据、临时日志；
- [ ] `metadata.txt` 版本/最低 QGIS 版本正确；
- [ ] `__init__.py` 入口可用；
- [ ] 所有 import 在目标 QGIS 环境可解析；
- [ ] 资源文件路径用 `os.path.dirname(__file__)`，不写绝对路径；
- [ ] 无硬编码本机路径（`C:\Users\diyou\...`、`C:\doc2\...`）；
- [ ] 无调试 `print`、无测试开关默认打开；
- [ ] 文档已更新。

### 14.8 回滚

- 部署前备份当前部署目录（或保留上一版本压缩包）；
- 发布失败时恢复上一版本；
- 数据格式变更要提供回滚/迁移脚本；
- 记录每次发布的内容和验证结果。

---

## 15. 文档规范

### 15.1 三层文档

| 层 | 文件 | 内容 | 读者 |
|----|------|------|------|
| 规则层 | `CLAUDE.md` | 纪律、禁止事项、命令、项目特有规则 | AI / 开发者 |
| 架构层 | `docs/plugin-dev-guide.md` | 模块职责、类/方法、流程、信号表、已知问题 | 开发者 |
| 设计层 | `docs/superpowers/specs` / `docs/superpowers/plans` | 单次功能的设计与实施计划 | 评审 / 交接 |

**原则**：

- 规则层不写架构，架构层不写规则，避免两份矛盾；
- 同一内容只写一处，其他位置链接；
- 设计文档按日期命名，历史可追溯；
- 代码行为变更必须同步对应层。

### 15.2 `CLAUDE.md` 写什么

**应写**：

- 项目定位与最低 QGIS 版本；
- 执行纪律（立即修复、先取证、刷新 UI、事务包裹）；
- 项目特有的 API 陷阱；
- 构建/测试/部署命令；
- 不引入的依赖；
- 文档单一事实源约定；
- 关键架构入口链接。

**不应写**：

- 完整类/方法清单（放 dev-guide）；
- 大段算法说明（放 dev-guide 或专题文档）；
- 会快速过期的行号（可作辅助，但不作为主索引）；
- 与代码无关的背景故事。

### 15.3 `plugin-dev-guide.md` 写什么

**应写**：

- 插件概述、元数据；
- 文件结构与模块职责；
- 核心类/方法表；
- 处理流程（文字流程图）；
- 信号连接总表；
- 数据流/持久化；
- RTTI 落地映射；
- 测试覆盖；
- 已知问题；
- 历史变更。

**要求**：

- 方法表带简短职责，不只列名字；
- 流程用代码块画箭头图；
- 信号表写「发送者 / 信号 / 接收者」；
- 已知问题写「现象 / 根因 / 现状」；
- 行号可写，但方法名必须可检索。

### 15.4 spec / plan 写什么

见 §3.4 / §3.5。补充：

- spec 的「非目标」和「备选方案」是评审重点；
- plan 的任务粒度、文件路径、测试步骤是执行重点；
- 完成后在 spec 顶部加「状态：已实施 / 部分实施 / 已废弃」；
- 与最终实现不一致的地方，在 plan 末尾写「实际差异」。

### 15.5 专题文档

适合独立成篇的内容：

- 性能优化（`gpkg_performance_guide.md`）；
- 外部数据契约（`web_api_json_template.md`）；
- 算法调研（`dcel-topology-survey.md`）；
- 属性表单逻辑（`attribute-form-logic.md`）；
- 独立工具 README。

**规则**：专题文档要有明确的适用边界和更新责任人；主文档链接过去，不复制。

### 15.6 文档风格

- 中文为主，代码/API/字段名保留英文；
- 一句话说清结论，再展开原因；
- 用表格对比「错误做法 / 后果 / 正确做法」；
- 代码示例可运行、可复制；
- 不写「可能」「大概」；不确定就标注「待验证」；
- 日期用 `YYYY-MM-DD`；
- 版本/行号标注来源。

### 15.7 行号与代码引用

- 行号会漂移，方法名/类名才是稳定索引；
- 引用代码时优先 `文件::方法名`，行号放括号辅助；
- 大段代码不复制进文档，链接到文件；
- 文档中的代码片段要与实际代码同步，避免「文档代码能跑、实际代码不同」。

### 15.8 变更记录

在 `plugin-dev-guide.md` 末尾维护：

```markdown
## 历史变更

- 2026-08-11 修复 X：根因 …；影响 …；验证 test_xxx.py（N 子测）。
- 2026-08-05 新增 Y：…。
```

**规则**：

- 每条写日期、变更、根因/动机、验证方式；
- 不写「优化代码」这种无信息量的条目；
- 破坏性变更要标注迁移方式。

### 15.9 落地方式

**新项目**：

1. 把本规程复制到 `docs/PyQGIS开发规范.md`；
2. `CLAUDE.md` 顶部写一句：`通用规范见 docs/PyQGIS开发规范.md；本文件只记项目特有规则。`
3. 建立 `docs/plugin-dev-guide.md`，按 §15.3 填架构；
4. 建立 `docs/superpowers/specs/` 和 `docs/superpowers/plans/` 目录；
5. 建立 `test/` 和第一个 RTTI 诊断脚本；
6. 从 §19.1 新插件检查清单开始。

**存量项目**：

1. 先保留现有 `CLAUDE.md` 的项目特有规则；
2. 删除与通用规范重复的架构描述，改为链接；
3. 把散落在代码注释/对话中的陷阱，收敛到 `dev-guide` 的「已知问题」；
4. 补 RTTI 六子测和至少一个真实数据回归；
5. 按 §19 检查清单逐项补齐，不要求一次完成。

**AI 会话开场提示**（可直接粘贴）：

```text
请先阅读：
1. 项目根目录 CLAUDE.md
2. docs/PyQGIS开发规范.md（通用规程）
3. docs/plugin-dev-guide.md（本插件架构）
本次任务按规程 §3.12 执行卡推进；改代码前先给出现状调查和验证计划。
```

### 15.10 规则适用性

| 规则 | 默认级别 | 强制条件 / 说明 |
|------|----------|------------------|
| RTTI 六层 | 强制 | 涉及图层订阅、缓存、图层下拉 |
| 编辑事务 | 强制 | 修改矢量图层数据 |
| 几何校验 | 强制 | 涉及任何几何运算 |
| 测地面积 | 强制 | 涉及面积/距离阈值 |
| 纯算法分离 | 应当 | 算法复杂或需要独立测试 |
| 独立管道 | 可选 | 需要脱离 QGIS 批处理 |
| 双通道持久化 | 应当 | 有工程级/用户级配置 |
| DCEL/拓扑索引 | 可选 | 涉及共享边/邻接写回 |
| 预览对话框 | 可选 | 批量操作需要人工确认 |
| 自动保存/WAL | 可选 | 长期编辑 GPKG |

---

## 16. 代码风格

### 16.1 基本格式

- UTF-8，文件头 `# -*- coding: utf-8 -*-`（工程惯例，保留）；
- 4 空格缩进，不使用 Tab；
- 一行一条语句，避免分号；
- 行宽建议 ≤ 120 字符，长表达式换行对齐；
- 顶层定义之间空两行，类内方法之间空一行；
- 公开模块/类/函数写 docstring；
- 复杂分支写「为什么」，不写「是什么」。

### 16.2 导入顺序

```python
# 1. 标准库
from __future__ import annotations
import os
import re
from dataclasses import dataclass

# 2. QGIS / PyQt
from qgis.core import QgsProject, QgsVectorLayer, QgsGeometry
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QAction

# 3. 本地模块
from .utils import safe_vector_layer
```

**注意**：

- `sip` 导入要兼容两种路径：

```python
try:
    from PyQt5 import sip
except ImportError:
    from qgis.PyQt import sip
```

- 不在模块顶层导入会触发 GUI/初始化的重型模块；
- 循环依赖用函数内导入或 `TYPE_CHECKING`。

### 16.3 类型与数据结构

- 公共函数写类型标注；
- 纯算法输入/输出用 `dataclass`，快照类用 `frozen=True`；
- 避免 `dict[str, Any]` 满天飞，定义明确结构；
- 用 `Optional[...]` / `| None` 明确可空；
- 不用可变默认参数（`def f(x=[])`）。

```python
@dataclass(frozen=True)
class Snapshot:
    feature_id: int
    layer_id: str
    rings: tuple[tuple[tuple[float, float], ...], ...]

@dataclass
class ModifiedFeature:
    feature_id: int
    layer_id: str
    new_rings: list[list[tuple[float, float]]]
```

### 16.4 错误处理

| 场景 | 做法 |
|------|------|
| 槽函数访问 C++ 对象 | `try/except RuntimeError`，静默或日志 |
| 清理/断开信号 | 每个 disconnect 独立 `try/except (TypeError, RuntimeError)` |
| 几何操作失败 | 返回 `None`/状态码，不抛到 UI |
| 业务异常 | 捕获 → 回滚/跳过 → 用户提示 → 日志带 traceback |
| 配置/文件缺失 | 降级默认值 + 日志，不崩 |
| 编程错误（不应发生） | 让异常暴露，不吞 |

**禁止**：

- 裸 `except:`；
- `except Exception: pass` 吞掉业务错误（清理路径除外，但要日志）；
- 用异常做正常控制流（可用返回值/状态）。

### 16.5 日志

```python
from qgis.core import QgsMessageLog, Qgis

def log_info(msg):
    QgsMessageLog.logMessage(msg, "MyPlugin", Qgis.Info)

def log_warn(msg):
    QgsMessageLog.logMessage(msg, "MyPlugin", Qgis.Warning)

def log_error(msg):
    QgsMessageLog.logMessage(msg, "MyPlugin", Qgis.Critical)
```

**规则**：

- 通道名 = 插件名；
- 用户可见错误要同时写日志；
- 日志包含上下文（图层名、FID、操作、参数）；
- 不在循环里刷同一条日志；
- 生产代码不用 `print`（诊断脚本可以）。

### 16.6 注释与 docstring

- 模块 docstring：职责、输入输出、依赖边界；
- 类 docstring：职责、生命周期、关键状态；
- 方法 docstring：做什么、参数、返回、异常；
- 复杂算法：写「为什么这样算」「边界条件」；
- 陷阱修复：写「曾经的错误做法 + 后果」，防止回退；
- 不写「增加一个变量」这种无信息量注释。

### 16.7 常量与配置

- 魔法数/字符串集中到 `config_constants.py`；
- 默认参数写常量名，不写裸值；
- 字段名/表名映射用字典；
- 颜色/尺寸/字体集中定义；
- 环境相关路径不写死在代码里（用 `__file__` 或配置）。

### 16.8 模块规模与拆分

- 单文件 > 1500 行：评估拆分；
- 单文件 > 3000 行：必须拆分或说明；
- 单类 > 40 个公开方法：职责过多；
- 单函数 > 100 行：拆成步骤函数；
- 纯算法与 QGIS 代码分开文件；
- UI 构建与业务逻辑分开。

### 16.9 代码评审清单

- [ ] 是否有未处理的 `None` / 空几何 / 无效几何？
- [ ] 是否检查了 `addFeature` / `changeGeometry` / `deleteFeature` 返回值？
- [ ] 是否包了编辑事务？失败是否 `destroyEditCommand`/undo？
- [ ] 是否缓存了 layer 对象？
- [ ] 是否在 `unload` 断开了新增信号？
- [ ] 是否用了未取证 API？
- [ ] 是否引入新依赖？
- [ ] 是否在 UI 线程做长循环？
- [ ] 是否更新了文档/测试？
- [ ] 是否有调试代码/绝对路径残留？

---

## 17. 安全与合规

### 17.1 数据安全

- 任何写操作前确认图层可编辑、数据源可写；
- 批量操作前备份或使用副本；
- 破坏性操作二次确认；
- 失败时保留原数据，不写半成品；
- 不静默删除要素；
- 不在用户不知情的情况下修改工程配置/全局设置。

### 17.2 破坏性操作清单

以下操作必须弹窗确认，并说明影响范围：

- 清空图层/删除全部要素；
- 批量删除要素；
- 覆盖导出文件；
- `VACUUM` / 重建数据库；
- 修改全局拓扑编辑/标注/编辑状态；
- 重置模板/配置；
- 修改其他插件的状态。

### 17.3 CRS 与坐标

- 跨 CRS 操作必须显式转换，不能假设一致；
- 地理 CRS 下不做距离/面积/缓冲；
- 面积/长度用测地计算；
- 坐标转换失败要中止，不写回错误坐标；
- 伪 3857/错误 bbox 数据要提示用户，不能静默算错。

### 17.4 第三方插件冲突

- 修改全局状态（拓扑编辑、捕捉、标注）前记录原状态；
- 操作结束恢复原状态；
- 检测到冲突模式（如压盖/被压盖）时提示并阻止，不强行改；
- 不直接调用其他插件的内部函数，优先信号/公开 API；
- 外部插件未加载时功能降级，不报错。

### 17.5 网络与隐私

- 插件默认不联网；
- 不收集/上传用户数据；
- 不把本机路径、用户名、工程内容写进日志外发；
- 需要联网的功能必须显式说明并提供关闭选项。

### 17.6 文件与 SQL 安全

- 用户输入的表名/字段名拼 SQL 前要转义/白名单；
- 表名归一化（全角→半角、括号→下划线、去空格）并加引号；
- 不执行用户输入的任意 SQL；
- 临时文件放系统临时目录，用完清理；
- 路径拼接用 `os.path.join`，不字符串拼接。

### 17.7 许可与归属

- 保留原作者的版权头/许可；
- 引入第三方代码要确认许可兼容；
- 插件 `metadata.txt` 的作者/仓库信息真实；
- 不删除/篡改他人版权声明。

---

## 18. 反模式速查表

### 18.1 工程与流程

| # | 反模式 | 后果 | 正确做法 |
|---|--------|------|----------|
| 1 | 先写代码，后补 spec | 需求漂移、无法评审 | T2 以上先 spec/plan |
| 2 | 一次改多个问题 | 无法定位回归 | 小步提交，一次一件事 |
| 3 | 只修表象，不找根因 | 同类 bug 反复 | 最小复现 + 取证 + 根因 |
| 4 | 测试加载源码副本 | 测的不是部署代码 | `importlib` 加载部署目录 |
| 5 | 只跑 `py_compile` 就交付 | 运行时崩 | 分层验证 |
| 6 | 不做真实数据回归 | 边界数据出错 | GPKG 副本端到端 |
| 7 | 计划 checkbox 未验证就勾 | 虚假完成 | 每步验证后再勾 |
| 8 | 文档与代码不同步 | AI 读到旧规则 | 改行为同步文档 |
| 9 | 临时脚本留在插件根目录 | 发布包污染 | 放 `test/`，发布时排除 |
| 10 | 硬编码本机路径 | 换机即崩 | `__file__` / 配置 |

### 18.2 架构与代码

| # | 反模式 | 后果 | 正确做法 |
|---|--------|------|----------|
| 11 | 主类包揽一切 | 难维护、难测试 | 主类只做生命周期/调度 |
| 12 | 算法与 QGIS 耦合 | 无法单测/复用 | 纯算法独立模块 |
| 13 | 同一算法两份副本 | 行为漂移 | 单一事实源 + 薄封装 |
| 14 | 魔法数散落 | 改一处漏一处 | `config_constants.py` |
| 15 | 缓存 layer 对象 | 悬空崩溃 | 只缓存 id |
| 16 | 逐层信号不记录句柄 | 无法断开 | `_layer_slots` 记录 |
| 17 | `blockSignals` 当万能 | 信号仍发 | guard flag |
| 18 | 面板直接改图层 | 职责混乱 | 面板发信号，handler 处理 |
| 19 | 工具切换无防重入 | 递归/卡死 | 入口先置空 key |
| 20 | 卸载不清理 band/timer | 残留/崩溃 | 卸载清单 |

### 18.3 数据与几何

| # | 反模式 | 后果 | 正确做法 |
|---|--------|------|----------|
| 21 | 不检查几何有效性 | 写坏数据/崩溃 | 每步 `isUsable` |
| 22 | `combine` 当合并相邻 | MultiPolygon/错误并集 | 明确语义 + 多部件处理 |
| 23 | `makeValid` 修复杂几何 | GEOS 死锁 | `buffer(0,5)` |
| 24 | 地理 CRS 直接算距离 | 数值荒谬 | 投影米制 |
| 25 | 平面面积当真实面积 | 高纬虚高 | `QgsDistanceArea` |
| 26 | 精度从 tol 反推 | 零长段/自交 | 直接用 `prec` |
| 27 | 共享节点不统一 round | 邻接缝隙 | 邻居一起 round |
| 28 | 多部件写单部件图层 | 数据损坏 | 拆分/拒绝 |
| 29 | `commitChanges` 失败 rollBack | 丢用户编辑 | 保留缓冲区 + 报错 |
| 30 | `changeGeometry(original)` 回滚 | undo 栈脏 | `undoStack().undo()` |
| 31 | `addFeature` 后 `updateFeature` | 覆盖 ATF 字段 | 一次给全属性 |
| 32 | 复制属性带主键 | UNIQUE 冲突 | 跳过主键/类主键 |

### 18.4 API 与交互

| # | 反模式 | 后果 | 正确做法 |
|---|--------|------|----------|
| 33 | 凭记忆猜 API | 运行时错 | 取证 |
| 34 | `if not geom.transform()` | 成功返回 0 被误判 | `!= 0` |
| 35 | `iface.mapCanvas` 不加括号 | 拿到方法 | `mapCanvas()` |
| 36 | `addFeatures` 当 bool | 恒真 | 解构元组 |
| 37 | `QgsDistanceArea` 不设 CRS | NaN/巨错 | `setSourceCrs` |
| 38 | 长循环不 processEvents | 冻结 | 分块事件泵 |
| 39 | 在 `featureAdded` 里立即读 `isModified` | 状态未更新 | `singleShot(0)` |
| 40 | 编辑后不恢复 map tool | 工具被切走 | 捕获/恢复 |
| 41 | 不连 `cleared` | 旧数据残留 | 必连 |
| 42 | `visibilityChanged` 判断关闭 | 拖拽误触发 | `closeEvent` |
| 43 | 创建 Dock 即 addDockWidget | 区域锁死 | 恢复时 add |
| 44 | 部署留 `.pyd` | 新代码不生效 | 删除 `.pyd` |
| 45 | 手改 `resources_rc.py` | 被覆盖 | 改 `.qrc` 重编译 |

---

## 19. 检查清单

### 19.1 新插件初始化

- [ ] 目录名/插件名/`metadata.txt` 一致；
- [ ] `__init__.py` 只有 `classFactory`；
- [ ] `metadata.txt` 最低 QGIS 3.40、版本时间戳、图标、分类；
- [ ] 主类只做生命周期/工具栏/调度；
- [ ] 有 `docs/plugin-dev-guide.md` 和 `CLAUDE.md`；
- [ ] 有 `test/` 目录和至少一个诊断脚本；
- [ ] 有 `generate_icons.py` 或图标来源说明；
- [ ] 无 `.pyd`、无 `__pycache__`、无硬编码本机路径；
- [ ] 插件能加载、按钮出现、激活/取消不报错。

### 19.2 新增功能

- [ ] 有 spec（目标/非目标/方案/错误处理/验证）；
- [ ] 有 plan（任务/文件/测试/每步 ≤5 分钟）；
- [ ] 先写失败测试；
- [ ] 实现最小改动；
- [ ] 覆盖空/无效/多部件/跨 CRS/只读/删除图层；
- [ ] RTTI 六子测（如涉及图层订阅/缓存/下拉）；
- [ ] 真实数据回归；
- [ ] UI 在真实 QGIS 中验证；
- [ ] 更新 dev-guide / CLAUDE.md；
- [ ] 部署后重载验证。

### 19.3 修 bug

- [ ] 能稳定复现；
- [ ] 有最小复现脚本；
- [ ] 找到根因（不是猜）；
- [ ] 修复只改必要范围；
- [ ] 加了回归测试；
- [ ] 相关旧测试仍通过；
- [ ] 把根因写进文档/历史变更。

### 19.4 提交前

- [ ] `py_compile` 通过；
- [ ] 相关诊断通过；
- [ ] 插件诊断用 QGIS Python 运行（`python-qgis-ltr.bat`），不是系统 `python`；
- [ ] 若使用 shapely，确认调用的是 QGIS 自带版本，未往 QGIS Python 安装第二个版本；
- [ ] 无调试 `print` / 临时文件 / 绝对路径；
- [ ] 无未处理 TODO（或明确记录）；
- [ ] 无新依赖（或已批准）；
- [ ] 文档已同步；
- [ ] diff 只包含预期文件；
- [ ] 提交说明写清「改了什么/为什么/怎么验证」。

### 19.5 部署前

- [ ] 部署脚本路径正确；
- [ ] 复制了所有新增模块/子包；
- [ ] 复制了 `metadata.txt` / 图标 / 资源；
- [ ] 清理了 `__pycache__` / `.pyd`；
- [ ] 备份了上一版本；
- [ ] 部署后重启/重载；
- [ ] 冒烟测试通过。

### 19.6 发布前

- [ ] 版本号递增；
- [ ] 变更记录完整；
- [ ] 发布包无测试数据/日志/缓存；
- [ ] 所有 import 在目标环境可解析；
- [ ] 无本机路径/用户名/密钥；
- [ ] 许可证/作者信息正确；
- [ ] 在干净环境（另一台机器/新 profile）验证；
- [ ] 回滚方案可用。

### 19.7 AI 自检

每次交付前，AI 必须自问：

1. 我是否读了 `CLAUDE.md` 和 `dev-guide`？
2. 我是否运行了验证命令，并把真实输出写进汇报？
3. 我是否伪造/推测了测试结果？
4. 我是否缓存了 layer 对象或漏断信号？
5. 我是否处理了失败/回滚/数据安全？
6. 我是否引入了未批准依赖或改了生成文件？
7. 我是否更新了文档和 plan？
8. 我是否留下了临时脚本/日志/绝对路径？
9. 我是否只改了预期文件？
10. 我是否用 QGIS Python（而不是系统 Python）跑插件测试？
11. 我是否在 QGIS Python 里装了/升级了 shapely、numpy 等自带库？
12. 用户能否按我的交接说明复现验证？

### 19.8 代码评审

- [ ] 设计是否符合 spec，非目标是否被遵守；
- [ ] 是否有更简单的实现；
- [ ] 边界/失败路径是否覆盖；
- [ ] 是否有数据丢失/写坏几何风险；
- [ ] 是否有 RTTI 漏洞；
- [ ] 是否有性能退化；
- [ ] 是否有安全/合规问题；
- [ ] 测试是否真的测了行为，而不是测了实现；
- [ ] 文档是否与代码一致；
- [ ] 命名/结构是否清晰。

---

## 20. 附录

### 20.1 六个工程索引

| 工程 | 核心文档 | 关键测试 | 典型经验 |
|------|----------|----------|----------|
| `topologyEditing` | `docs/plugin-dev-guide.md`、`docs/dcel-topology-survey.md`、`docs/superpowers/*` | `test/test_verify_rtti_protection.py`、`test/test_extend_detect.py`、`test/test_reshape_integration.py` | DCEL、精度、空间索引、工具防重入、预览对话框 |
| `holeFilling` | `docs/plugin-dev-guide.md`、`docs/superpowers/*` | `test/test_diagnose_hole_fill*.py`、`test/test_verify_floating_panel.py` | 业务委托、polygonize、主键跳过、ATF 监听 |
| `AttributeTemplateFiller` | `docs/plugin-dev-guide.md`、`docs/attribute-form-logic.md` | `test/_debug_rtti_dynamic.py`、`test/test_diagnose_*.py` | 模板持久化、负 FID、编辑表单抑制、图层树同步 |
| `ClipIntersection` | `docs/plugin-dev-guide.md`、`docs/superpowers/*` | `test/test_diagnose_layer_filter.py`、`test/test_topology_regression.py` | 原子回滚、跨 CRS、掩膜缓存、拓扑模式冲突 |
| `regular_buildings` | `docs/plugin-dev-guide.md`、`test/regularize_dedup_tool/README.md` | `test/diagnose_*.py` | 纯算法/薄封装、测地面积、邻域去重叠、管道 |
| `templateimportgeopackage` | `docs/plugin-dev-guide.md`、`docs/gpkg_performance_guide.md`、`docs/web_api_json_template.md` | `test/test_rtti_protection.py`、`test/test_core_parity.py`、`test/test_diagnose_commit_*.py` | 自动保存/WAL、双通道持久化、提交失败定位、共享核心库 |

### 20.2 最小入口模板

```python
# __init__.py
def classFactory(iface):
    from .my_plugin import MyPlugin
    return MyPlugin(iface)
```

```ini
# metadata.txt
[general]
name=我的插件
qgisMinimumVersion=3.40
description=一句话说明
version=202612021200
author=作者/单位
email=name@example.com
about=详细说明
category=Plugins
icon=icon.png
experimental=False
deprecated=False
tags=python,qgis
```

### 20.3 安全解析与事务模板

```python
from qgis.core import QgsProject, QgsMapLayer, QgsVectorLayer
from qgis.PyQt import sip

def safe_vector_layer(layer_id: str):
    if not isinstance(layer_id, str) or not layer_id:
        return None
    try:
        layer = QgsProject.instance().mapLayer(layer_id)
    except RuntimeError:
        return None
    if layer is None or not isinstance(layer, QgsMapLayer):
        return None
    if sip.isdeleted(layer):
        return None
    if layer.type() != QgsMapLayer.LayerType.VectorLayer:
        return None
    if not isinstance(layer, QgsVectorLayer) or not layer.isValid():
        return None
    return layer


def apply_edits(layer, fn):
    """fn(layer) -> bool；失败自动 destroyEditCommand。"""
    if not layer.isEditable() and not layer.startEditing():
        return False
    if not layer.beginEditCommand("插件操作"):
        return False
    try:
        ok = bool(fn(layer))
    except Exception:
        ok = False
    if ok:
        layer.endEditCommand()
    else:
        layer.destroyEditCommand()
    return ok
```

### 20.4 测地面积模板

```python
import math
from qgis.core import QgsDistanceArea, QgsProject

def geodesic_area(layer, geom):
    da = QgsDistanceArea()
    ellipsoid = QgsProject.instance().ellipsoid()
    if not ellipsoid or ellipsoid.upper() == "NONE":
        ellipsoid = "WGS84"
    da.setEllipsoid(ellipsoid)
    da.setSourceCrs(layer.crs(), QgsProject.instance().transformContext())
    area = da.measureArea(geom)
    if not math.isfinite(area):
        area = geom.area()   # 回退平面面积，保证不丢要素
    return area
```

### 20.5 常用命令

```bash
# QGIS 版本
python -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"

# 语法检查
PYTHONPATH="C:/Apps/QGIS340/apps/qgis-ltr/python;." \
  "C:/Apps/QGIS340/apps/Python312/python.exe" -m py_compile <files>

# 运行诊断
cmd //c "C:\Apps\QGIS340\bin\python-qgis-ltr.bat" test/<script>.py

# 资源编译
"C:/Apps/QGIS340/apps/Python312/python.exe" -m PyQt5.pyrcc_main -o resources_rc.py resources.qrc

# 部署（示例）
cp *.py metadata.txt icon.png "$DEST/"
cp -r docs test "$DEST/"
rm -rf "$DEST/__pycache__"
find "$DEST" -name "*.pyd" -delete
```

### 20.6 术语表

| 术语 | 含义 |
|------|------|
| RTTI | Qt/C++ 运行时类型信息；此处指防止访问已删除 C++ 对象的六层防护 |
| L1–L6 | RTTI 六层：只缓存 id / 双重校验 / 双订阅 / guard / 完整断开 / 六子测 |
| DCEL | 双向边链表，用于共享顶点/边的拓扑图 |
| 负 FID | QGIS 新增要素在提交前的临时负数 ID |
| FID_NULL | 提交失败时未生成 FID 的标记（`-2^63`） |
| GPKG | GeoPackage，SQLite 容器 + 空间索引 |
| WAL | SQLite 预写日志，读写不互斥 |
| 测地面积 | 基于椭球的地面真实面积，区别于投影平面面积 |
| 事务命令 | `beginEditCommand` / `endEditCommand` 包裹的一组可撤销编辑 |
| guard flag | 程序化更新 UI/状态时防止信号回环的布尔开关 |
| 事件泵 | 长循环中调用 `QApplication.processEvents()` 防止主线程冻结 |
| 纯算法 | 不依赖 `qgis.core` 的可独立测试模块 |
| 薄封装 | 只转发参数/结果的适配函数，不重复算法 |

### 20.7 规程维护

- 本规程随工程实践更新；
- 新增规则必须来自真实事故/评审结论，不凭空制定；
- 规则冲突时按 §0.2 权威顺序处理；
- 每次修订在下方记录日期、变更、原因。

| 日期 | 版本 | 变更 |
|------|------|------|
| 2026-12-02 | v1.0 | 基于 6 个 QGIS 3.40 插件实践首次成文 |

---

## 结语

这套规程的核心只有一句话：

> **先取证，再动手；小步改，必验证；数据安全高于功能，文档与代码同源。**

QGIS 插件的难点不在「写一个能跑的按钮」，而在「长期、多人/AI 协作下，仍然不丢数据、不写坏几何、不冻界面、不留下悬空对象」。把上述规则变成默认动作，比记住任何一个 API 都重要。
