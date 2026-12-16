# -*- coding: utf-8 -*-
"""子类解析与子类属性写入测试（加载部署目录代码）。"""
import importlib.util
import os
import pathlib
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import (
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsField,
    QgsFillSymbol,
    QgsLayerTreeModel,
    QgsProject,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgsLayerTreeView, QgsMapCanvas
from qgis.PyQt.QtCore import Qt, QVariant

app = QgsApplication([], True)
app.initQgis()

DEPLOY = os.path.join(
    os.path.expandvars(r"%APPDATA%"), "QGIS", "QGIS3", "profiles", "default",
    "python", "plugins", "auto_spline",
)
assert os.path.isdir(DEPLOY), "部署目录不存在：%s" % DEPLOY
assert not list(pathlib.Path(DEPLOY).rglob("*.pyd")), "部署目录存在 .pyd"

sys.path.insert(0, os.path.dirname(DEPLOY))
pkg = types.ModuleType("auto_spline")
pkg.__path__ = [DEPLOY]
sys.modules["auto_spline"] = pkg


def load(name):
    full = "auto_spline." + name
    spec = importlib.util.spec_from_file_location(full, os.path.join(DEPLOY, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


load("config_constants")
load("spline_algorithm")
adapter = load("geometry_adapter")
resolver = load("subtype_resolver")
settings_mod = load("settings_dialog")
simplify_mod = load("simplify_dialog")
tool_mod = load("spline_map_tool")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


# ----------------------------------------------------------------------
# 1. 纯逻辑：过滤表达式解析
# ----------------------------------------------------------------------
check("eq single", resolver.parse_filter_equalities("\"Name2\" = '耕地'") == {"Name2": "耕地"})
check(
    "eq multi AND",
    resolver.parse_filter_equalities("\"Name2\" = '耕地' AND \"Code2\" = '18010300'")
    == {"Name2": "耕地", "Code2": "18010300"},
)
check("eq escaped quote", resolver.parse_filter_equalities("\"Name2\" = 'a''b'") == {"Name2": "a'b"})
check("eq numeric", resolver.parse_filter_equalities("\"Code2\" = 18010300") == {"Code2": 18010300})
check("eq ignores OR", resolver.parse_filter_equalities("\"Name2\" = 'a' OR \"Name2\" = 'b'") == {})
check(
    "eq ignores fallback rule",
    resolver.parse_filter_equalities(
        "\"Name2\" IS NULL OR \"Name2\" NOT IN ('耕地', '园地')"
    ) == {},
)
check("eq empty", resolver.parse_filter_equalities("") == {})
check("eq None", resolver.parse_filter_equalities(None) == {})

# 标签拆分
check("label parse basic", resolver.parse_label("耕地_18010300") == ("耕地", "18010300"))
check(
    "label parse comma",
    resolver.parse_label("天然草地、城市绿地_18010600") == ("天然草地、城市绿地", "18010600"),
)
check("label parse no underscore", resolver.parse_label("耕地") == ("耕地", ""))
check(
    "label parse qc",
    resolver.parse_label("套合精度-套合误差较大，超过4个像素_产品精度")
    == ("套合精度-套合误差较大，超过4个像素", "产品精度"),
)

# 项目模板匹配
TEMPLATES = {
    "植被": {
        "耕地": {"Code1": "18000000", "Name1": "植被", "Code2": "18010300", "Name2": "耕地"},
        "其它": {"Code1": "99000000", "Name1": "其它", "Code2": "9999", "Name2": "其它"},
    },
    "质检面错误": {
        "1套合精度-套合误差较大，超过4个像素": {
            "问题类型": "产品精度",
            "问题描述": "套合精度-套合误差较大，超过4个像素",
        }
    },
}
check(
    "template exact/prefix match",
    resolver.match_project_template(TEMPLATES, "植被", "耕地_18010300", {"Name2": "耕地"})
    == {"Code1": "18000000", "Name1": "植被", "Code2": "18010300", "Name2": "耕地"},
)
check(
    "template leading digit fallback",
    resolver.match_project_template(
        TEMPLATES, "质检面错误", "套合精度-套合误差较大，超过4个像素_产品精度",
        {"问题描述": "套合精度-套合误差较大，超过4个像素"},
    )
    == {"问题类型": "产品精度", "问题描述": "套合精度-套合误差较大，超过4个像素"},
)
check(
    "template unknown layer", resolver.match_project_template(TEMPLATES, "水系", "河流_12010000", {}) == {}
)

# 推断属性
VEG_FIELDS = ["fid", "geom", "Code2", "Name2", "Code1", "Name1", "ZYRY", "BZ", "MJ", "type", "uuid", "img"]
inferred = resolver.infer_attributes_from_rule(
    "植被", "耕地_18010300", {"Name2": "耕地"}, VEG_FIELDS
)
check(
    "infer vegetation farmland",
    inferred == {"Name2": "耕地", "Code2": "18010300", "Name1": "植被", "Code1": "18000000"},
)
other_inferred = resolver.infer_attributes_from_rule(
    "植被", "其它_9999", {"Name2": "其它"}, VEG_FIELDS
)
check(
    "infer vegetation other",
    other_inferred == {"Name2": "其它", "Code2": "9999", "Name1": "其它", "Code1": "99000000"},
)
qc_fields = ["fid", "geom", "问题类型", "问题描述"]
qc_inferred = resolver.infer_attributes_from_rule(
    "质检面错误", "套合精度-套合误差较大，超过4个像素_产品精度",
    {"问题描述": "套合精度-套合误差较大，超过4个像素"}, qc_fields,
)
check(
    "infer qc attrs",
    qc_inferred == {
        "问题描述": "套合精度-套合误差较大，超过4个像素",
        "问题类型": "产品精度",
    },
)

# ----------------------------------------------------------------------
# 2. QGIS 对象：规则/分类渲染器 → 图例项 → 子类属性
# ----------------------------------------------------------------------
def make_veg_layer():
    layer = QgsVectorLayer("Polygon?crs=EPSG:3857", "植被", "memory")
    layer.dataProvider().addAttributes(
        [
            QgsField("Code2", QVariant.String),
            QgsField("Name2", QVariant.String),
            QgsField("Code1", QVariant.String),
            QgsField("Name1", QVariant.String),
            QgsField("ZYRY", QVariant.String),
            QgsField("BZ", QVariant.String),
        ]
    )
    layer.updateFields()
    return layer


def set_rule_renderer(layer, rules):
    symbol = QgsFillSymbol.createSimple({"color": "255,0,0"})
    root = QgsRuleBasedRenderer.Rule(None)
    for label, expression in rules:
        rule = QgsRuleBasedRenderer.Rule(symbol.clone(), 0, 0, expression, label)
        root.appendChild(rule)
    layer.setRenderer(QgsRuleBasedRenderer(root))
    layer.triggerRepaint()


def legend_nodes_for(layer):
    project = QgsProject.instance()
    if project.mapLayer(layer.id()) is None:
        project.addMapLayer(layer)
    tree = project.layerTreeRoot()
    model = QgsLayerTreeModel(tree)
    layer_node = tree.findLayer(layer.id())
    parent_idx = model.node2index(layer_node)
    nodes = []
    for i in range(model.rowCount(parent_idx)):
        idx = model.index(i, 0, parent_idx)
        node = model.index2legendNode(idx)
        if node is not None:
            nodes.append(node)
    return model, tree, nodes


veg = make_veg_layer()
set_rule_renderer(
    veg,
    [
        ("耕地_18010300", "\"Name2\" = '耕地'"),
        ("园地_18010400", "\"Name2\" = '园地'"),
        (
            "",
            "\"Name2\" IS NULL OR \"Name2\" NOT IN ('耕地', '园地')",
        ),
    ],
)
model, tree, nodes = legend_nodes_for(veg)
check("rule legend nodes created", len(nodes) == 3)
check(
    "rule legend label accessible",
    veg.renderer() is not None and len(nodes) == 3
    and nodes[0].data(resolver.QgsLayerTreeModelLegendNode.RuleKeyRole) is not None,
)

res_no_tpl = resolver.resolve_subtype_for_legend_node(
    veg, nodes[0], project_templates={}, use_project_templates=False
)
check("rule resolve no template label", res_no_tpl is not None and res_no_tpl["label"] == "耕地_18010300")
check(
    "rule resolve no template attrs",
    res_no_tpl is not None
    and res_no_tpl["attributes"]
    == {"Name2": "耕地", "Code2": "18010300", "Name1": "植被", "Code1": "18000000"},
)

res_with_tpl = resolver.resolve_subtype_for_legend_node(
    veg, nodes[1], project_templates=TEMPLATES, use_project_templates=False
)
check("rule resolve template used", res_with_tpl is not None and res_with_tpl["label"] == "园地_18010400")
# 园地不在 TEMPLATES（仅耕地/其它），走推断
check(
    "rule resolve template fallback",
    res_with_tpl is not None
    and res_with_tpl["attributes"]["Code2"] == "18010400"
    and res_with_tpl["attributes"]["Name2"] == "园地",
)

res_other = resolver.resolve_subtype_for_legend_node(
    veg, nodes[2], project_templates={}, use_project_templates=False
)
if not (res_other is None or res_other["attributes"] == {}):
    print("DEBUG fallback node:", nodes[2].data(0), res_other)
check(
    "rule fallback rule unresolved",
    res_other is None or res_other["attributes"] == {},
)

# 分类渲染器
cat_layer = make_veg_layer()
symbol = QgsFillSymbol.createSimple({"color": "0,255,0"})
cat_renderer = QgsCategorizedSymbolRenderer(
    "Name2", [QgsRendererCategory("耕地", symbol, "耕地_18010300")]
)
cat_layer.setRenderer(cat_renderer)
cat_model, cat_tree, cat_nodes = legend_nodes_for(cat_layer)
check("categorized legend node created", len(cat_nodes) == 1)
cat_res = resolver.resolve_subtype_for_legend_node(
    cat_layer, cat_nodes[0], project_templates=TEMPLATES, use_project_templates=False
)
check("categorized resolve label", cat_res is not None and cat_res["label"] == "耕地_18010300")
check(
    "categorized resolve attrs use template",
    cat_res is not None
    and cat_res["attributes"].get("Code2") == "18010300"
    and cat_res["attributes"].get("Name2") == "耕地"
    and cat_res["attributes"].get("Name1") == "植被"
    and cat_res["attributes"].get("Code1") == "18000000",
)

# 从图层树视图读取选中子类（经代理模型）
class FakeIfaceView:
    def __init__(self, view):
        self._view = view

    def layerTreeView(self):
        return self._view


project = QgsProject.instance()
if project.mapLayer(veg.id()) is None:
    project.addMapLayer(veg)
tree2 = project.layerTreeRoot()
model2 = QgsLayerTreeModel(tree2)
view = QgsLayerTreeView()
view.setModel(model2)
proxy = view.model()
layer_node = tree2.findLayer(veg.id())
p_idx = model2.node2index(layer_node)
legend_idx = model2.index(0, 0, p_idx)
proxy_idx = proxy.mapFromSource(legend_idx)
view.setCurrentIndex(proxy_idx)
check("view has selected legend node", view.currentLegendNode() is not None)
fake_iface = FakeIfaceView(view)
sel = resolver.resolve_selected_subtype(fake_iface, veg)
check(
    "resolve_selected_subtype via view",
    sel is not None and sel["label"] == "耕地_18010300"
    and sel["attributes"].get("Code2") == "18010300",
)

# 选中子类属于其它图层时忽略
other_layer = make_veg_layer()
other_layer.setName("其它层")
check("wrong layer selection ignored", resolver.resolve_selected_subtype(fake_iface, other_layer) is None)

# ----------------------------------------------------------------------
# 3. 写入要素时应用子类属性
# ----------------------------------------------------------------------
writer_layer = QgsVectorLayer("Polygon?crs=EPSG:3857", "耕地", "memory")
writer_layer.dataProvider().addAttributes(
    [
        QgsField("Code2", QVariant.String),
        QgsField("Name2", QVariant.String),
        QgsField("Code1", QVariant.String),
        QgsField("Name1", QVariant.String),
        QgsField("PZ", QVariant.String),
    ]
)
writer_layer.updateFields()
writer_layer.startEditing()
geom = adapter.build_geometry([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)], True)
check("writer geom valid", geom is not None)
feat = adapter.write_feature(
    writer_layer,
    geom,
    {"Code2": "18010300", "Name2": "耕地", "Code1": "18000000", "Name1": "植被", "不存在的字段": "x"},
)
check("writer feature added", feat is not None and writer_layer.featureCount() == 1)
if feat is not None:
    check("writer Code2", feat.attribute("Code2") == "18010300")
    check("writer Name2", feat.attribute("Name2") == "耕地")
    check("writer Code1", feat.attribute("Code1") == "18000000")
    check("writer Name1", feat.attribute("Name1") == "植被")
    check("writer unknown field ignored", feat.attribute("PZ") in (None, QVariant()))

# 未传 attributes：保持默认空值
writer_layer.undoStack().undo()
feat_default = adapter.write_feature(writer_layer, geom)
check(
    "writer default unchanged",
    feat_default is not None and feat_default.attribute("Code2") in (None, QVariant()),
)
writer_layer.undoStack().undo()

# ----------------------------------------------------------------------
# 4. SplineMapTool 写入时携带子类属性
# ----------------------------------------------------------------------
class FakeMessageBar:
    def pushWarning(self, title, msg):
        self.last = (title, msg)

    def pushMessage(self, *args, **kwargs):
        pass


class FakeIface:
    def __init__(self):
        self._bar = FakeMessageBar()

    def messageBar(self):
        return self._bar

    def mainWindow(self):
        return None


canvas = QgsMapCanvas()
tool = tool_mod.SplineMapTool(canvas, FakeIface())
tool.set_is_polygon(True)
tool.set_subtype(
    {
        "label": "耕地_18010300",
        "attributes": {"Code2": "18010300", "Name2": "耕地", "Code1": "18000000", "Name1": "植被"},
    }
)
tool._nodes = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
tool._ask_simplify = lambda g: g
tool._finish(writer_layer)
check("tool finish writes subtype feature", writer_layer.featureCount() == 1)
if writer_layer.featureCount() == 1:
    new_feat = list(writer_layer.getFeatures())[0]
    check(
        "tool finish subtype attrs",
        new_feat.attribute("Code2") == "18010300"
        and new_feat.attribute("Name2") == "耕地"
        and new_feat.attribute("Name1") == "植被",
    )
tool.deactivate()
check("tool deactivate clears subtype", tool._subtype is None)

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
