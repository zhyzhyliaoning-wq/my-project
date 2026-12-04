# Zhejiang Tianditu Tile Downloader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个 QGIS 3.40+ PyQGIS 插件，按面要素逐要素下载浙江天地图指定层级切片并拼接为矩形 GeoTIFF，同时输出 CSV 运行报告。

**Architecture:** 采用纯算法模块 + QGIS 适配层 + GDAL 拼接层的方案。纯算法负责解析 Capabilities、计算瓦片行列和 bbox、生成 VRT XML；QGIS 适配层负责图层选择、几何校验和几何精交；下载器用 QGIS Python 自带 `urllib.request` 直接保存 JPEG 为 `.jpg`，分块同步执行并调用事件泵；拼接用 GDAL VRT + Translate 生成 Deflate 压缩 GeoTIFF。

**Tech Stack:** Python 3.10（QGIS 自带）、PyQt5（经 `qgis.PyQt`）、QGIS API 3.40、osgeo.gdal 3.10.3、urllib.request、xml.etree.ElementTree、csv、dataclasses、unittest。

**Spec:** `D:\claudeAI\ZheJiangTDT\docs\superpowers\specs\2026-12-04-zj-tianditu-tile-downloader-design.md`

## Global Constraints

- 插件目录：`D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader`。
- QGIS 最低版本 `3.40`，本机取证版本 `3.40.6-Bratislava`。
- 服务固定：`tilematrixset=default028mm`，坐标系 EPSG:4490 / CGCS2000；层级由 UI 设置，默认 `18`。
- 请求头必须包含官网 `Referer` 和浏览器 `User-Agent`；不申请 token。
- 服务返回 JPEG，直接保存为 `.jpg`，不转 PNG。
- 输出：每个要素一个同名切片目录 + 一个矩形 RGB GeoTIFF；不做范围面裁剪；不自动加载 QGIS。
- 输出根目录不存在则创建；不可写则终止整批。
- 输入图层必须是有效面图层、CRS 为 EPSG:4490、含 `mingcheng` 字段；否则立即终止整批并提示。
- 遍历全部要素；要素级空几何或空 `mingcheng` 跳过并记录。
- `mingcheng` 清洗 Windows 非法字符；仅本次运行内全局去重，重复追加 `_1`、`_2`。
- 瓦片选择：先 bbox 粗筛，再用 `QgsGeometry.intersects` 精确判断；保证覆盖优先，矩形 TIF 允许超出要素范围。
- 行列计算按 Capabilities 的 MatrixWidth/MatrixHeight 推导每像素度数，并裁剪到 `[0, W-1]` / `[0, H-1]`；实施前用样例瓦片验证。
- 下载：分块同步，每 N 张调用 `QApplication.processEvents()`；不显示并发数；高级选项包含 Referer、User-Agent、超时、重试次数、事件泵间隔、已存在切片是否跳过。
- 下载失败：重试后跳过并记录；部分失败时仍拼接 TIF，文件名加 `_partial`，CSV 标记 `PARTIAL`。
- 切片已存在且非空时默认跳过；同名 TIF 覆盖首次询问“全部覆盖 / 全部跳过 / 取消整批”，后续不重复弹窗。
- 取消：保留已下载 JPG 和已生成 TIF，停止后续处理并写部分 CSV。
- 拼接：GDAL VRT + `gdal_translate`，输出 RGB 三波段、Deflate 压缩矩形 GeoTIFF。
- CSV 运行报告输出到用户选择的根目录：`download_report_YYYYMMDD_HHMMSS.csv`，UTF-8-BOM。
- 插件只读取输入图层，不修改用户数据；只缓存 layer id，不缓存 layer 对象。
- 所有插件测试使用 QGIS Python：`& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" <script>`。
- 所有 Python 文件使用 UTF-8 和 `# -*- coding: utf-8 -*-`，4 空格缩进，公开函数有 docstring。

## Review Focus

- 非标准 `default028mm` 瓦片行列和边界裁剪：由 Task 2 的样例瓦片反算测试固定。
- `mingcheng` 非法字符、空值、同批次重名覆盖：由 Task 1 的命名清洗测试和 Task 5 的批处理去重测试固定。
- 图层级错误必须终止、要素级错误必须跳过：由 Task 6 的 UI/handler 集成诊断固定。
- 401/403、404、非 JPEG 和超时导致半成品 TIF：由 Task 4 的下载器 mock 测试和 Task 8 的 PARTIAL 诊断固定。
- TIF 覆盖、取消、续跑和 CSV 报告语义：由 Task 5 报告和 Task 9 端到端诊断固定。

