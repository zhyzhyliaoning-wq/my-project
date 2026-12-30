# e00_to_shp — QGIS 插件规则

> 通用规范见 `D:\claudeAI\zhuanhuanE00\PyQGIS插件AI协作开发规程.md`；本文件只记本项目特有规则。
> 架构描述见 `docs/plugin-dev-guide.md`；本文件不重复架构。

## 执行纪律

- 诊断明确、方案唯一时立即编辑，不在 plan mode 反复循环。
- 修 bug 先复现、再取证、再改；禁止凭猜测连改多处。
- 每次变更在部署环境跑自动诊断通过后再提交。
- 测试必须加载部署目录代码；纯 `.py` 工程断言目录内无 `.pyd`。
- 槽函数 `try/except RuntimeError` 或只委托 `_do_*`；新增槽跑 `audit_slots.py`。
- 不改源 E00；默认不覆盖同名 SHP，覆盖必须用户显式勾选。
- 失败/取消的图层必须清理半成品 sidecar（`_delete_existing`）。
- 核心 `e00_to_shp_core.py` 不 import qgis（只用 `osgeo.ogr` / `osgeo.gdal`）。

## QGIS 版本

- 开发/测试：QGIS 3.40.14（`C:\Program Files\QGIS 3.40.14`）
- 最低：3.40（`metadata.txt`）

## 构建、测试、部署

```powershell
# 语法（QGIS 自带 Python）
& "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" -m py_compile *.py

# 部署（复制运行文件、清理 __pycache__/.pyd）
powershell -ExecutionPolicy Bypass -File deploy.ps1

# 诊断（部署目录代码，必须用 QGIS Python）
& "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" "$env:APPDATA\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp\test\test_diagnose_core.py"
& "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" "$env:APPDATA\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp\test\test_diagnose_plugin.py"
& "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" "$env:APPDATA\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp\test\test_diagnose_realdata.py"   # ≈100s（PAL 瓶颈）

# 槽函数静态审计
& "C:\Program Files\QGIS 3.40.14\apps\Python312\python.exe" "D:\claudeAI\pyQGIS开发规范\AI协作工具包\tools\audit_slots.py" .
```

## 不引入的依赖

仅 QGIS 自带环境（`osgeo.ogr`/`osgeo.gdal`、PyQt5、标准库）。不引入 requests / PIL / 额外 shapely。

## 已知陷阱

| 错误做法 | 后果 | 正确做法 / 验证 |
|----------|------|-----------------|
| 槽写成 `_on_task_completed(self, success)` | QGIS 3.40 的 `QgsTask.taskCompleted()` **无参数**，信号发射时 TypeError 被吞，槽不执行，`_task` 永不清空（真实 QGIS 冒烟复现） | `_on_task_completed(self, *args)`；见 dev-guide 历史变更 2026-12-30 |
| 只看首行 `EXP  0` 判 coverage | `geol_sfo.lin.e00` 首行也是 `EXP  0`，第二行才是 `CL7  2`，被误判成 coverage 后 `ogr.Open` 失败 | 读前 2 个非空行：第二个的 section 头必须在 `_COVERAGE_SECTION_NAMES` 白名单内 |
| 把 `CNT.LabelIds` / `PAL.ArcIds`（OGR `IntegerList`，类型 1）当普通字段 `CreateField` | Shapefile 不支持；**真实 QGIS GUI 里 `ogr.UseExceptions()==1` 会直接抛异常** → CNT/PAL 整层失败（用户反馈「面没转出来」的根因） | `CreateField` 必须 try/except（返回非 0 或抛异常都算失败）→ 跳过并记 `skipped_fields`，`field_map` 按 `(src_i, dst_i)` 写值；核心所有可失败的 OGR 调用都 try/except 归一化（`_ogr_open` 等） |
| 只判 OGR 返回值、不包 try | 测试（osgeo 直跑，UseExceptions=0）全过，真实 QGIS GUI（UseExceptions=1）失败 | 回归必须含 `ogr.UseExceptions()` 模式：`test_diagnose_core.py` 9a/9b、`test_diagnose_realdata.py` 全程开异常 |
| `task.progressChanged` 不连接 | 进度条全程 0，直到结束才 100 | `_do_run_clicked` 里 `task.progressChanged.connect(self._on_task_progress)` |
| `generate_icons.py` 设 `QT_QPA_PLATFORM=offscreen` | QGIS 的 Qt offscreen 找不到字体目录，文字画不出来（图标只剩箭头） | 用默认 windows 平台插件运行（桌面会话） |
| `deploy.ps1` 写中文注释且无 BOM | Windows PowerShell 5.1 按 ANSI 读 .ps1，解析报错，部署不执行 | `.ps1` 保持纯 ASCII |
| 部署后 QGIS 启动不加载新插件 | QGIS 只自动加载 `QGIS3.ini` `[PythonPlugins]` 里为 true 的插件 | 写 `[PythonPlugins] e00_to_shp=true`（等价于插件管理器里启用） |
| 对话框测试用 `QgsApplication([], False)` 或退出前不销毁 QWidget | 建 QWidget 失败 / `exitQgis` 异常终止无 Summary | `QgsApplication([], True)` + `QT_QPA_PLATFORM=offscreen`，退出前 `deleteLater()` 所有对话框与窗口 |
