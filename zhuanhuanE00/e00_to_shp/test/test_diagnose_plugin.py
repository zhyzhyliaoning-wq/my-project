# -*- coding: utf-8 -*-
"""诊断：e00_to_shp 插件生命周期 + 对话框逻辑（部署目录代码，headless QGIS GUI 模式）。

覆盖：
- 0a 部署目录存在；0b 无 .pyd
- 1a-1f classFactory / initGui（幂等）/ unload（重复不抛）/ 工具栏与菜单注册
- 2a-2k 对话框：添加 3 个文件（2 coverage + 1 CL7）、图层树、勾选联动、collect_jobs、默认输出目录、去重
- 3a-3b E00ConvertTask 同步 run（fraspts LAB → 135）
- 4a _load_results 加载结果进 QgsProject
- 5a-5b 运行中 close 被拦截 / 非运行可关闭
- 6a-6c 完成后写报告 / 进度 100 / messageBar 汇总

运行：
    cmd //c "C:\Program Files\QGIS 3.40.14\bin\python-qgis-ltr.bat" test/test_diagnose_plugin.py
退出码：0 = 全部通过；1 = 有失败。
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import traceback
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QGIS_DISABLE_MESSAGE_HOOK", "1")

QGIS_PREFIX = os.environ.get("QGIS_PREFIX_PATH", r"C:\Program Files\QGIS 3.40.14\apps\qgis-ltr")
if os.path.isdir(os.path.join(QGIS_PREFIX, "python")):
    sys.path.insert(0, os.path.join(QGIS_PREFIX, "python"))

from qgis.core import QgsApplication, QgsProject  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402

qgs = QgsApplication([], True)  # GUI 模式（offscreen 平台）才能建 QWidget/QDialog
qgs.initQgis()

DEFAULT_DEPLOY = Path(
    os.path.expandvars(r"%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\e00_to_shp")
)
DEPLOY = Path(os.environ.get("E00_TO_SHP_DIR", str(DEFAULT_DEPLOY)))
TESTDATA = Path(os.environ.get("E00_TESTDATA_DIR", r"D:\claudeAI\zhuanhuanE00\testdata"))

STATS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    STATS.append((name, ok))
    print("  %s %s %s" % ("PASS" if ok else "FAIL", name, detail))


class MockMessageBar:
    def __init__(self):
        self.messages = []

    def pushSuccess(self, title, text):
        self.messages.append(("success", title, text))

    def pushWarning(self, title, text):
        self.messages.append(("warning", title, text))

    def pushCritical(self, title, text):
        self.messages.append(("critical", title, text))

    def pushInfo(self, title, text):
        self.messages.append(("info", title, text))


class MockIface:
    def __init__(self):
        from qgis.PyQt.QtWidgets import QMainWindow

        self._window = QMainWindow()
        self._bar = MockMessageBar()
        self.toolbar_added = []
        self.toolbar_removed = []
        self.menu_added = []
        self.menu_removed = []

    def mainWindow(self):
        return self._window

    def messageBar(self):
        return self._bar

    def addToolBarIcon(self, action):
        self.toolbar_added.append(action)

    def removeToolBarIcon(self, action):
        self.toolbar_removed.append(action)

    def addPluginToMenu(self, name, action):
        self.menu_added.append((name, action))

    def removePluginMenu(self, name, action):
        self.menu_removed.append((name, action))


def load_package(plugin_dir: Path):
    """按部署目录直载包（types.ModuleType + __path__），返回包入口模块。"""
    name = plugin_dir.name
    package = types.ModuleType(name)
    package.__path__ = [str(plugin_dir)]
    sys.modules[name] = package

    def load(module_name):
        full = "%s.%s" % (name, module_name)
        spec = importlib.util.spec_from_file_location(full, plugin_dir / (module_name + ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[full] = module
        spec.loader.exec_module(module)
        return module

    for sub in ("config_constants", "e00_to_shp_core", "e00_to_shp_dialog", "e00_to_shp"):
        load(sub)

    init_spec = importlib.util.spec_from_file_location(
        name, plugin_dir / "__init__.py", submodule_search_locations=[str(plugin_dir)]
    )
    init_module = importlib.util.module_from_spec(init_spec)
    sys.modules[name] = init_module
    init_spec.loader.exec_module(init_module)
    return init_module


print("=" * 70)
print("诊断：e00_to_shp 插件生命周期与对话框")
print("=" * 70)

tmp_root = tempfile.mkdtemp(prefix="e00_to_shp_plugin_")
added_layer_ids = []
try:
    check("0a 部署目录存在", DEPLOY.is_dir(), str(DEPLOY))
    check("0b 部署目录无 .pyd", not list(DEPLOY.rglob("*.pyd")))

    frasgeo = TESTDATA / "frasgeo.e00"
    fraspts = TESTDATA / "fraspts.e00"
    geol = TESTDATA / "geol_sfo.lin.e00"

    init_mod = load_package(DEPLOY)
    dialog_mod = sys.modules["e00_to_shp.e00_to_shp_dialog"]
    plugin_mod = sys.modules["e00_to_shp.e00_to_shp"]
    config_mod = sys.modules["e00_to_shp.config_constants"]

    # ── 1 生命周期 ──
    iface = MockIface()
    plugin = init_mod.classFactory(iface)
    check("1a classFactory 返回插件实例", isinstance(plugin, plugin_mod.E00ToShpPlugin))
    plugin.initGui()
    check(
        "1b initGui 创建 action 并注册工具栏/菜单",
        plugin.action is not None and len(iface.toolbar_added) == 1 and len(iface.menu_added) == 1,
        (len(iface.toolbar_added), len(iface.menu_added)),
    )
    check("1c action 文本 = 插件名", plugin.action.text() == config_mod.PLUGIN_NAME, plugin.action.text())
    plugin.initGui()  # 幂等：先移除旧 action 再建
    check(
        "1d 重复 initGui 幂等（旧 action 被移除）",
        len(iface.toolbar_added) == 2 and len(iface.toolbar_removed) == 1 and len(iface.menu_removed) == 1,
        (len(iface.toolbar_added), len(iface.toolbar_removed), len(iface.menu_removed)),
    )
    plugin.unload()
    check(
        "1e unload 移除 action",
        plugin.action is None and len(iface.toolbar_removed) == 2 and len(iface.menu_removed) == 2,
        (len(iface.toolbar_removed), len(iface.menu_removed)),
    )
    plugin.unload()
    check("1f 重复 unload 不抛", True)

    # ── 2 对话框 ──
    dlg = dialog_mod.E00ToShpDialog(iface)
    check("2a 对话框初始为空", dlg.tree.topLevelItemCount() == 0 and dlg.collect_jobs() == [])
    added = dlg.add_files([str(frasgeo), str(fraspts), str(geol)])
    check(
        "2b 添加 3 个文件（去重前）",
        added == 3 and dlg.tree.topLevelItemCount() == 3,
        (added, dlg.tree.topLevelItemCount()),
    )
    top0 = dlg.tree.topLevelItem(0)
    check(
        "2c frasgeo 4 个子图层且全勾选",
        top0.childCount() == 4
        and all(top0.child(i).checkState(0) == Qt.Checked for i in range(4)),
        top0.childCount(),
    )
    top2 = dlg.tree.topLevelItem(2)
    check(
        "2d geol 不可勾选 + 原因含 CL7",
        not bool(top2.flags() & Qt.ItemIsUserCheckable) and "CL7" in top2.text(2),
        top2.text(2),
    )
    jobs = dlg.collect_jobs()
    check(
        "2e collect_jobs 只含 2 个 coverage 文件",
        len(jobs) == 2
        and jobs[0][0] == str(frasgeo)
        and jobs[0][1] == ["ARC", "CNT", "LAB", "PAL"]
        and jobs[1][1] == ["LAB"],
        jobs,
    )
    check(
        "2f 默认输出目录 = <E00目录>/e00_shp_out",
        dlg.out_dir_edit.text() == os.path.join(os.path.dirname(str(frasgeo)), "e00_shp_out"),
        dlg.out_dir_edit.text(),
    )
    top0.child(3).setCheckState(0, Qt.Unchecked)
    check("2g 取消子项 → 父项半选", top0.checkState(0) == Qt.PartiallyChecked, top0.checkState(0))
    check("2h collect_jobs 排除 PAL", dlg.collect_jobs()[0][1] == ["ARC", "CNT", "LAB"], dlg.collect_jobs()[0][1])
    top0.child(3).setCheckState(0, Qt.Checked)
    check("2i 恢复勾选 → 父项全选", top0.checkState(0) == Qt.Checked, top0.checkState(0))
    top0.setCheckState(0, Qt.Unchecked)
    check(
        "2j 父项取消 → 子项全不选",
        all(top0.child(i).checkState(0) == Qt.Unchecked for i in range(4)),
    )
    top0.setCheckState(0, Qt.Checked)
    check("2k 重复添加去重", dlg.add_files([str(frasgeo)]) == 0 and dlg.tree.topLevelItemCount() == 3)

    # ── 3 任务同步 run ──
    task = dialog_mod.E00ConvertTask(
        [(str(fraspts), ["LAB"])], str(Path(tmp_root) / "task_out"), False
    )
    ok = task.run()
    check(
        "3a 任务 run 成功",
        ok is True and len(task.results) == 1 and task.results[0].ok,
        task.error,
    )
    check(
        "3b 任务结果 135 要素",
        len(task.results) == 1
        and len(task.results[0].layers) == 1
        and task.results[0].layers[0].feature_count == 135,
    )

    # ── 4 加载结果 ──
    dlg2 = dialog_mod.E00ToShpDialog(iface)
    before = set(QgsProject.instance().mapLayers().keys())
    loaded = dlg2._load_results(task.results)
    after = set(QgsProject.instance().mapLayers().keys())
    added_layer_ids.extend(after - before)
    check(
        "4a _load_results 加载 1 个图层",
        loaded == 1 and len(after - before) == 1,
        (loaded, len(after - before)),
    )

    # ── 5 关闭保护 ──
    class FakeActiveTask:
        def isActive(self):
            return True

    saved_info = dialog_mod.QMessageBox.information
    dialog_mod.QMessageBox.information = staticmethod(lambda *a, **k: None)
    try:
        dlg.show()
        dlg._task = FakeActiveTask()
        dlg.close()
        check("5a 运行中 close 被拦截", dlg.isVisible())
        dlg._task = None
        dlg.close()
        check("5b 非运行可关闭", not dlg.isVisible())
    finally:
        dialog_mod.QMessageBox.information = saved_info

    # ── 6 完成收尾（用已完成任务对象模拟） ──
    class DoneTask:
        results = task.results
        error = ""

    dlg3 = dialog_mod.E00ToShpDialog(iface)
    dlg3._do_task_progress(37.6)
    check("6a0 进度回调更新进度条", dlg3.progress_bar.value() == 37, dlg3.progress_bar.value())
    before = set(QgsProject.instance().mapLayers().keys())
    dlg3._task = DoneTask()
    dlg3._on_task_completed()  # QGIS 3.40 的 taskCompleted 信号不带参数
    after = set(QgsProject.instance().mapLayers().keys())
    added_layer_ids.extend(after - before)
    log_text = dlg3.log_edit.toPlainText()
    check(
        "6a 完成后写报告",
        "转换结果" in log_text and "LAB：135 要素" in log_text,
        log_text[-200:].replace("\n", " | "),
    )
    check("6b 完成后进度 100", dlg3.progress_bar.value() == 100, dlg3.progress_bar.value())
    check(
        "6c 完成后 messageBar 汇总",
        any(m[0] == "success" for m in iface._bar.messages),
        iface._bar.messages[-1] if iface._bar.messages else None,
    )
    check("6d 完成后任务已清空", dlg3._task is None)

except Exception:
    traceback.print_exc()
    STATS.append(("exception", False))
finally:
    try:
        for layer_id in added_layer_ids:
            try:
                QgsProject.instance().removeMapLayer(layer_id)
            except Exception:
                pass
    except Exception:
        pass
    # 退出前先销毁 QWidget，否则 GUI 模式 exitQgis 可能异常终止（无 Summary）
    try:
        from qgis.PyQt.QtWidgets import QApplication

        for name in ("dlg", "dlg2", "dlg3"):
            widget = globals().get(name)
            if widget is not None:
                try:
                    widget.close()
                    widget.deleteLater()
                except Exception:
                    pass
        if globals().get("iface") is not None:
            try:
                iface._window.close()
                iface._window.deleteLater()
            except Exception:
                pass
        QApplication.processEvents()
    except Exception:
        pass
    shutil.rmtree(tmp_root, ignore_errors=True)
    try:
        qgs.exitQgis()
    except Exception:
        pass

passed = sum(1 for _, ok in STATS if ok)
total = len(STATS)
print("Summary: %d/%d passed" % (passed, total))
sys.stdout.flush()
sys.exit(0 if total > 0 and passed == total else 1)
