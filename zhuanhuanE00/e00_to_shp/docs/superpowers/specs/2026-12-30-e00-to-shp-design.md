# E00 转 SHP 插件设计规格

状态：已实施（2026-12-30）
路线：R3 新插件（规程 §3.13.1）

## 1. 背景与动机

需要把 ArcInfo E00 交换文件（ArcGIS/ArcInfo 的 coverage 交换格式）批量转成 Shapefile。

现状取证（QGIS 3.40.14-Bratislava，自带 GDAL AVCE00 只读驱动）：

- `frasgeo.e00`（5.3MB，`EXP  0`）→ 4 层：ARC 线 1479、CNT 点 547、LAB 点 546、PAL 面 546；AAT/PAT 属性自动挂接；PRJ 翻译成 `.prj`（Polyconic / NAD27 / Clarke 1866 / METERS）。
- `fraspts.e00` → LAB 点 135。
- `geol_sfo.lin.e00` → 打不开：首行 `CL7  2`，189 组线符号定义记录，非 coverage。
- 读取耗时：ARC 0.16s / CNT 0.10s / LAB 0.15s / PAL 98.7s（5.3MB）。
- `EXP  1` 压缩 E00 不被 GDAL AVCE00 支持（报 "This looks like a compressed E00 file"）。
- QGIS 里只能逐层"另存为"，没有批量、命名规范、报告、进度。

### 需求摘要（已与用户确认）

- 输入：一个或多个 `.e00` 文件（未压缩 coverage，`EXP  0`）。
- 输出：输出目录（默认 `<E00 所在目录>/e00_shp_out`），每个图层一个 SHP：`<e00基名>_<图层名>.shp`。
- 交互：工具栏按钮 → 模态对话框（文件列表、图层勾选、输出目录、覆盖/加载选项、进度、日志）。
- 边界：CL7 等非 coverage → 报告不支持；`EXP  1` → 报告不支持；同名文件默认跳过、勾选"覆盖"才覆盖；0 要素图层照常导出。
- 失败语义：单层失败 → 删除该层半成品并报告，其它层继续。
- 性能：frasgeo 全量约 100s（PAL 瓶颈，已知限制），QgsTask 后台执行，界面不冻结，可取消。
- 验收：frasgeo → 1479/547/546/546；fraspts → LAB 135；geol → 明确提示不支持；字段 / `.prj` / `.cpg` 正确。

## 2. 目标

1. 新增 QGIS 插件 `e00_to_shp`：工具栏按钮 + 菜单项 → 打开转换对话框。
2. 支持一次选多个 E00 文件；逐文件列出图层（几何类型、要素数），可勾选。
3. 输出 `<e00基名>_<图层名>.shp`，UTF-8 编码并写 `.cpg`，CRS 来自 E00 的 PRJ 段（GDAL 翻译）。
4. 后台 QgsTask 执行，进度条 + 日志 + 可取消；取消/失败时清理当前层半成品。
5. 转换完成后可自动把结果 SHP 加载进当前 QGIS 工程（默认勾选）。
6. 结果报告：每层成功/跳过/失败/取消 + 要素数 + 输出路径；不支持的文件给出原因。
7. 部署到 QGIS 默认 profile 插件目录，诊断脚本加载部署目录代码并全部 PASS。

## 3. 非目标

- 不实现自研 E00 解析器（v1 用 GDAL AVCE00 驱动）。
- 不支持压缩 E00（`EXP  1`）解压。
- 不解析 `CL7` 等非 coverage 的 E00（符号定义等）。
- 不导出非几何 INFO 表（REL/STR/CON/TIC/BND 等）。
- 不修改源文件；不写回 E00；不改 QGIS 全局设置。
- 不做 Processing 算法 / 独立 CLI（v1）。
- 不做字段名自定义映射（交给 OGR 自动处理，报告记录结果字段）。
- 不做 UI 状态持久化（v1）。

## 4. 方案

### 4.1 模块拆分

| 文件 | 职责 | QGIS 依赖 |
|------|------|-----------|
| `__init__.py` | `classFactory` 懒加载 | 无（仅导入） |
| `e00_to_shp.py` | 主插件类：生命周期、工具栏/菜单、打开对话框 | 有 |
| `e00_to_shp_core.py` | 核心：类型识别、图层探测、逐层转换、覆盖/取消/清理 | 无（仅 `osgeo.ogr`/`osgeo.gdal`） |
| `e00_to_shp_dialog.py` | 对话框 + `E00ConvertTask(QgsTask)` + 报告 + 加载结果 | 有 |
| `config_constants.py` | 常量（插件名、输出子目录、编码、日志通道等） | 无 |
| `generate_icons.py` | 程序化生成 `icon.png` | PyQt5 |
| `metadata.txt` / `icon.png` | 插件元数据 / 图标 | — |
| `docs/` | spec / plan / dev-guide | — |
| `test/` | 诊断脚本 | — |

