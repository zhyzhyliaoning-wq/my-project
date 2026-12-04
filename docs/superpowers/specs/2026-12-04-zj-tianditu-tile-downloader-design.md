# 浙江天地图切片下载与拼接插件设计规格

状态：待用户批准

## 1. 背景与动机

用户需要在 QGIS 中根据一个已有的 CGCS2000（EPSG:4490）面要素图层，按要素逐个下载浙江天地图影像切片，并把每个要素覆盖的切片拼接成一个独立 GeoTIFF。浙江天地图 `imgmap` WMTS 服务可以直接通过带官网 `Referer` 和浏览器 `User-Agent` 的 HTTP GET 获取影像，不需要 token；但 `default028mm` 是 EPSG:4490 的非标准瓦片矩阵，不能套用 Web Mercator 的 XYZ 公式。

目标用户场景是：在 QGIS 插件中选择一个含 `mingcheng` 字段的面图层，选择输出根目录和切片层级，插件遍历全部面要素；每个要素生成一个以 `mingcheng` 清洗名命名的切片文件夹和一个同名 GeoTIFF；不自动加载到 QGIS。

## 2. 目标

1. 在 QGIS 3.40+ 中提供可加载的 PyQGIS 插件，下拉框只列出有效面图层且包含 `mingcheng` 字段。
2. 用户可选择输出根目录和切片层级；矩阵集固定为 `default028mm`，坐标系固定为 EPSG:4490 / CGCS2000。
3. 按 `default028mm` 的 GetCapabilities TileMatrix 定义计算每个面要素在指定层级的覆盖瓦片行列。
4. 对每个瓦片矩形与面要素相交的切片执行下载，服务返回的 JPEG 原样保存为 `.jpg`。
5. 每个要素输出一个切片目录、一个矩形 RGB GeoTIFF；不做范围面裁剪，不自动加载 QGIS。
6. 下载失败重试后跳过并记录；已有同名切片默认跳过；覆盖同名 TIF 前弹窗确认。
7. 批处理结束在输出根目录生成 CSV 运行报告。

## 3. 非目标

1. 不申请或使用 token；当前服务已通过官网 Referer + 浏览器 UA 验证可用。
2. 不转换为 PNG；用户已确认直接保存原始 JPEG，扩展名 `.jpg`。
3. 不按范围面裁剪 GeoTIFF；只输出覆盖切片的最小外接矩形 TIF。
4. 不自动把 TIF 加载到 QGIS。
5. 不实现并发下载；用户已选择分块同步下载 + 事件泵。
6. 不引入 `requests`、`Pillow` 等第三方依赖；使用 QGIS Python 自带 `urllib.request`、`osgeo.gdal`、`QImage`（如需诊断图像）和标准库。
7. 不修改用户输入的面图层数据；插件只读图层。
8. 不处理 `esritilematirx` 或其他矩阵集；固定 `default028mm`。

## 4. 方案

### 4.1 模块拆分

插件目录建议命名为 `zjTiandituTileDownloader`，放在工作区下作为源码目录。

| 文件 | 职责 | QGIS 依赖 |
|---|---|---|
| `__init__.py` | 仅提供 `classFactory(iface)` | 无业务逻辑 |
| `metadata.txt` | 插件元数据，`qgisMinimumVersion=3.40` | 无 |
| `zj_tianditu_tile_downloader.py` | 主插件类：生命周期、工具栏/菜单、面板创建与调度 | 是 |
| `download_panel.py` | UI 面板：图层下拉、输出目录、层级、高级设置、进度、取消、执行按钮 | 是（PyQt/QGIS 类型仅用于控件） |
| `download_handler.py` | 批处理编排：读取图层要素、调用纯算法、下载、拼接、汇总报告 | 是 |
| `tile_grid.py` | 纯算法：解析 Capabilities XML、按矩阵定义计算瓦片行列、瓦片 bbox、min/max 行列、文件名清洗 | 否 |
| `gdal_mosaic.py` | GDAL 适配：由瓦片 JPG 列表和行列范围创建 VRT，Translate 为 GeoTIFF | 是（osgeo.gdal） |
| `network_downloader.py` | HTTP GET 下载、Header、重试、超时、保存 JPG、失败记录；不依赖 QGIS 可直接测试 | 否 |
| `config_constants.py` | 服务 URL、默认 Referer/UA、层级、矩阵集、重试/超时/事件泵间隔等常量 | 否 |
| `utils.py` | 日志、CSV 写出、路径清洗等通用小函数 | 否或轻依赖 |
| `docs/plugin-dev-guide.md` | 架构说明、流程、信号表、已知问题 | 文档 |
| `test/test_tile_grid.py` | 纯算法单测：Capabilities 解析、行列计算、bbox、命名清洗 | 否 |
| `test/test_downloader_unit.py` | 下载器单测：mock URL open，验证 Header、重试、保存和失败记录 | 否（mock urllib） |
| `test/diag_gdal_mosaic.py` | QGIS Python 环境诊断：用几张本地测试 JPG 生成 VRT/TIF | 是 |
| `test/diag_end_to_end.py` | 真实验证：构造浙江境内约 20 km² EPSG:4490 小范围面图层并跑通全流程 | 是 |
| `test/data/` | 构造测试数据输出目录，不提交大块成果 | 否 |

