# -*- coding: utf-8 -*-
"""子类（渲染器分类/规则图例项）解析：把图层面板选中的子类转换为要素属性。

支持的子类来源（按优先级）：
1. 项目属性模板 ``AttributeTemplateFiller/templates`` 中该图层 + 子类的字段映射；
2. 渲染器本身：规则渲染器的过滤表达式（简单等值条件）与规则标签后缀代码、
   分类渲染器的分类字段与分类值/标签；
3. 对 Code1/Name1 等缺失属性按图层名与代码规则做保守推断。

未选中子类（或选中的是图层本身、其它图层的子类）时返回 ``None``，
调用方按原有默认值逻辑写入要素。
"""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Tuple

try:
    from qgis.core import (
        QgsCategorizedSymbolRenderer,
        QgsLayerTreeModelLegendNode,
        QgsProject,
        QgsRuleBasedRenderer,
    )
except ImportError:  # 纯逻辑测试可在无 QGIS 环境导入
    QgsCategorizedSymbolRenderer = None
    QgsLayerTreeModelLegendNode = None
    QgsProject = None
    QgsRuleBasedRenderer = None

Point = Tuple[float, float]

_PK_FIELD_NAMES = ("fid", "id", "ogc_fid", "objectid", "object_id", "pk")

# 简单的 "Field" = 'value' 或 Field = 123 条件
_EQ_TOKEN = re.compile(
    r"""\s*(?:"((?:[^"]|"")*)"|([A-Za-z_][A-Za-z0-9_]*))\s*=\s*"""
    r"""(?:'((?:[^']|'')*)'|(-?\d+(?:\.\d+)?))"""
)
_AND_SEP = re.compile(r"\s+AND\s+", re.IGNORECASE)
_UNSUPPORTED_OPS = re.compile(r"(\b(?:OR|NOT|IS|IN|LIKE|ILIKE)\b|~)", re.IGNORECASE)
_DIGITS = re.compile(r"^\d+$")
_LEADING_DIGITS = re.compile(r"^\d+")


# ----------------------------------------------------------------------
# 纯逻辑：表达式/标签解析与模板匹配（不依赖 QGIS 对象）
# ----------------------------------------------------------------------
def parse_filter_equalities(expression: Optional[str]) -> Dict[str, object]:
    """解析过滤表达式中的简单等值条件。

    例：``"Name2" = '耕地' AND "Code2" = '18010300'`` →
    ``{"Name2": "耕地", "Code2": "18010300"}``。
    包含 OR/NOT/IS/IN/LIKE 等复杂运算时返回空字典（不猜测）。
    """
    if not expression or not isinstance(expression, str):
        return {}
    text = expression.strip()
    if not text or _UNSUPPORTED_OPS.search(text):
        return {}

    result: Dict[str, object] = {}
    pos = 0
    while pos < len(text):
        match = _EQ_TOKEN.match(text, pos)
        if not match:
            return {}
        quoted_field, bare_field, quoted_value, numeric_value = match.groups()
        if quoted_field is not None:
            field = quoted_field.replace('""', '"')
        else:
            field = bare_field
        if quoted_value is not None:
            value: object = quoted_value.replace("''", "'")
        else:
            value = float(numeric_value) if "." in numeric_value else int(numeric_value)
        if not field:
            return {}
        result[field] = value
        pos = match.end()
        if pos >= len(text):
            break
        sep = _AND_SEP.match(text, pos)
        if not sep:
            return {}
        pos = sep.end()
    return result


def parse_label(label: Optional[str]) -> Tuple[str, str]:
    """把子类标签拆成 (名称部分, 代码后缀)。例：``耕地_18010300`` → ``('耕地','18010300')``。"""
    text = (label or "").strip()
    if "_" in text:
        name_part, suffix = text.rsplit("_", 1)
        return name_part.strip(), suffix.strip()
    return text, ""


