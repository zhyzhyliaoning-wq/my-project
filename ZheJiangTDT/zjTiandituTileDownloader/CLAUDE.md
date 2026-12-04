# 项目规则

通用开发规范见仓库内 `../PyQGIS插件AI协作开发规程.md`（原路径 `D:\claudeAI\ZheJiangTDT\PyQGIS插件AI协作开发规程.md`）。本文件只记录本项目特有规则。

## 环境与命令

- 插件测试必须使用 QGIS Python：`& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat"`。
- 禁止用系统 Python 运行插件测试。
- 单元测试：`& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" -m unittest discover -s zjTiandituTileDownloader/test -p "test_*.py" -v`。
- 快速端到端：`& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_end_to_end_small.py`。
- 完整 20 km² 回归：`& "C:\Program Files\QGIS 3.40.6\bin\python-qgis-ltr.bat" zjTiandituTileDownloader\test\diag_end_to_end.py`，耗时较长。

## 业务规则

- 矩阵集固定 `default028mm`，层级由 UI 设置。
- 输入图层必须是 EPSG:4490 面图层且含 `mingcheng` 字段；否则终止整批。
- 下载返回 JPEG，保存为 `.jpg`，不转 PNG。
- 不按范围面裁剪 TIF，最终输出矩形瓦片范围。
- CSV 报告输出到用户选择的根目录。
- 服务请求必须带官网 Referer 和浏览器 User-Agent。

## 禁止事项

- 不引入 `requests`、`Pillow` 等第三方依赖。
- 不缓存 `QgsMapLayer` 对象，只缓存 layer id。
- 不在部署目录留下 `.pyd` 或 `__pycache__`。
- 不修改用户输入的面图层。
