# -*- coding: utf-8 -*-
"""真实 QGIS GUI 冒烟（一次性 diag，非自动回归；用 --code 启动）。

前置：
1. 插件已部署，且 QGIS3.ini 的 [PythonPlugins] 有 e00_to_shp=true（等价于插件管理器里启用）；
2. 本文件必须是 UTF-8 无 BOM（QGIS --code 读文件后直接执行）。

运行：
    "C:\\Program Files\\QGIS 3.40.14\\bin\\qgis-ltr-bin.exe" --code "<本文件路径>"

流程：插件自动加载 → 找含 "E00" 的 action → trigger 打开模态对话框 →
添加 fraspts.e00 → 点击开始转换 → 等任务结束（taskCompleted）→
检查进度=100 / 日志 / 项目图层 / 输出文件 → 关闭对话框 → 退出 QGIS。
结果写到 %TEMP%\\e00_qgis_smoke_result.txt。
"""

import os
import shutil
import traceback

from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QApplication, QAction

OUT = os.path.join(os.environ.get("TEMP", "."), "e00_qgis_smoke_result.txt")
TESTDATA = r"D:\claudeAI\zhuanhuanE00\testdata"
OUTDIR = os.path.join(os.environ.get("TEMP", "."), "e00_smoke_out")
STATE = {}


def log(msg):
    with open(OUT, "a", encoding="utf-8") as fh:
        fh.write(str(msg) + "\n")


def find_actions():
    from qgis.utils import iface

    return [a for a in iface.mainWindow().findChildren(QAction) if "E00" in (a.text() or "")]


def find_dialog():
    for w in QApplication.topLevelWidgets():
        if w.isVisible() and w.windowTitle() == "E00 转 SHP":
            return w
    return None


def step_open():
    try:
        from qgis.utils import plugins

        log("plugin_loaded=%s" % ("e00_to_shp" in plugins))
        acts = find_actions()
        log("actions_with_E00=%d" % len(acts))
        if not acts:
            log("no action -> quit")
            QTimer.singleShot(300, step_quit)
            return
        QTimer.singleShot(1500, step_dialog)
        acts[0].trigger()
    except Exception:
        log(traceback.format_exc())
        QTimer.singleShot(300, step_quit)


def step_dialog():
    try:
        dlg = find_dialog()
        log("dialog_visible=%s" % (dlg is not None))
        if dlg is None:
            QTimer.singleShot(300, step_quit)
            return
        STATE["dlg"] = dlg
        shutil.rmtree(OUTDIR, ignore_errors=True)
        dlg.add_files([os.path.join(TESTDATA, "fraspts.e00")])
        dlg.out_dir_edit.setText(OUTDIR)
        dlg.load_check.setChecked(True)
        log("jobs=%s" % (dlg.collect_jobs(),))
        dlg.run_btn.click()
        log("run_clicked task_set=%s" % (dlg._task is not None))
        QTimer.singleShot(800, step_poll)
    except Exception:
        log(traceback.format_exc())
        QTimer.singleShot(300, step_quit)


def step_poll():
    try:
        dlg = STATE.get("dlg")
        if dlg is None:
            step_quit()
            return
        if dlg._task is not None:
            QTimer.singleShot(500, step_poll)
            return
        log("task_done progress=%d" % dlg.progress_bar.value())
        log("log_text=%s" % dlg.log_edit.toPlainText().replace("\n", " | "))
        from qgis.core import QgsProject

        names = sorted(layer.name() for layer in QgsProject.instance().mapLayers().values())
        log("project_layers=%s" % names)
        if os.path.isdir(OUTDIR):
            log("out_files=%s" % sorted(os.listdir(OUTDIR)))
        else:
            log("out_files=NO OUTDIR")
        dlg.close()
        QTimer.singleShot(600, step_quit)
    except Exception:
        log(traceback.format_exc())
        QTimer.singleShot(300, step_quit)


def step_quit():
    try:
        log("quit")
        from qgis.utils import iface

        iface.actionExit().trigger()
    except Exception:
        log(traceback.format_exc())
        QApplication.instance().quit()


QTimer.singleShot(4000, step_open)