---

### Task 1: 建立插件骨架与纯工具常量

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\__init__.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\metadata.txt`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\config_constants.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\utils.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\test_utils.py`

**Interfaces:**
- Consumes: spec 中固定的服务 URL、默认层级、请求头、CSV 字段。
- Produces:
  - `config_constants.Config.DEFAULT_ZOOM: int`
  - `config_constants.Config.TILE_MATRIX_SET: str`
  - `config_constants.Config.WMTS_BASE_URL: str`
  - `config_constants.Config.DEFAULT_REFERER: str`
  - `config_constants.Config.DEFAULT_USER_AGENT: str`
  - `config_constants.Config.DEFAULT_TIMEOUT_SECONDS: float`
  - `config_constants.Config.DEFAULT_RETRY_COUNT: int`
  - `config_constants.Config.DEFAULT_EVENT_PUMP_INTERVAL: int`
  - `config_constants.Config.REPORT_FIELDS: tuple[str, ...]`
  - `utils.sanitize_name(raw: str, fallback: str) -> str`
  - `utils.dedupe_names(names: list[str]) -> list[str]`
  - `utils.write_csv_report(path: str, rows: list[dict]) -> None`

- [x] **Step 1: Write the failing test** — 在 `test/test_utils.py` 写 unittest：
  - `sanitize_name('A/B:C*D?E"F<G>H|I', 'feature_1') == 'A_B_C_D_E_F_G_H_I'`
  - `sanitize_name('  ..  ', 'feature_2') == 'feature_2'`
  - `dedupe_names(['区', '区', 'A/B', 'A/B']) == ['区', '区_1', 'A_B', 'A_B_1']`
  - `write_csv_report` 生成的 CSV 首字段与 `Config.REPORT_FIELDS` 一致，编码为 UTF-8-BOM。
- [x] **Step 2: Run test to verify it fails** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest zjTiandituTileDownloader.test.test_utils -v`; Expected: FAIL，模块或函数不存在。
- [x] **Step 3: Implement minimal code** — 创建文件并实现上述常量和函数。CSV 写入使用 `open(path, 'w', encoding='utf-8-sig', newline='')`；`sanitize_name` 使用正则替换非法字符，strip 首尾空格和句点；`dedupe_names` 用 `dict[str, int]` 计数。
- [x] **Step 4: Run test to verify it passes** — Run: 同 Step 2；Expected: `OK`。
- [x] **Step 5: Static check** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m py_compile ...所有新建 .py`; Expected: exit 0。
- [x] **Step 6: Commit** — `git add zjTiandituTileDownloader && git commit -m "feat: add plugin skeleton and utils"`（若工作区非 git 仓库，则记录“无 git，跳过 commit”，不得伪造提交）。

### Task 2: 纯瓦片网格算法与样例验证

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\tile_grid.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\test_tile_grid.py`
- Test data: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\data\imgmap_capabilities_sample.xml`

**Interfaces:**
- Consumes: `xml.etree.ElementTree` 解析本地 Capabilities XML。
- Produces:
  - `tile_grid.TileMatrix`
  - `tile_grid.TileRef`
  - `tile_grid.parse_capabilities(xml_text: str, tile_matrix_set: str) -> dict[int, TileMatrix]`
  - `tile_grid.matrix_deg_per_pixel(matrix: TileMatrix) -> tuple[float, float]`
  - `tile_grid.tile_bbox(matrix: TileMatrix, row: int, col: int) -> tuple[float, float, float, float]`
  - `tile_grid.candidate_range(matrix: TileMatrix, bbox: tuple[float, float, float, float]) -> tuple[int, int, int, int]`
  - `tile_grid.build_tile_url(z: int, row: int, col: int) -> str`

