# e00_to_shp 架构说明

> 本文件只写描述性内容：模块职责、类/方法、流程、信号、数据流、已知问题。
> 规则/禁令/命令写 `CLAUDE.md`，不要在这里重复。

## 1. 概述

- 插件定位：把 ArcInfo E00 交换文件（未压缩 coverage，`EXP  0`）批量转换为 Shapefile（`<e00基名>_<图层名>.shp`），基于 QGIS 自带 GDAL 的 AVCE00 只读驱动。
- 最低 QGIS 版本：3.40（开发/验证：3.40.14-Bratislava）
- 主要入口：工具栏按钮 / 插件菜单「E00 转 SHP」→ `E00ToShpDialog`（模态）
- 依赖：`osgeo.ogr` / `osgeo.gdal`（QGIS 自带）、PyQt5（`qgis.PyQt`）、标准库
- 元数据：`name=E00 转 SHP`，`version=202612301300`，`category=Vector`，`icon=icon.png`

## 2. 文件结构与职责

| 文件/目录 | 职责 | 不应包含 |
|-----------|------|----------|
| `__init__.py` | `classFactory` 懒加载 | 初始化/业务 |
| `e00_to_shp.py` | 主插件类：生命周期、工具栏/菜单、打开对话框 | 几何算法/复杂 UI |
| `e00_to_shp_core.py` | 核心：类型识别、图层探测、逐层转换、覆盖/取消/清理（**不 import qgis**） | Qt/QGIS 对象 |
| `e00_to_shp_dialog.py` | `E00ToShpDialog`（文件树/勾选/输出目录/进度/日志）+ `E00ConvertTask(QgsTask)` | 直接操作 OGR 细节（走 core） |
| `config_constants.py` | 常量：插件名、默认输出子目录、编码、日志通道、文件过滤 | 运行时状态 |
| `generate_icons.py` | 程序化生成 `icon.png`（需桌面会话，不能用 offscreen） | — |
| `metadata.txt` / `icon.png` | 插件元数据 / 图标 | — |
| `deploy.ps1` | 部署 + 清理 `__pycache__`/`.pyd` + 闸门（**纯 ASCII**） | — |
| `docs/` | spec / plan / dev-guide | — |
| `test/` | 诊断脚本（core / plugin / realdata） | — |

## 3. 核心类与方法

### 3.1 `e00_to_shp_core.py`

| 名称 | 职责 |
|------|------|
| `LayerInfo(name, geom_type, feature_count)` | 探测到的图层信息 |
| `E00Inspect(path, kind, message, layers)` | 一个 E00 文件的探测结果 |
| `LayerResult(layer_name, out_path, status, feature_count, message, fields, skipped_fields)` | 单层转换结果；`status ∈ ok / skipped_exists / failed / cancelled` |
| `E00Result(path, kind, ok, message, layers, elapsed)` | 单文件转换结果 |
| `read_e00_header(path)` | 读第一行（去 BOM/空白） |
| `detect_e00_kind(path) -> (kind, message)` | 首行 `EXP <flag>`：`0`→继续看第二非空行 section 头（白名单 `_COVERAGE_SECTION_NAMES`）→`coverage`；否则 `unsupported`（如 `CL7`）；`flag != 0`→`compressed`；缺失/空→`error` |
| `inspect_e00(path)` | `kind != coverage` 直接返回；否则 `ogr.Open` 遍历图层（名称/几何类型/`GetFeatureCount`） |
| `output_path_for(e00_path, out_dir, layer_name)` | `<out_dir>/<e00基名>_<安全化图层名>.shp` |
| `sanitize_layer_filename(name)` | 替换 Windows 文件名非法字符 |
| `_delete_existing(shp_path)` | 删除 shapefile 全套 sidecar（`.shp/.shx/.dbf/.prj/.cpg/.qix/.sbn/.sbx/.shp.xml/.dbf.xml`） |
| `_convert_one_layer(...)` | 建层（`ENCODING=UTF-8`）→ 建字段（失败则跳过并记 `skipped_fields`，`field_map` 映射）→ 逐要素复制（`IsFieldSetAndNotNull`）→ 关闭 → 回读校验 `GetFeatureCount` |
| `convert_e00(path, out_dir, layer_names=None, overwrite=False, progress_cb, cancel_cb, log_cb)` | 主入口：选层→建目录→逐层转换/跳过/覆盖/取消→汇总 `ok/message` |

### 3.2 `e00_to_shp_dialog.py`