### 4.2 数据结构

```python
@dataclass(frozen=True)
class TileMatrix:
    identifier: int
    scale_denominator: float
    top_left_corner: tuple[float, float]
    matrix_width: int
    matrix_height: int
    tile_width: int
    tile_height: int

@dataclass(frozen=True)
class TileRef:
    row: int
    col: int
    west: float
    south: float
    east: float
    north: float

@dataclass(frozen=True)
class DownloadOptions:
    referer: str
    user_agent: str
    timeout_seconds: float
    retry_count: int
    event_pump_interval: int
    skip_existing_tiles: bool

@dataclass
class FeatureResult:
    fid: int
    original_name: str
    final_name: str
    tile_count: int
    success_count: int
    failed_count: int
    tif_path: str
    tile_dir: str
    failure_log_path: str
    status: str
    message: str = ""
```

### 4.3 核心流程

```text
用户选择面图层 / 输出根目录 / 切片层级 / 高级选项
  → 下载或读取本地缓存的 GetCapabilities XML
  → 解析 default028mm 的指定层 TileMatrix
  → 遍历面图层全部要素
      → 校验几何与 mingcheng
      → 清洗并去重名称
      → 将面几何统一按 EPSG:4490 读取（输入图层已确定为 4490；仍检查 CRS）
      → 用瓦片矩阵计算候选瓦片行列范围
      → 逐片先用 bbox 粗筛，再用 QgsGeometry.intersects 判断瓦片是否与要素几何精交
      → 生成该要素切片目录
      → 分块下载 JPG 并保存；失败重试后记录
      → 若 TIF 已存在则弹窗确认覆盖
      → 用 GDAL VRT + gdal_translate 拼接矩形 GeoTIFF
      → 记录 FeatureResult
  → 在输出根目录写 CSV 报告
  → 在 QGIS 日志和面板显示汇总
```

### 4.4 坐标与瓦片计算约束

1. `default028mm` 的 GetCapabilities 中 `SupportedCRS` 为 `urn:ogc:def:crs:EPSG::4490`。
2. 每个层级的 `ScaleDenominator` 和 `MatrixWidth/Height` 从 Capabilities 读取，不硬编码 Web Mercator 公式。
3. 行列计算采用 **Capabilities 的 MatrixWidth/MatrixHeight 直接推导每像素度数**，并把行列裁剪到 `[0, matrix_width-1]` / `[0, matrix_height-1]`。用户明确要求“保证覆盖优先，可以超出要素范围，不用裁剪要素范围”，因此边界处的矩形 TIF 可以超出面要素实际范围。实施前必须用已知样例瓦片验证该算法；不再直接使用 `scale_denominator * 0.00028 / 111319.49` 近似作为最终口径。
4. 输入图层 CRS 必须是 EPSG:4490；若不是，插件立即终止整批并提示，不静默转换。用户已明确范围面确定为 CGCS2000。
5. 瓦片 bbox 用与行列计算一致的矩阵参数生成，先用于 bbox 粗筛候选，再用 `QgsGeometry.intersects` 做几何精交，保证凹形/细长面边缘准确。
6. 瓦片请求 URL 固定为：
   `https://ditu.zjzwfw.gov.cn/services/wmts/imgmap/default/oss?layer=imgmap&style=default&tilematrixset=default028mm&Service=WMTS&Request=GetTile&Version=1.0.0&Format=image%2Fjpgpng&TileMatrix={z}&TileCol={col}&TileRow={row}`
   请求头必须包含官网 `Referer` 和浏览器 `User-Agent`。

### 4.5 UI 与交互