def match_project_template(
    templates: Optional[Dict], layer_name: str, label: Optional[str], base_attrs: Optional[Dict[str, object]] = None
) -> Dict[str, object]:
    """在项目属性模板中查找当前子类对应的字段映射。

    ``templates`` 结构：``{图层名: {模板名: {字段: 值}}}``。
    匹配顺序：精确匹配标签/标签名部分/过滤条件值；再按去除模板名前导数字兜底
    （如质检模板 ``1要素自重合`` ↔ 子类 ``要素自重合``）。
    """
    if not isinstance(templates, dict):
        return {}
    layer_templates = templates.get(layer_name)
    if not isinstance(layer_templates, dict):
        return {}

    name_part, _suffix = parse_label(label)
    candidates: List[str] = []
    for item in [label, name_part]:
        if isinstance(item, str) and item and item not in candidates:
            candidates.append(item)
    for value in (base_attrs or {}).values():
        if isinstance(value, str) and value and value not in candidates:
            candidates.append(value)

    for key, value in layer_templates.items():
        if key in candidates and isinstance(value, dict):
            return dict(value)
    for key, value in layer_templates.items():
        stripped = _LEADING_DIGITS.sub("", key)
        if stripped and stripped in candidates and isinstance(value, dict):
            return dict(value)
    return {}


def infer_attributes_from_rule(
    layer_name: str,
    label: Optional[str],
    base_attrs: Optional[Dict[str, object]],
    field_names: List[str],
) -> Dict[str, object]:
    """无项目模板时，从规则标签 + 过滤条件推断要素属性。

    只填充图层中实际存在的字段；推断不确定的字段宁缺勿滥。
    """
    lower_to_actual: Dict[str, str] = {}
    for name in field_names or []:
        if isinstance(name, str):
            lower_to_actual.setdefault(name.lower(), name)

    def resolve(name: str) -> Optional[str]:
        return lower_to_actual.get(name.lower())

    attrs: Dict[str, object] = {}
    for key, value in (base_attrs or {}).items():
        actual = resolve(str(key))
        if actual is None or actual.lower() in _PK_FIELD_NAMES or value is None:
            continue
        attrs[actual] = value

    name_part, code_part = parse_label(label)

    code2 = resolve("Code2")
    name2 = resolve("Name2")
    if code2 and _DIGITS.match(code_part or "") and code2 not in attrs:
        attrs[code2] = code_part
    if name2 and name_part and name2 not in attrs:
        attrs[name2] = name_part

    code1 = resolve("Code1")
    name1 = resolve("Name1")
    if name1 and name1 not in attrs and (name_part or code_part or attrs.get(name2)):
        if name2 and attrs.get(name2) == "其它":
            attrs[name1] = "其它"
        elif layer_name:
            attrs[name1] = layer_name
    if code1 and code1 not in attrs and code2:
        code2_value = attrs.get(code2)
        if isinstance(code2_value, str) and len(code2_value) >= 2 and code2_value[:2].isdigit():
            attrs[code1] = code2_value[:2].ljust(8, "0")

    # 质检体系：标签形如 “问题描述_问题类型”
    qtype = resolve("问题类型")
    qdesc = resolve("问题描述")
    if qtype and qtype not in attrs and code_part and not _DIGITS.match(code_part):
        attrs[qtype] = code_part
    if qdesc and qdesc not in attrs and name_part:
        attrs[qdesc] = name_part

    return attrs


# ----------------------------------------------------------------------
# QGIS 适配：选中图例项 → 规则/分类 → 子类属性
# ----------------------------------------------------------------------
def _read_project_templates() -> Dict:
    if QgsProject is None:
        return {}
    try:
        raw, ok = QgsProject.instance().readEntry("AttributeTemplateFiller", "templates", "")
        if not ok or not raw:
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def get_selected_legend_node(iface):
    """获取图层面板当前选中的子类图例项（QgsLayerTreeModelLegendNode）。"""
    view = None
    try:
        if iface is not None and hasattr(iface, "layerTreeView"):
            view = iface.layerTreeView()
    except Exception:
        view = None
    if view is None:
        return None

    try:
        nodes = view.selectedLegendNodes()
        if nodes:
            return nodes[0]
    except Exception:
        pass
    try:
        node = view.currentLegendNode()
        if node is not None:
            return node
    except Exception:
        pass
    try:
        index = view.currentIndex()
        if index is not None and index.isValid():
            model = view.layerTreeModel() if hasattr(view, "layerTreeModel") else None
            if model is None:
                return None
            source_index = index
            try:
                proxy = view.model()
                if proxy is not None and proxy is not model and hasattr(proxy, "mapToSource"):
                    source_index = proxy.mapToSource(index)
            except Exception:
                pass
            if hasattr(model, "index2legendNode"):
                return model.index2legendNode(source_index)
    except Exception:
        pass
    return None


def get_legend_node_layer(legend_node):
    """由图例项取得所属矢量图层；失败返回 None。"""
    if legend_node is None:
        return None
    try:
        layer_node = legend_node.layerNode()
        if layer_node is not None:
            layer = layer_node.layer()
            if layer is not None:
                return layer
    except Exception:
        pass
    return None


