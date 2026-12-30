# -*- coding: utf-8 -*-
"""配置常量集中处：插件名、默认输出子目录、编码、日志通道。"""

PLUGIN_NAME = "E00 转 SHP"
MENU_NAME = "E00 转 SHP"
LOG_CHANNEL = "E00ToShp"
SETTINGS_GROUP = "E00ToShp"

# 默认输出子目录：<E00 所在目录>/e00_shp_out
DEFAULT_OUTPUT_SUBDIR = "e00_shp_out"

# Shapefile 编码：写 DBF 为 UTF-8 并生成 .cpg
SHP_ENCODING = "UTF-8"

# 后台任务描述
TASK_DESCRIPTION = "E00 转 SHP"

# 文件对话框过滤
E00_FILE_FILTER = "E00 文件 (*.e00 *.E00);;所有文件 (*)"
