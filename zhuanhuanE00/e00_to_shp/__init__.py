# -*- coding: utf-8 -*-
"""插件入口：只做懒加载，不在这里初始化 QGIS/UI/配置。"""


def classFactory(iface):
    from .e00_to_shp import E00ToShpPlugin

    return E00ToShpPlugin(iface)