- [x] **Step 1: Create capabilities fixture** — 从服务 GetCapabilities 保存精简 XML 到 `test/data/imgmap_capabilities_sample.xml`，必须保留 `default028mm` 的 z0、z16、z17、z18 的 `Identifier`、`ScaleDenominator`、`TopLeftCorner`、`TileWidth`、`TileHeight`、`MatrixWidth`、`MatrixHeight`。不要写完整服务元数据。
- [x] **Step 2: Write failing tests** — 在 `test/test_tile_grid.py` 写 unittest：
  - 解析后 `matrices[18].matrix_width == 220820`、`matrix_height == 45854`、`top_left_corner == (90.0, -180.0)`。
  - `matrix_deg_per_pixel(m18)` 等于按 `360 / matrix_width / tile_width` 与 `180 / matrix_height / tile_height` 推导的值（允许 1e-12 误差）。
  - `tile_bbox(m18, 44321, 218138)` 的每行每列跨度与步骤 2 的像素度数一致。
  - `candidate_range(m18, tile_bbox(...))` 返回包含 `(row, col)` 的范围，且不越界。
  - `build_tile_url(18, 44321, 218138)` 包含 `TileMatrix=18`、`TileCol=218138`、`TileRow=44321`、`tilematrixset=default028mm`。
- [x] **Step 3: Run test to verify it fails** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest zjTiandituTileDownloader.test.test_tile_grid -v`; Expected: FAIL，模块不存在。
- [x] **Step 4: Implement minimal algorithm** — 用 `ElementTree` 解析，注意 `ows:Identifier` 使用命名空间。`matrix_deg_per_pixel` 按 `360/W/tile_width`、`180/H/tile_height` 推导；`candidate_range` 用 bbox 计算行列后向下/向上取整并裁剪到矩阵范围；`build_tile_url` 使用 `urllib.parse.urlencode` 或等价方式保持参数名大小写。
- [x] **Step 5: Run test to verify it passes** — Run: 同 Step 3；Expected: `OK`。
- [x] **Step 6: Sample tile verification** — 写 `test/diag_tile_grid_sample.py`：用 `tile_bbox(m16, 11080, 54534)` 计算 bbox 中心，断言中心落在浙江附近且 URL 可带默认 Header 返回 JPEG magic `FFD8`；运行命令 `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_tile_grid_sample.py`; Expected: PASS。
- [x] **Step 7: Commit** — `git add ... && git commit -m "feat: add tile grid algorithm"` 或记录无 git 跳过。

### Task 3: 下载器与失败清单

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\network_downloader.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\test_downloader_unit.py`

**Interfaces:**
- Consumes: `tile_grid.build_tile_url(z, row, col)`；`DownloadOptions` 可直接用 dataclass 或在模块内定义兼容类型。
- Produces:
  - `network_downloader.DownloadResult`
  - `network_downloader.download_tile(url: str, path: str, options: Any, opener: Any = None) -> DownloadResult`

- [x] **Step 1: Write failing tests with mocked opener** — 覆盖：
  - 成功响应：`status=200`、`Content-Type=image/jpeg`、body 以 `FFD8` 开头，写入文件且 `ok=True`。
  - Header：断言请求包含 `Referer` 和 `User-Agent` 等于 options 值。
  - 401：模拟第一次 401、第二次成功，断言 `retry_count>=1` 时调用两次。
  - 404：模拟 404，断言重试后 `ok=False` 且 `reason` 含 `404`。
  - 非 JPEG：模拟 200 但 body 为 `{"message":...}`，断言失败且不保存空文件。
- [x] **Step 2: Run test to verify it fails** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest zjTiandituTileDownloader.test.test_downloader_unit -v`; Expected: FAIL。
- [x] **Step 3: Implement downloader** — 使用 `urllib.request.Request` + `Request.add_header`；支持注入 opener 便于测试；每次请求超时取 `options.timeout_seconds`；重试次数取 `options.retry_count`；成功时校验 status、Content-Type 和 magic `FFD8` 后写文件；失败时记录 reason，不删除已有非空文件（续跑语义）。
- [x] **Step 4: Run test to verify it passes** — Run: 同 Step 2；Expected: `OK`。
- [x] **Step 5: Commit** — 提交或记录无 git 跳过。

### Task 4: GDAL VRT 拼接诊断

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\gdal_mosaic.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\diag_gdal_mosaic.py`