| 类/方法 | 职责 |
|---------|------|
| `E00ConvertTask(QgsTask)` | `run()`：逐 `(path, layers)` 调 `core.convert_e00`，`setProgress` 0–100，`cancel_cb=self.isCanceled`；结果存 `self.results`，异常存 `self.error` |
| `E00ToShpDialog._build_ui()` | 三列表格 `QTreeWidget`（E00 文件/图层、几何类型、要素数）、添加/移除/清空、输出目录、覆盖/加载复选框、进度条、日志、开始/取消 |
| `add_files(paths)` | 去重添加；首个文件后默认输出目录 `<E00目录>/e00_shp_out`；`inspect_e00` 填树（不支持的条目标红、不可勾选） |
| `_do_item_changed(item, column)` | 父子勾选联动（`_syncing` guard）：父→子全选/全不选；子→父 `Checked/PartiallyChecked/Unchecked` |
| `collect_jobs()` | `[(e00_path, [勾选图层名])]`（只含 coverage 且至少勾 1 层） |
| `_do_run_clicked()` | 校验→建目录→`E00ConvertTask`→`QgsApplication.taskManager().addTask(task)` |
| `_do_cancel_clicked()` | `task.cancel()`，状态「正在取消…」 |
| `_on_task_progress(value)` / `_do_task_progress(value)` | `task.progressChanged` → `progress_bar.setValue(int(value))` |
| `_do_task_finished(success, terminated)` | 收尾：`_task=None`、`_set_running(False)`、`_write_report`、`_load_results`（勾选时）、`_notify_summary`（messageBar） |
| `_write_report(results)` | 逐文件/逐层输出：OK/跳过/失败/取消 + 要素数 + 路径 + `skipped_fields` |
| `_load_results(results)` | `QgsVectorLayer(path, 层名, "ogr")` → `QgsProject.instance().addMapLayer` |
| `_notify_summary(results, terminated)` | `iface.messageBar().pushSuccess / pushWarning` |
| `closeEvent` / `reject` | 任务运行中拦截关闭并提示 |
| `_is_running()` | `self._task is not None and task.isActive()` |

### 3.3 `e00_to_shp.py`

| 方法 | 职责 |
|------|------|
| `E00ToShpPlugin.initGui()` | 幂等：先 `_disconnect_all` + `_remove_action`，再建 `QAction`（图标 `icon.png`）并 `addToolBarIcon` / `addPluginToMenu` |
| `unload()` | 断开连接、移除 action、关闭并清空 `_dialog` |
| `_on_action_triggered(*args)` | 槽兜底 → `_do_open_dialog()` |
| `_do_open_dialog()` | 已有可见对话框则置前；否则 `E00ToShpDialog(iface, mainWindow)` 并 `exec_()`（模态） |

## 4. 处理流程

```text
点击工具栏「E00 转 SHP」
  → E00ToShpPlugin._on_action_triggered → _do_open_dialog → dialog.exec_()

添加 E00 文件
  → _on_add_files → QFileDialog.getOpenFileNames → add_files(paths)
    → core.inspect_e00(path)   # detect_e00_kind → ogr.Open → 图层列表
    → 树：coverage → 顶层可勾选 + 每层子项（默认全勾）
          不支持/压缩/错误 → 顶层不可勾选 + 原因（红色）

开始转换
  → _on_run_clicked → _do_run_clicked
    → collect_jobs() → 建输出目录 → E00ConvertTask(jobs, out_dir, overwrite)
    → task.taskCompleted.connect(_on_task_completed)
      task.taskTerminated.connect(_on_task_terminated)
    → QgsApplication.taskManager().addTask(task)   # 后台线程
       → run(): for job: core.convert_e00(... progress_cb → setProgress, cancel_cb → isCanceled)
          → 每层: CreateDataSource → CreateLayer(ENCODING=UTF-8) → CreateField*
                  → 逐要素 SetGeometry/SetField → CreateFeature → 关闭 → 回读校验
          → 失败/取消: _delete_existing(out_path)

taskCompleted()（无参数）
  → _on_task_completed(*args) → _do_task_finished(True, False)
    → _task=None、_set_running(False)、进度 100
    → _write_report → _load_results（勾选时）→ _notify_summary

taskTerminated()
  → _on_task_terminated → _do_task_finished(False, True)
    → 状态「已取消」（若有 task.error 则「结束（有失败）」+ 日志）
```

## 5. 信号连接表