### 4.2 数据结构

```python
# e00_to_shp_core.py
@dataclass
class LayerInfo:      # 探测结果
    name: str
    geom_type: str    # Point / LineString / Polygon / ...
    feature_count: int

@dataclass
class E00Inspect:
    path: str
    kind: str         # coverage | compressed | unsupported | error
    message: str
    layers: list[LayerInfo]

@dataclass
class LayerResult:
    layer_name: str
    out_path: str
    status: str       # ok | skipped_exists | failed | cancelled
    feature_count: int
    message: str
    fields: list[str]

@dataclass
class E00Result:
    path: str
    kind: str
    ok: bool
    message: str
    layers: list[LayerResult]
    elapsed: float
```

### 4.3 核心流程

```text
detect_e00_kind(path)
  读前 5 个非空行 → 首行必须 EXP <flag>
          → flag == 0 → 看第二非空行的 section 头
                         在白名单 ARC/CNT/LAB/PAL/PAR/TOL/TXT/TX6/TX7/RXP/RPL/SIN/LOG/PRJ/IFO → coverage
                         否则（如 CL7）→ unsupported（「首节：CL7」）
          → flag != 0 → compressed（不支持，给 e00compr 提示）
          → 首行非 EXP → unsupported
          → 空/读失败/文件不存在 → error

inspect_e00(path)
  kind != coverage → 返回原因
  ogr.Open → 遍历图层：name / 几何类型 / GetFeatureCount（AVCE00 下很快）

convert_e00(path, out_dir, layer_names, overwrite, progress_cb, cancel_cb)
  detect → ogr.Open → 选层（None=全部；否则按名过滤）
  os.makedirs(out_dir, exist_ok=True)
  for 每个选中图层:
      out_path = <out_dir>/<e00基名>_<安全化图层名>.shp
      已存在且未勾选覆盖 → skipped_exists
      已存在且勾选覆盖 → 删除旧 shapefile 全套 sidecar
      CreateDataSource(out_path) → CreateLayer(..., options=["ENCODING=UTF-8"])
      逐字段 CreateField（复制类型/宽度/精度）
          CreateField 失败（如 CNT.LabelIds 是 IntegerList）→ 跳过该字段，记入 skipped_fields，field_map 记录 (src_i, dst_i)
      ResetReading → 逐要素：SetGeometry + 按 field_map 逐字段 SetField（仅 IsFieldSetAndNotNull）
      CreateFeature 返回非 0 → 失败
      每要素检查 cancel_cb；进度每 0.2s 最多回调一次
      关闭后回读校验 GetFeatureCount == 写入数
      失败/取消 → 删除该层全部 sidecar（.shp/.shx/.dbf/.prj/.cpg/.qix/.sbn/.sbx/.shp.xml）
```

### 4.4 信号与状态

| 发送者 | 信号 | 接收者 | 用途 |
|--------|------|--------|------|
| `QAction` | `triggered` | `E00ToShpPlugin._on_action_triggered` | 打开对话框 |
| `QTreeWidget` | `itemChanged` | `E00ToShpDialog._on_item_changed` | 父/子勾选联动（`_syncing` guard） |
| 按钮 | `clicked` | `_on_add_files` / `_on_remove_selected` / `_on_clear` / `_on_browse_outdir` / `_on_run_clicked` / `_on_cancel_clicked` | UI 意图 |
| `E00ConvertTask` | `taskCompleted(bool)` | `E00ToShpDialog._on_task_completed` | 报告 + 加载结果 |
| `E00ConvertTask` | `taskTerminated` | `E00ToShpDialog._on_task_terminated` | 取消后的收尾 |

状态：`_task`（运行中的任务或 None）、`_syncing`（UI 程序化更新 guard）、`_entries`（文件→图层树数据）。

### 4.5 错误处理与回滚