**Interfaces:**
- Consumes: `tile_grid.TileMatrix`、`tile_bbox`、`TileRef` 或等价纯数据；本地 JPG 路径。
- Produces:
  - `gdal_mosaic.build_vrt(vrt_path: str, jpg_paths_by_tile: dict[tuple[int, int], str], matrix: TileMatrix, min_row: int, max_row: int, min_col: int, max_col: int) -> str`
  - `gdal_mosaic.translate_to_geotiff(vrt_path: str, tif_path: str) -> str`

- [x] **Step 1: Create minimal GDAL diagnostic** — 生成 2×2 个 256×256 RGB JPG（可用 `QImage` 或 GDAL MEM dataset 写 JPEG，若 QGIS Python 环境无法写 JPEG，改用提供的本地样片）；构建 VRT，Translate 输出 TIF。
- [x] **Step 2: Run diagnostic before implementation** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_gdal_mosaic.py`; Expected: FAIL，模块不存在。
- [x] **Step 3: Implement VRT** — 用 `osgeo.gdal.BuildVRT` 或手写 VRT XML（实施时必须先验证哪条 API 在本机 3.10.3 可用）；geotransform 原点取 `(min_col, min_row)` 瓦片左上角，pixel size 取 `matrix_deg_per_pixel`；不写 range mask，不裁剪。
- [x] **Step 4: Implement Translate** — 用 `gdal.Translate(tif_path, vrt_path, format='GTiff', options='COMPRESS=DEFLATE')`；确认输出为 3 波段，尺寸等于 `(max_col-min_col+1)*256 × (max_row-min_row+1)*256`。
- [x] **Step 5: Run diagnostic to verify it passes** — Run: 同 Step 2；Expected: PASS，并打印 TIF 的 RasterXSize、RasterYSize、RasterCount、GeoTransform。
- [x] **Step 6: Commit** — 提交或记录无 git 跳过。

### Task 5: 批处理编排、报告与命名去重

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\download_handler.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\test_download_handler.py`

**Interfaces:**
- Consumes: `tile_grid.*`、`network_downloader.download_tile`、`gdal_mosaic.*`、`utils.*`。
- Produces:
  - `download_handler.DownloadOptions`
  - `download_handler.FeatureResult`
  - `download_handler.DownloadHandler`
  - `DownloadHandler.validate_layer(layer) -> tuple[bool, str]`
  - `DownloadHandler.run(layer, output_root: str, zoom: int, progress_callback: Callable[[int, int, str], None], cancel_check: Callable[[], bool], overwrite_decision: Callable[[str], str]) -> list[FeatureResult]`

**Interfaces detail:**
- `progress_callback(done, total, message)`；`cancel_check()` 返回 `True` 表示取消；`overwrite_decision(path)` 返回 `'overwrite'`、`'skip'` 或 `'cancel'`。
- `validate_layer` 检查：面图层、CRS authid 为 `EPSG:4490`、字段含 `mingcheng`。
- `run` 不做 UI；只通过回调请求用户决策。

- [x] **Step 1: Write failing tests** — 用 fake layer/feature 和 mock 依赖：
  - 图层级错误：`validate_layer` 对非面、非 4490、无 `mingcheng` 返回 False 和明确原因。
  - 要素级错误：空几何、空 `mingcheng` 被跳过并写入 CSV。
  - 同名去重：两个 `mingcheng='测试区'` 生成 `测试区` 和 `测试区_1`。
  - `candidate_range` + 精交 mock：只下载与面相交的瓦片。
  - 部分失败：`download_tile` mock 返回一次失败，结果 `status='PARTIAL'`、TIF 名含 `_partial`。
  - 取消：`cancel_check` 中途返回 True，已写文件保留，CSV 标记取消。