| 发送者 | 信号 | 接收者 | 用途 | 防护 |
|--------|------|--------|------|------|
| `QAction` | `triggered` | `E00ToShpPlugin._on_action_triggered` | 打开对话框 | `try/except RuntimeError` |
| `QTreeWidget` | `itemChanged` | `E00ToShpDialog._on_item_changed` | 勾选联动 | `_syncing` guard + `try/except RuntimeError` |
| 按钮 ×6 | `clicked` | `_on_add_files` / `_on_remove_selected` / `_on_clear` / `_on_browse_outdir` / `_on_run_clicked` / `_on_cancel_clicked` | UI 意图 | `try/except RuntimeError` |
| `E00ConvertTask` | `progressChanged(double)` | `_on_task_progress(value)` | 进度条 0–100 | `try/except RuntimeError` |
| `E00ConvertTask` | `taskCompleted()`（无参） | `_on_task_completed(*args)` | 完成收尾 | `try/except RuntimeError` |
| `E00ConvertTask` | `taskTerminated()` | `_on_task_terminated` | 取消/失败收尾 | `try/except RuntimeError` |

`audit_slots.py`：6 个文件、10 个槽全部通过。

## 6. 数据流与持久化

- 输入：用户选择的 E00 文件（只读，`ogr.Open(path, 0)`）；
- 输出：`<out_dir>/<e00基名>_<图层名>.shp` + `.shx/.dbf/.prj/.cpg`；
- 不写 QGIS 工程文件；不写 QSettings；无持久化状态；
- 结果只在内存 `E00ConvertTask.results`（`E00Result` 列表）中传递到主线程；
- 转换后（默认勾选）用 `QgsVectorLayer(path, name, "ogr")` 加入当前工程，不落盘工程。

## 7. RTTI 防护落地

本插件不订阅图层/工程信号、不缓存 `QgsMapLayer`、不持有图层下拉，**RTTI 六层不适用**。
仍遵守：`_connections` 连接登记与 `unload` 完整断开；`_dialog` 在 `unload` 时关闭并置空；所有槽 `try/except RuntimeError`。

## 8. 测试覆盖

| 脚本 | 覆盖 | 运行 |
|------|------|------|
| `test/test_diagnose_core.py` | 44 项：检测（coverage/compressed/CL7/缺失/空）、探测（frasgeo 4 层/计数/类型、fraspts、geol）、ARC/CNT/LAB 转换、命名、字段、属性样例、`.prj`/`.cpg`、进度单调、覆盖策略、取消清理、压缩/CL7 不产出、目录自动创建、图层过滤、空选择 | `python-qgis-ltr.bat`，约 3s |
| `test/test_diagnose_plugin.py` | 28 项：`classFactory`/`initGui` 幂等/`unload` 重复、对话框 3 文件树、勾选联动、`collect_jobs`、默认输出目录、去重、`E00ConvertTask` 同步 run、`_load_results`、运行中禁关、完成报告/进度/messageBar | `python-qgis-ltr.bat`，约 5s |
| `test/test_diagnose_realdata.py` | 15 项：frasgeo 全 4 层（ARC 1479 / CNT 547 / LAB 546 / PAL 546）、sidecar 齐全、PAL 面积 ≈ PAT AREA（max_rel 1.09e-7）、fraspts 135、geol unsupported | `python-qgis-ltr.bat`，约 100s |
| 真实 QGIS 冒烟（`--code`） | 自动加载 → action×2 → 对话框 → 添加 fraspts → 点击开始 → 任务完成 progress=100 → 日志 → 自动加载 `fraspts_LAB` 图层 → 退出 | 见 `test/diag_real_qgis_smoke.py` |

## 9. 已知问题