主入口为工具栏按钮和插件菜单项。激活后显示一个非模态 Dock 或普通面板（实现阶段定）。面板包含：

- 面图层下拉：只列有效、非删除、包含 `mingcheng` 字段的面图层；只存 layer id，不缓存 layer 对象。
- 输出目录选择器：用户选择固定输出根目录。
- 切片层级输入：默认 18，整数；矩阵集固定显示 `default028mm`。
- 高级设置（可折叠）：Referer、User-Agent、超时、重试次数、事件泵间隔、已存在切片是否跳过。
- 进度条、状态标签、取消按钮、开始按钮。

面板只发用户意图信号，不直接下载或写文件；handler 执行业务。执行期间禁用开始按钮，取消按钮设置 `_cancelled` 标志，handler 在分块和每片下载前检查。

### 4.6 错误处理与数据安全

1. **图层级错误**：图层整体不是面图层、完全没有 `mingcheng` 字段、CRS 非 4490：立即终止整批并弹窗提示，不生成报告。用户已确认这是图层级错误，不逐要素跳过。
2. **要素级几何错误**：空几何、无效几何、要素 `mingcheng` 为空：跳过该要素，记录到 CSV 和 QGIS 日志，继续处理其余要素。
3. **命名冲突**：非法 Windows 文件名字符 `\/:*?"<>|` 和控制字符替换为 `_`；首尾空格和句点去除；清洗后为空时用 `feature_<fid>` 兜底；仅本次运行内按最终名称全局去重，重名追加 `_1`、`_2`。原始名和最终名写入 CSV。
4. **切片下载**：网络异常、401/403、404、空响应或非 JPEG 内容视为失败；按高级设置重试；仍失败则记入失败清单，继续其他切片。若某要素失败切片数大于 0，仍拼接已成功的瓦片，TIF 名加 `_partial` 后缀，CSV 标记 `PARTIAL`。
5. **续跑**：同名切片 `.jpg` 已存在且非空时默认跳过；该行为来自用户选择。
6. **覆盖 TIF**：首次遇到同名 `.tif` 时一次性询问“全部覆盖 / 全部跳过 / 取消整批”，后续不再逐个弹窗。取消整批时立即停止，保留已下载切片，不再生成新的 TIF。
7. **取消**：用户点击取消后保留已下载 JPG 和已生成 TIF，立即停止后续处理并写部分 CSV，CSV 中标记取消状态。
8. **输出目录**：运行时若输出根目录不存在则自动创建；若创建失败或不可写，立即终止整批并提示。
9. **网络与隐私**：只访问浙江天地图服务；不上传本地数据；日志不输出敏感本机信息。
10. **只读输入**：插件不修改输入图层、不启动编辑、不写回要素。

### 4.7 拼接规则

1. 对某要素，按成功下载 JPG 的最小/最大行列构造矩形网格。
2. 使用 GDAL VRT 描述每列、每行的 JPG 文件及其地理变换；地理变换原点取最小列、最小行的瓦片左上角经纬度，像素大小取矩阵分辨率对应的经纬度。
3. 输出 TIF 为 RGB 三波段，Deflate 压缩；不设透明、不按范围面裁剪。
4. 若某个瓦片下载失败，VRT 对应位置留空（GDAL 以 NoData/黑色填充）；CSV 记录失败切片清单。
5. 用 `osgeo.gdal` 的 `BuildVRT` 或等价 VRT 写入 API，再用 `Translate` 输出 GeoTIFF；具体 API 以本机 QGIS Python 最小脚本取证结果为准。

### 4.8 报告与日志

输出根目录下生成 `download_report_YYYYMMDD_HHMMSS.csv`，字段：

`fid,original_name,final_name,status,tile_count,success_count,failed_count,tile_dir,tif_path,failure_log_path,message`

QGIS 日志通道固定为 `ZJTDT Tile Downloader`。每个要素至少记录开始、切片数、完成状态；失败切片只在失败清单和 CSV 中详列，避免刷屏。

### 4.9 现状与取证

已验证：