- 不支持的文件（compressed / unsupported / error）：`inspect_e00` 返回 kind + message；UI 显示为不可勾选条目；运行前日志打印"跳过 + 原因"。
- 单层写失败：删除该层半成品 sidecar，`status=failed`，继续下一层/下一个文件。
- GDAL Python 异常鲁棒：真实 QGIS GUI 进程里 `ogr.UseExceptions()==1`（`CreateField` 失败会抛异常而不是返回非 0）→ 核心所有可失败的 OGR 调用（`ogr.Open`/`CreateDataSource`/`CreateLayer`/`CreateField`/`CreateFeature`）用 try/except 归一化为 None/非 0；回归测试需覆盖 `ogr.UseExceptions()` 模式。
- 进度：`task.progressChanged` → `progress_bar.setValue`；`taskCompleted()`（QGIS 3.40 无参数）→ `_on_task_completed(*args)`。
- 取消：`QgsTask.cancel()` → `cancel_cb()` 返回 True → 当前层清理并标 `cancelled`，后续层不再处理。
- 覆盖：默认不覆盖；勾选"覆盖已存在的同名 SHP"才删除旧文件重写。
- 回读校验：写完关闭数据集后重新 `ogr.Open` 校验要素数；不一致按失败处理并清理。
- 不修改任何源 E00 文件。

### 4.6 精度 / CRS / 性能约束

- 坐标原样传递（不重投影、不舍入）；CRS 用源图层 SRS（GDAL 从 PRJ 段翻译）写 `.prj`。
- `.cpg` 写 `UTF-8`（`ENCODING=UTF-8` 层创建选项）。
- 进度：按图层数 + 当前层要素比例换算 0–100；`setProgress` 在 `run()` 内调用。
- 已知性能：frasgeo PAL 546 面 ≈ 99s（GDAL AVCE00 拓扑重建瓶颈，v1 接受，QgsTask 不冻结 UI）。

## 5. 影响面

- 新目录 `D:\claudeAI\zhuanhuanE00\e00_to_shp\`；部署到 `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp\`。
- 不修改其他插件、不写工程文件、不改 QGIS 全局配置。

## 6. 验证标准

| 验证项 | 通过标准 |
|--------|----------|
| 语法 | 全部 `.py` `py_compile` 通过（QGIS 自带 Python） |
| 核心诊断 `test_diagnose_core.py` | 部署目录加载；检测/探测/转换/覆盖/取消/清理断言全部 PASS，退出码 0 |
| 插件诊断 `test_diagnose_plugin.py` | `classFactory`/`initGui`/`unload`（含重复）不抛；对话框文件树/勾选/任务/加载结果 PASS |
| 真实数据 `test_diagnose_realdata.py` | frasgeo → ARC 1479 / CNT 547 / LAB 546 / PAL 546；fraspts → LAB 135；geol 报告不支持；PAL 几何面积与 PAT AREA 属性一致（相对误差 < 1e-6）；`.prj`/`.cpg` 存在 |
| 部署闸门 | 部署目录无 `.pyd`、无 `__pycache__`；`audit_slots.py` 通过 |
| 真实 QGIS | `test/diag_real_qgis_smoke.py`（`--code`）：插件自动加载、action 出现、对话框可打开、跑一次 fraspts 转换、进度 100、自动加载 `fraspts_LAB` 图层 |

## 7. 备选方案与取舍

| 方案 | 结论 | 原因 |
|------|------|------|
| 自研纯 Python E00 解析器 | 否（v1） | 秒级、可控，但 IFO 属性表 / PAL 拓扑 / PRJ 翻译工作量大；先复用成熟 GDAL 驱动 |
| `ogr2ogr` 子进程 | 否 | 难做图层勾选/进度/取消/加载，QProcess 编码与错误解析成本高 |
| C# + ArcObjects（ArcMap 10.8 `ImportFromE00`） | 否 | 需 ArcMap 许可、两步转换、COM 部署，与 QGIS 内使用目标不符 |
| 直接调 GDAL AVCE00（OGR API） | 采用 | QGIS 自带、零新依赖、属性/PRJ 自动、行为可验证 |

## 8. 风险与未决问题

- PAL 读取慢（≈99s / 5.3MB）：已与用户确认 v1 接受；后续若需秒级，升级为自研解析（方案 B/C）。
- 压缩 E00（`EXP  1`）与 `CL7` 非 coverage：已确认 v1 不支持，仅明确报告。
- Shapefile 字段名 10 字符限制：v1 交给 OGR 自动截断/改名，`LayerResult.fields` 记录实际字段名。