| 现象 | 根因 | 现状/规避 |
|------|------|-----------|
| **真实 QGIS GUI 里 CNT / PAL 整层失败**：`转换异常：Can't create fields of type IntegerList on shapefile layers.`（输出只有 ARC、LAB） | QGIS GUI 进程里 `ogr.UseExceptions()==1`，`CreateField(IntegerList)` **抛异常**而不是返回非 0；旧代码只判返回值 | 核心所有可失败的 OGR 调用（`ogr.Open` / `CreateDataSource` / `CreateLayer` / `CreateField` / `CreateFeature`）都 try/except 归一化为 None/非 0；`test_diagnose_core.py` 9a/9b 与 `test_diagnose_realdata.py` 全程在 `ogr.UseExceptions()` 下回归；真实 QGIS 冒烟 4 层通过 |
| frasgeo.e00 全 4 层转换约 100s | GDAL AVCE00 驱动重建 PAL 面拓扑慢（ARC/CNT/LAB 各 0.1–0.2s，PAL 约 99s） | v1 接受；QgsTask 后台不冻结，可取消；后续如需秒级改自研解析 |
| `EXP  1` 压缩 E00 不支持 | GDAL AVCE00 只读未压缩 | 检测后明确报错，提示 e00compr（e00conv）解压 |
| `geol_sfo.lin.e00` 打不开 | 首行 `EXP  0` 后是 `CL7  2`（线符号定义，无坐标），非 coverage | 检测第二非空行 section 头 → `unsupported`，报告「首节：CL7」 |
| `CNT` 层无 `LabelIds` 字段 / `PAL` 层无 `ArcIds` 字段 | 源字段是 OGR `IntegerList`（类型 1），Shapefile 不支持 | 跳过并记 `skipped_fields`（CNT: LabelIds；PAL: ArcIds），报告提示 |
| 进度条一直 0，直到结束才 100 | `task.progressChanged` 没连到 `progress_bar` | `_do_run_clicked` 里 `task.progressChanged.connect(self._on_task_progress)` → `_do_task_progress` |
| 新插件部署后 QGIS 启动不自动加载 | QGIS 只加载 `QGIS3.ini [PythonPlugins]` 里为 true 的插件 | 写 `[PythonPlugins] e00_to_shp=true`（等价插件管理器启用） |
| `generate_icons.py` 文字不显示 | Qt offscreen 找不到字体目录 | 用默认 windows 平台运行（桌面会话） |
| `deploy.ps1` 在 PS 5.1 解析报错 | 无 BOM 的 .ps1 按 ANSI 读，中文注释破坏语法 | 脚本保持纯 ASCII |

## 10. 历史变更

- 2026-12-30 初版（R3 新插件）：`e00_to_shp_core.py`（检测/探测/转换/覆盖/取消/回读校验）+ `E00ToShpDialog` + `E00ConvertTask` + `E00ToShpPlugin`；部署到 `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp`。
  - 修复 1（core 测试 1c/2e/7b FAIL）：`geol_sfo.lin.e00` 首行也是 `EXP  0`，只看首行被误判 coverage → 改为检查第二个非空行 section 头白名单。
  - 修复 2（core 测试 3a FAIL：`CNT` 层失败）：`LabelIds` 是 OGR `IntegerList`，Shapefile `CreateField` 失败 → 跳过字段并记 `skipped_fields`，`field_map` 按 `(src_i, dst_i)` 写值。
  - 修复 3（真实 QGIS 冒烟：任务完成但对话框不更新）：QGIS 3.40 `QgsTask.taskCompleted()` 无参数，槽 `(self, success)` TypeError 被吞 → `_on_task_completed(self, *args)`。
  - 验证：`test_diagnose_core.py` 44/44、`test_diagnose_plugin.py` 28/28、`test_diagnose_realdata.py` 15/15；`audit_slots.py` 10/10 槽通过；真实 QGIS 冒烟通过。
- 2026-12-30 修复 4（用户反馈「frasgeo 的面没有转为 shp」，输出只有 ARC、LAB）：真实 QGIS GUI 里 `ogr.UseExceptions()==1`，`CreateField(IntegerList)` 抛 `Can't create fields of type IntegerList on shapefile layers.` → CNT（LabelIds）与 PAL（ArcIds）整层失败。
  - 修复：`_ogr_open` 包装 + `CreateDataSource/CreateLayer/CreateField/CreateFeature` 全部 try/except 归一化为 None/非 0。
  - 验证：`test_diagnose_core.py` 新增 9a/9b（UseExceptions=1 下 CNT 547 成功）→ 46/46；`test_diagnose_realdata.py` 全程 `ogr.UseExceptions()` 回归 15/15；真实 QGIS 冒烟（frasgeo 全 4 层）：`OK ARC 1479 / CNT 547 / LAB 546 / PAL 546`，`跳过字段：LabelIds / ArcIds`，4 层加载，耗时 99.4s。
- 2026-12-30 修复 5：`task.progressChanged` 未连接 → 进度条全程 0。`_do_run_clicked` 连接 `_on_task_progress` → `_do_task_progress` 设 `progress_bar`；`test_diagnose_plugin.py` 新增 6a0 → 29/29；真实 QGIS 冒烟 poll 显示 progress 50→75→…→100。
- 说明：`frasgeo.e00` 的语义（E00 Format Analysis §3.2/§3.5）：`CNT` = Polygon Centroid Coordinates（面质心点，547），`PAL` = Polygon Topology（面边界，546，属性 AREA/PERIMETER/DESC/SYMBOL 等来自 PAT）；**面输出是 `frasgeo_PAL.shp`**。