- 浙江天地图在线地图页面 `https://zhejiang.tianditu.gov.cn/map` 可打开；前端样式 `dem.json` 使用同一 `imgmap` 服务 URL。
- 直接访问 GetTile 无 Header 返回 401 `{"message":"该访问不在白名单内，请携带token访问"}`。
- 带 `Referer: https://zhejiang.tianditu.gov.cn/map` 和浏览器 `User-Agent` 后，用户给出的 TileMatrix=16/TileCol=54534/TileRow=11080 返回 200 `image/jpeg`，256×256 像素。
- GetCapabilities 可访问，`default028mm` 的 `SupportedCRS` 为 EPSG:4490；18 级 `ScaleDenominator=2130.337841084797`、`MatrixWidth=220820`、`MatrixHeight=45854`。
- 本机 QGIS：3.40.6-Bratislava；QGIS Python 可执行 `from osgeo import gdal`，GDAL 版本 3.10.3。
- 工作区目录当前只有规程文件，未发现现成插件代码可复用。

## 5. 影响面

新建插件目录与文档、测试目录；不修改现有生产插件。测试阶段会在工作区 `test/data` 或临时目录构造小范围面图层和下载成果，不改动用户原始数据。部署时需复制到 QGIS 插件目录，但本设计文档批准前不做部署。

## 6. 验证标准

| 验证项 | 通过标准 |
|---|---|
| 静态语法 | 所有 `.py` 经 QGIS Python `py_compile` 通过 |
| 纯算法单测 | Capabilities 解析返回 18 级正确矩阵；行列计算对已知经纬度落在预期范围；命名清洗覆盖非法字符、重名、空值 |
| 下载器单测 | mock HTTP 成功时保存 JPG；Header 含 Referer/UA；401/超时触发重试；失败写清单 |
| GDAL 诊断 | 用本地小 JPG 网格生成 VRT 和 TIF；TIF 尺寸、波段数、geotransform 正确 |
| 真实数据回归 | 用户/插件构造浙江境内约 20 km² EPSG:4490 面图层；默认 18 级预计约 900–1000 张切片；完整跑通下载、续跑、命名、报告、拼接 |
| UI 与生命周期 | 插件加载/卸载不报错；图层增删、字段缺失、工程清空后面板不持有失效 layer；重复 unload 不抛 |
| 覆盖规则 | 对凹形/细长面，先用 bbox 粗筛再用 `QgsGeometry.intersects` 精交；下载瓦片为与面几何相交的瓦片；矩形 TIF geotransform 与最小行列一致 |
| 报告 | CSV 行数等于处理要素数（含跳过项）；字段齐全；失败清单可定位到行列号 |

## 7. 备选方案与取舍

1. **单文件/少模块实现**：代码初期少，但下载、算法、UI、拼接混杂，不符合规程的纯算法分离与单一事实源要求，后期难排查。
2. **调用 QGIS Processing/GDAL 外部命令拼接**：依赖处理算法或外部可执行文件路径，参数兼容性和错误定位不如直接构造 VRT 稳定。
3. **用 Pillow 拼图后 GDAL 赋坐标**：需新增依赖，且 QGIS Python 不保证自带 Pillow；本方案采用 GDAL 原生能力更稳妥。
4. **并发下载**：速度更快，但用户选择了分块同步下载；避免线程安全和 QGIS 主线程信号复杂度。

采用方案 A：纯算法 + QGIS 适配 + GDAL VRT 拼接。理由是与用户规程最一致、依赖最少、可测试性最好，且本机已验证 GDAL 可用。

## 8. 风险与未决问题

1. **EPSG:4490 经纬度瓦片跨度**：最终口径已改为按 Capabilities 的 MatrixWidth/MatrixHeight 直接推导每像素度数并裁剪行列到矩阵范围内；实施前仍须用已知样例瓦片验证。用户明确“保证覆盖优先，可以超出要素范围”，因此不再裁剪要素范围。
2. **GDAL VRT 对 JPEG 瓦片的地理变换表达**：实施阶段需先用最小诊断脚本验证 VRT geotransform 与 TIF 输出坐标；不能只凭代码推断。
3. **服务稳定性与限速**：18 级 20 km² 约千张切片，下载时间取决于服务端限速；高级设置允许调节超时和重试，但不能规避服务方访问策略。
4. **GetCapabilities 获取方式**：实施时可选择首次运行下载并缓存到插件临时目录，或把已解析的矩阵常量写入 `config_constants.py`。推荐运行时读取 Capabilities 并做本地缓存，避免矩阵参数变更导致结果错误。
5. **“继续处理失败要素”的 TIF 完整度**：当前设计允许部分失败仍拼接并标记 `PARTIAL`；如果用户后续要求“完整才算成功”，需调整策略。
6. **UI 形态**：Dock 或普通面板尚未强制规定；实施计划中根据 QGIS 生命周期和规程选择，默认优先非模态 Dock。