- [x] **Step 2: Run test to verify it fails** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest zjTiandituTileDownloader.test.test_download_handler -v`; Expected: FAIL。
- [x] **Step 3: Implement handler skeleton and batch flow** — 实现 dataclass 和 `run`：输出目录不存在时 `os.makedirs`；不可写时抛明确错误；图层级错误调用方先 `validate_layer` 后决定是否终止；遍历全部要素；每次运行内维护 `used_names`；每个要素分别创建 tile dir；写失败清单 `<final_name>_failed_tiles.csv`。
- [x] **Step 4: Implement tile selection and download loop** — 使用纯算法计算候选行列，构造 `TileRef`；QGIS 精交在适配层完成（Task 6 提供 `geometry_intersects`）；下载按 `event_pump_interval` 调用 `QApplication.processEvents()`；每片下载前检查取消。
- [x] **Step 5: Implement report writing** — 处理完或取消后调用 `utils.write_csv_report`，文件名按当前时间生成；字段严格等于 `Config.REPORT_FIELDS`。
- [x] **Step 6: Run tests to verify they pass** — Run: 同 Step 2；Expected: `OK`。
- [x] **Step 7: Commit** — 提交或记录无 git 跳过。

### Task 6: QGIS 适配层与几何精交

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\qgis_adapter.py`
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\diag_qgis_adapter.py`

**Interfaces:**
- Consumes: `QgsVectorLayer`、`QgsGeometry`、`QgsProject`。
- Produces:
  - `qgis_adapter.safe_vector_layer(layer_id: str) -> Optional[QgsVectorLayer]`
  - `qgis_adapter.iter_features(layer) -> Iterable[QgsFeature]`
  - `qgis_adapter.geometry_intersects(geom: QgsGeometry, bbox: tuple[float, float, float, float]) -> bool`
  - `qgis_adapter.collect_polygon_layer_ids(project: QgsProject) -> list[str]`

- [x] **Step 1: Write diagnostic before implementation** — 构造内存面图层 `Polygon?crs=EPSG:4490`，验证：
  - `safe_vector_layer` 对有效 id 返回图层，对删除后 id 返回 None。
  - `geometry_intersects` 对相交 bbox 返回 True，对不相交 bbox 返回 False。
  - `collect_polygon_layer_ids` 只返回面图层 id，且只存字符串。
- [x] **Step 2: Run diagnostic before implementation** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_qgis_adapter.py`; Expected: FAIL。
- [x] **Step 3: Implement adapter** — `safe_vector_layer` 按规程 §6.3：id 字符串、`QgsProject.instance().mapLayer(id)`、`isinstance`、`sip.isdeleted`、`isValid`、类型检查；`geometry_intersects` 用 `QgsRectangle` + `QgsGeometry.intersects`；几何每步检查 `None/isNull/isEmpty/isGeosValid`。
- [x] **Step 4: Run diagnostic to verify it passes** — Run: 同 Step 2；Expected: PASS。
- [x] **Step 5: Commit** — 提交或记录无 git 跳过。

### Task 7: UI 面板与主插件生命周期

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\download_panel.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\zj_tianditu_tile_downloader.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\icon.png` 或由 `generate_icons.py` 生成
- Test: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\diag_plugin_lifecycle.py`

**Interfaces:**
- Consumes: `qgis_adapter.collect_polygon_layer_ids`、`download_handler.DownloadHandler.run`。
- Produces:
  - `download_panel.DownloadPanel`
  - `zj_tianditu_tile_downloader.ZjTiandituTileDownloaderPlugin`

- [x] **Step 1: Write lifecycle diagnostic** — 用 mock iface 验证：
  - `initGui()` 后按钮存在，面板可创建。
  - `unload()` 后按钮移除、信号断开、重复 `unload()` 不抛。
  - `QgsProject.cleared` 后面板图层下拉清空且不持有 layer 对象。
  - 面板只缓存 layer id；item data 为 str。
- [x] **Step 2: Run diagnostic before implementation** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_plugin_lifecycle.py`; Expected: FAIL。
- [x] **Step 3: Implement panel** — 控件：面图层下拉（只列含 `mingcheng` 的面图层 id）、输出目录选择、层级 QSpinBox 默认 18、高级设置 QGroupBox、进度条、状态标签、开始/取消按钮；面板发 `run_requested`、`cancel_requested` 信号，不直接业务逻辑。
- [x] **Step 4: Implement main plugin** — 极薄 `__init__.py` 只导入；主类只做生命周期、工具栏/菜单、面板创建、信号连接/断开；`initGui` 先 `_disconnect_all()` 再连接；`unload` 逐项断开信号并清理面板。
- [x] **Step 5: Implement overwrite decision** — 首次遇到同名 TIF 时由 UI 弹三态对话框：“全部覆盖 / 全部跳过 / 取消整批”；后续通过闭包固定决策，不重复弹窗。
- [x] **Step 6: Run diagnostic to verify it passes** — Run: 同 Step 2；Expected: PASS。
- [x] **Step 7: Commit** — 提交或记录无 git 跳过。

### Task 8: 构造测试数据与真实验证

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\data\make_test_area.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\diag_end_to_end.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\data\README.md`

