# -*- coding: utf-8 -*-
"""QGIS 插件入口：仅提供 classFactory，延迟导入主类。"""


def classFactory(iface):
    from .auto_spline import AutoSplinePlugin
    return AutoSplinePlugin(iface)