def _find_rule(rule, rule_key: str):
    try:
        children = rule.children()
    except Exception:
        return None
    for child in children or []:
        try:
            if child.ruleKey() == rule_key:
                return child
            found = _find_rule(child, rule_key)
            if found is not None:
                return found
        except Exception:
            continue
    return None


def extract_legend_rule_info(renderer, rule_key) -> Optional[Tuple[str, Dict[str, object]]]:
    """根据图例项 ruleKey 在渲染器中定位规则/分类，返回 ``(标签, 基础属性)``。"""
    if renderer is None or not rule_key:
        return None
    try:
        if QgsRuleBasedRenderer is not None and isinstance(renderer, QgsRuleBasedRenderer):
            root = renderer.rootRule()
            if root is None:
                return None
            rule = _find_rule(root, rule_key)
            if rule is None:
                return None
            label = rule.label() or ""
            try:
                expression = rule.filterExpression()
            except Exception:
                expression = ""
            return label, parse_filter_equalities(expression)

        if QgsCategorizedSymbolRenderer is not None and isinstance(renderer, QgsCategorizedSymbolRenderer):
            for category in renderer.categories() or []:
                if category.uuid() == rule_key:
                    label = category.label() or ""
                    base: Dict[str, object] = {}
                    attr = renderer.classAttribute()
                    value = category.value()
                    if attr and value is not None:
                        base[attr] = value
                    return label, base
            return None
    except RuntimeError:
        return None
    return None


def resolve_subtype_for_legend_node(
    layer,
    legend_node,
    project_templates: Optional[Dict] = None,
    use_project_templates: bool = True,
) -> Optional[Dict[str, object]]:
    """把某个图层图例项解析为子类信息。

    Returns:
        ``{"label": 标签, "attributes": {字段名: 值}, "rule_key": key}``；
        无法解析为子类时返回 ``None``。
    """
    if layer is None or legend_node is None:
        return None
    try:
        if QgsLayerTreeModelLegendNode is None:
            return None
        rule_key = legend_node.data(QgsLayerTreeModelLegendNode.RuleKeyRole)
        renderer = layer.renderer()
    except Exception:
        return None
    info = extract_legend_rule_info(renderer, rule_key)
    if info is None:
        return None
    label, base_attrs = info

    field_names: List[str] = []
    try:
        fields = layer.fields()
        field_names = [fields.at(i).name() for i in range(fields.count())]
    except Exception:
        return None

    lower_to_actual = {name.lower(): name for name in field_names if isinstance(name, str)}

    def actual_name(name: str) -> Optional[str]:
        return lower_to_actual.get(str(name).lower())

    templates = project_templates if project_templates is not None else (
        _read_project_templates() if use_project_templates else {}
    )

    attrs: Dict[str, object] = {}
    template_attrs = match_project_template(templates, _layer_name(layer), label, base_attrs)
    if template_attrs:
        for key, value in base_attrs.items():
            actual = actual_name(key)
            if actual and actual.lower() not in _PK_FIELD_NAMES and value is not None:
                attrs[actual] = value
        for key, value in template_attrs.items():
            actual = actual_name(key)
            if actual and actual.lower() not in _PK_FIELD_NAMES and value is not None:
                attrs[actual] = value
        # 模板缺失的字段用渲染器推断补足（不覆盖模板已有值）
        inferred = infer_attributes_from_rule(_layer_name(layer), label, base_attrs, field_names)
        for key, value in inferred.items():
            attrs.setdefault(key, value)
    else:
        attrs = infer_attributes_from_rule(_layer_name(layer), label, base_attrs, field_names)

    return {
        "label": label,
        "attributes": attrs,
        "rule_key": rule_key,
    }


def _layer_name(layer) -> str:
    try:
        return layer.name() or ""
    except Exception:
        return ""


def resolve_selected_subtype(iface, layer) -> Optional[Dict[str, object]]:
    """解析图层面板当前选中的子类；未选中子类或子类不属于当前图层时返回 None。"""
    if layer is None:
        return None
    legend_node = get_selected_legend_node(iface)
    if legend_node is None:
        return None
    node_layer = get_legend_node_layer(legend_node)
    if node_layer is not None:
        try:
            if node_layer.id() != layer.id():
                return None
        except Exception:
            return None
    return resolve_subtype_for_legend_node(layer, legend_node)
