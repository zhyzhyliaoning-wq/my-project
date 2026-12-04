# 浙江天地图切片下载器插件开发说明

## 1. 插件概述

该插件按面要素图层遍历全部要素，使用浙江天地图 `imgmap` WMTS 服务下载指定层级影像切片，并按要素拼接为矩形 GeoTIFF。固定矩阵集为 `default028mm`，坐标系按 EPSG:4490 / CGCS2000 处理。

## 2. 文件结构与职责

| 文件 | 职责 |
|---|---|
| `__init__.py` | 仅提供 `classFactory` |
| `zj_tianditu_tile_downloader.py` | 主插件生命周期、工具栏、菜单、面板调度 |
| `download_panel.py` | 参数输入、进度、开始/取消按钮 |
| `download_handler.py` | 批处理编排、命名、下载循环、CSV 报告 |
| `tile_grid.py` | 纯算法：Capabilities 解析、矩阵度数、瓦片 bbox、行列范围、URL |
| `network_downloader.py` | GET 下载、Header、重试、JPEG magic 校验 |
| `gdal_mosaic.py` | VRT XML 生成、Translate 输出 GeoTIFF |
| `qgis_adapter.py` | RTTI 安全图层解析、几何精交 |
| `config_constants.py` | 服务与默认参数常量 |
| `utils.py` | 名称清洗、去重、CSV 写出 |

## 3. 处理流程

```text
用户选择图层/输出目录/层级
  → 校验图层（面、EPSG:4490、mingcheng 字段）
  → 解析 Capabilities 中 default028mm
  → 遍历要素
      → 名称清洗与本次运行内去重
      → 计算候选瓦片行列
      → bbox 粗筛 + QgsGeometry.intersects 精交
      → 下载 JPEG 到 .jpg
      → VRT + gdal_translate 生成矩形 TIF
      → 记录 FeatureResult
  → 输出 CSV 报告
```

## 4. 信号表

| 发送者 | 信号 | 接收者 | 用途 |
|---|---|---|---|
| `DownloadPanel` | `run_requested` | 主插件 `_on_run` | 开始批处理 |
| `DownloadPanel` | `cancel_requested` | 主插件 `_on_cancel` | 设置取消状态 |
| `QgsProject` | `layersAdded` | 主插件 `_on_layers_changed` | 刷新图层下拉 |
| `QgsProject` | `layersRemoved` | 主插件 `_on_layers_changed` | 刷新图层下拉 |
| `QgsProject` | `cleared` | 主插件 `_on_project_cleared` | 清空图层下拉 |

## 5. RTTI 落地

- 面板只存 layer id：`QComboBox.setItemData(id, Qt.UserRole)` 语义由 `currentData()` 保持。
- 所有图层访问通过 `qgis_adapter.safe_vector_layer(layer_id)`。
- 主插件 `unload()` 断开所有已登记信号，允许重复调用。
- 工程 `cleared` 后刷新下拉，不持有图层对象。

## 6. 测试覆盖

| 测试 | 覆盖 |
|---|---|
| `test_utils.py` | 名称清洗、去重、CSV 字段和编码 |
| `test_tile_grid.py` | Capabilities 解析、矩阵度数、瓦片 bbox、行列范围、URL |
| `test_downloader_unit.py` | Header、重试、404、非 JPEG、保存 JPEG |
| `test_download_handler.py` | 图层级错误、要素级跳过、去重、精交、PARTIAL、取消 |
| `diag_tile_grid_sample.py` | 真实样例瓦片返回 JPEG |
| `diag_gdal_mosaic.py` | VRT + Translate 生成 3 波段 TIF |
| `diag_qgis_adapter.py` | RTTI 安全解析和几何精交 |
| `diag_plugin_lifecycle.py` | init/unload、图层下拉、工程清空 |
| `diag_end_to_end_small.py` | 小范围真实下载、拼接、报告 |
| `diag_end_to_end.py` | 20 km² 全量回归，耗时较长，手动运行 |

## 7. 已知问题

- 完整 18 级 20 km² 范围约 1000 张切片，下载时间可能超过自动化工具单次时限；如需完整验收，请在 QGIS Python 中手动运行 `diag_end_to_end.py`。
- `Capabilities` 当前从打包的精简 XML 样本读取；服务矩阵定义变更时需更新 `test/data/imgmap_capabilities_sample.xml`。
- 下载服务返回 JPEG，不转 PNG；这是用户确认的输出格式。
- 最终 TIF 是矩形瓦片范围，不按范围面裁剪。

## 8. 历史变更

- 2026-12-04 初版：实现按面要素下载浙江天地图切片、JPG 保存、VRT 拼接、CSV 报告、QGIS 面板和生命周期。
