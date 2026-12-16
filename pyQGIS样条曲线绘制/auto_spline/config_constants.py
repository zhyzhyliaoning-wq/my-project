# -*- coding: utf-8 -*-
"""auto_spline 常量定义。禁止在此模块 import qgis / PyQt。"""

PLUGIN_NAME = "auto_spline"
PLUGIN_TITLE = "自动样条绘制"

# 采样模式
MODE_FIXED_COUNT = "fixed_count"
MODE_FIXED_SPACING = "fixed_spacing"
MODE_ADAPTIVE = "adaptive"
DEFAULT_MODE = MODE_ADAPTIVE
DEFAULT_SAMPLE_VALUE = 10.0
MIN_SAMPLE_VALUE = 1.0
MAX_FIXED_COUNT = 200
MAX_TOTAL_POINTS = 20000

# 自适应模式（向心 Catmull-Rom 插值型样条 + 分弧段弦高容差重采样：严格过全部点击节点，弯密直疏）
MODE_ADAPTIVE_LABEL = "自适应（拐弯加密）"
SAMPLE_VALUE_LABEL = "采样数值"
ADAPTIVE_TOLERANCE_LABEL = "弦高容差（地图单位）"
DEFAULT_ADAPTIVE_TOLERANCE = 0.05
MIN_ADAPTIVE_TOLERANCE = 0.0001
MAX_ADAPTIVE_TOLERANCE = 10000.0
ADAPTIVE_TOLERANCE_DECIMALS = 4
ADAPTIVE_TOLERANCE_STEP = 0.01

# 预览样式
PREVIEW_COLOR = (255, 0, 0, 100)
PREVIEW_WIDTH = 2
PREVIEW_Z_VALUE = 100
NODE_MARKER_COLOR = (255, 80, 0, 255)
NODE_MARKER_SIZE = 8
NODE_MARKER_WIDTH = 3
CURSOR_SEGMENT_COLOR = (255, 0, 0, 100)
CURSOR_SEGMENT_WIDTH = 1

# 容差与阈值
DUPLICATE_NODE_EPS = 1e-9
DENSE_SAMPLES_PER_SEGMENT = 40

# 简化（绘制完成后按距离简化）
DEFAULT_SIMPLIFY_TOLERANCE = 0.05
SIMPLIFY_TOLERANCE_DECIMALS = 6
SIMPLIFY_TOLERANCE_MAX = 1.0e9
SIMPLIFY_TOLERANCE_STEP = 0.01
SIMPLIFY_PREVIEW_COLOR = (0, 160, 0, 220)
SIMPLIFY_PREVIEW_WIDTH = 2
SIMPLIFY_DIALOG_TITLE = "简化几何"
SIMPLIFY_METHOD_LABEL = "按距离简化"
SIMPLIFY_UNIT_LABEL = "图层单位"
SIMPLIFY_STATS_FORMAT = "1 个要素：%d → %d 个顶点（%d%%）"

# QSettings 键（v2：旧键 auto_spline/sample_mode|sample_value 保存的 fixed_count
# 会覆盖新默认模式，故换新键，升级后默认进入自适应模式）
SETTINGS_MODE = "auto_spline/sample_mode_v2"
SETTINGS_VALUE = "auto_spline/sample_value_v2"
SETTINGS_SIMPLIFY_TOLERANCE = "auto_spline/simplify_tolerance"

# 消息文本
MSG_NO_ACTIVE_LAYER = "请先在图层面板中选择一个可编辑的线或面图层。"
MSG_LAYER_NOT_VECTOR = "当前图层不是矢量图层。"
MSG_LAYER_BAD_GEOMETRY = "当前图层必须是线图层或面图层。"
MSG_LAYER_NOT_EDITABLE = "当前图层不可编辑，请先开启编辑模式。"
MSG_LAYER_GEOGRAPHIC = "当前图层为地理坐标系（经纬度）；本工具仅支持投影坐标系图层。"
MSG_LAYER_HAS_ZM = "当前图层包含 Z 或 M 维度；本工具仅支持二维图层。"
MSG_NOT_ENOUGH_NODES_LINE = "至少需要 2 个节点才能生成线要素。"
MSG_NOT_ENOUGH_NODES_POLYGON = "至少需要 3 个节点才能生成面要素。"
MSG_INVALID_GEOMETRY = "生成的几何无效（可能自相交），请调整节点后重试；未写入要素。"
MSG_WRITE_FAILED = "写入要素失败，已撤销本次操作。"
MSG_SIMPLIFY_EMPTY = "简化后没有足够的顶点，请减小容差。"
MSG_SIMPLIFY_INVALID = "简化后几何无效（可能自相交或退化），请减小容差。"
MSG_SIMPLIFY_POINT_LIMIT = "简化后点数仍超过上限（%d），请增大容差或减少节点；未写入要素。" % MAX_TOTAL_POINTS

# 子类（分类/规则图例项）绘制
MSG_SUBTYPE_INFO_FORMAT = "当前绘制子类：%s（%s）"
MSG_SUBTYPE_UNRESOLVED = "所选子类未能解析出可填充的属性，将按图层默认值绘制。"
MSG_SUBTYPE_NO_LABEL = "（无标签）"