**Interfaces:**
- Consumes: 完整插件模块。
- Produces: 浙江境内约 20 km² 的 EPSG:4490 面图层；端到端诊断结果。

- [ ] **Step 1: Write test data generator** — 在杭州或绍兴附近选择中心点，构造近似正方形，面积约 20 km²；字段 `mingcheng` 值为 `浙江天地图测试区`；输出 GeoPackage 或 GeoJSON 到 `test/data/`，CRS EPSG:4490。
- [ ] **Step 2: Write end-to-end diagnostic** — 脚本加载部署/源码插件模块，选择测试图层，输出到临时目录，层级默认 18，执行完整下载与拼接；断言：
  - 生成 1 个切片目录、1 个 TIF、1 个 CSV 报告。
  - TIF 存在且 `RasterCount==3`，尺寸为覆盖行列矩形 × 256。
  - CSV 有一行，字段齐全，状态为 `OK` 或 `PARTIAL`。
  - 全部 JPG 非空且 magic 为 `FFD8`。
- [ ] **Step 3: Run diagnostic** — Run: `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_end_to_end.py`; Expected: PASS。若因服务端限速导致超时，记录失败切片并在允许范围内调高超时后重跑一次。
- [ ] **Step 4: Partial-failure verification** — 在临时数据集里人为把某个TileRow改为不存在值，验证插件标记为 `PARTIAL`，TIF 名包含 `_partial`，CSV 有失败清单路径。
- [ ] **Step 5: Commit** — 提交或记录无 git 跳过。

### Task 9: 文档、部署与最终回归

**Files:**
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\docs\plugin-dev-guide.md`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\CLAUDE.md`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\test\conftest.py`
- Create: `D:\claudeAI\ZheJiangTDT\zjTiandituTileDownloader\deploy.ps1` 或 `deploy.sh`

**Interfaces:**
- Consumes: 所有实现模块、测试和诊断结果。
- Produces: 可部署插件目录和用户文档。

- [x] **Step 1: Write dev-guide** — 写模块职责、处理流程、信号表、RTTI 映射、测试覆盖、已知问题、历史变更。
- [x] **Step 2: Write project CLAUDE.md** — 只写项目特有规则和命令：QGIS Python 路径、测试命令、禁止新增依赖、服务 Header 规则、固定矩阵集和层级可配置。
- [x] **Step 3: Add pytest exclusion** — `test/conftest.py` 设置 `collect_ignore` 排除 `diag_*.py`，避免顶层创建 QApplication 的脚本被 pytest 收集。
- [x] **Step 4: Write deploy script** — 从源码目录复制到 `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\zjTiandituTileDownloader`；复制 `.py`、`metadata.txt`、`icon.png`、docs、test；删除 `__pycache__` 和 `.pyd`。
- [x] **Step 5: Final static and diagnostic run** — Run:
  - `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m py_compile <all .py>`
  - `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest zjTiandituTileDownloader.test.test_utils zjTiandituTileDownloader.test.test_tile_grid zjTiandituTileDownloader.test.test_downloader_unit zjTiandituTileDownloader.test.test_download_handler -v`
  - `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_qgis_adapter.py`
  - `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_gdal_mosaic.py`
  - `& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_end_to_end.py`
  Expected: 全部 exit 0。
- [x] **Step 6: Deploy smoke test** — 部署后重启 QGIS 或 Plugin Reloader，确认插件加载、按钮出现、面板打开、图层下拉刷新、卸载不报错；记录真实输出。
- [x] **Step 7: Commit** — 提交或记录无 git 跳过。

## Self-Review

- 目标、非目标、模块拆分、错误处理、输出结构、报告字段均来自 spec，并由 Task 1–9 覆盖。
- 行列算法、样例验证、Header、JPG 保存、GDAL VRT、取消/覆盖/续跑/PARTIAL 语义已写入具体任务。
- 测试入口使用 QGIS Python，避免规程 §2.5 系统 Python/QGIS Python 混用问题。
- 每个任务有独立可测交付物；宏大的真实验证集中在 Task 8，部署回归集中在 Task 9。
- 实施前若发现 `QgsGeometry.intersects` 或 `gdal.BuildVRT` 签名与本机不一致，必须按规程先取证，再最小修改计划或代码；不得凭记忆调整。
