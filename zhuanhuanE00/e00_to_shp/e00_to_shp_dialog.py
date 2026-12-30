# -*- coding: utf-8 -*-
"""E00 转 SHP 对话框与后台任务（QDialog + QgsTask）。

- E00ConvertTask：后台线程按 (path, [layer_names]) 列表调用 e00_to_shp_core.convert_e00。
- E00ToShpDialog：文件/图层树、输出目录、覆盖/加载选项、进度条、日志、结果报告。
"""

import os
import traceback

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsMessageLog,
    QgsProject,
    QgsTask,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from . import e00_to_shp_core as core
from .config_constants import (
    DEFAULT_OUTPUT_SUBDIR,
    E00_FILE_FILTER,
    LOG_CHANNEL,
    TASK_DESCRIPTION,
)

COL_FILE = 0
COL_GEOM = 1
COL_COUNT = 2

_KIND_LABEL = {
    core.KIND_COMPRESSED: "压缩",
    core.KIND_UNSUPPORTED: "不支持",
    core.KIND_ERROR: "错误",
}


class E00ConvertTask(QgsTask):
    """后台转换任务：jobs = [(e00_path, [layer_names]), ...]。"""

    def __init__(self, jobs, out_dir, overwrite):
        super().__init__(TASK_DESCRIPTION, QgsTask.Flag.CanCancel)
        self.jobs = list(jobs)
        self.out_dir = out_dir
        self.overwrite = bool(overwrite)
        self.results = []
        self.error = ""

    def run(self):
        try:
            total = max(1, len(self.jobs))
            for i, (path, layers) in enumerate(self.jobs):
                if self.isCanceled():
                    break

                def _progress(frac, _i=i, _total=total):
                    try:
                        self.setProgress(max(0.0, min(100.0, (_i + frac) / _total * 100.0)))
                    except RuntimeError:
                        pass

                result = core.convert_e00(
                    path,
                    self.out_dir,
                    layers,
                    self.overwrite,
                    progress_cb=_progress,
                    cancel_cb=self.isCanceled,
                )
                self.results.append(result)
            return not self.isCanceled()
        except Exception:
            self.error = traceback.format_exc()
            return False


class E00ToShpDialog(QDialog):
    """E00 转 SHP 主对话框（模态，由主插件 exec_()）。"""

    def __init__(self, iface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self._task = None
        self._syncing = False
        self._entries = []  # [{path, kind, message, layers, item}]
        self.setWindowTitle("E00 转 SHP")
        self.setMinimumWidth(760)
        self.resize(840, 620)
        self._build_ui()
        self._set_running(False)

    # ────────────────────────── UI ──────────────────────────

    def _build_ui(self):
        root = QVBoxLayout(self)

        root.addWidget(QLabel("E00 文件（可多选；展开后勾选要导出的图层）："))

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["E00 文件 / 图层", "几何类型", "要素数"])
        self.tree.setColumnWidth(COL_FILE, 420)
        self.tree.setColumnWidth(COL_GEOM, 130)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setAlternatingRowColors(True)
        root.addWidget(self.tree, 1)

        file_row = QHBoxLayout()
        self.add_btn = QPushButton("添加 E00 文件…", self)
        self.remove_btn = QPushButton("移除选中", self)
        self.clear_btn = QPushButton("清空", self)
        file_row.addWidget(self.add_btn)
        file_row.addWidget(self.remove_btn)
        file_row.addWidget(self.clear_btn)
        file_row.addStretch(1)
        root.addLayout(file_row)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("输出目录："))
        self.out_dir_edit = QLineEdit(self)
        self.out_dir_edit.setPlaceholderText("默认：<E00 所在目录>/e00_shp_out")
        self.browse_btn = QPushButton("浏览…", self)
        out_row.addWidget(self.out_dir_edit, 1)
        out_row.addWidget(self.browse_btn)
        root.addLayout(out_row)

        opt_row = QHBoxLayout()
        self.overwrite_check = QCheckBox("覆盖已存在的同名 SHP", self)
        self.load_check = QCheckBox("转换完成后加载到 QGIS", self)
        self.load_check.setChecked(True)
        opt_row.addWidget(self.overwrite_check)
        opt_row.addWidget(self.load_check)
        opt_row.addStretch(1)
        root.addLayout(opt_row)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        root.addWidget(self.progress_bar)

        self.log_edit = QPlainTextEdit(self)
        self.log_edit.setReadOnly(True)
        self.log_edit.setMinimumHeight(140)
        root.addWidget(self.log_edit, 1)

        bottom = QHBoxLayout()
        self.status_label = QLabel("就绪", self)
        bottom.addWidget(self.status_label, 1)
        self.cancel_btn = QPushButton("取消", self)
        self.run_btn = QPushButton("开始转换", self)
        self.run_btn.setDefault(True)
        bottom.addWidget(self.cancel_btn)
        bottom.addWidget(self.run_btn)
        root.addLayout(bottom)

        self.add_btn.clicked.connect(self._on_add_files)
        self.remove_btn.clicked.connect(self._on_remove_selected)
        self.clear_btn.clicked.connect(self._on_clear)
        self.browse_btn.clicked.connect(self._on_browse_outdir)
        self.run_btn.clicked.connect(self._on_run_clicked)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        self.tree.itemChanged.connect(self._on_item_changed)

    # ────────────────────────── 槽（只做异常兜底） ──────────────────────────

    def _on_add_files(self):
        try:
            self._do_add_files()
        except RuntimeError:
            pass

    def _on_remove_selected(self):
        try:
            self._do_remove_selected()
        except RuntimeError:
            pass

    def _on_clear(self):
        try:
            self._do_clear()
        except RuntimeError:
            pass

    def _on_browse_outdir(self):
        try:
            self._do_browse_outdir()
        except RuntimeError:
            pass

    def _on_run_clicked(self):
        try:
            self._do_run_clicked()
        except RuntimeError:
            pass

    def _on_cancel_clicked(self):
        try:
            self._do_cancel_clicked()
        except RuntimeError:
            pass

    def _on_item_changed(self, item, column):
        try:
            self._do_item_changed(item, column)
        except RuntimeError:
            pass

    def _on_task_progress(self, value):
        try:
            self._do_task_progress(value)
        except RuntimeError:
            pass

    def _on_task_completed(self, *args):
        # QGIS 3.40 的 QgsTask.taskCompleted() 不带参数（旧文档写作 taskCompleted(bool)）。
        # 槽若写成 (self, success) 会在信号发射时 TypeError 被吞掉、槽不执行（真实 QGIS 冒烟踩过）。
        try:
            self._do_task_finished(True, terminated=False)
        except RuntimeError:
            pass

    def _on_task_terminated(self):
        try:
            self._do_task_finished(False, terminated=True)
        except RuntimeError:
            pass

    # ────────────────────────── 文件与图层树 ──────────────────────────

    def _do_add_files(self):
        start_dir = os.path.dirname(self._entries[0]["path"]) if self._entries else ""
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 E00 文件", start_dir, E00_FILE_FILTER)
        if paths:
            self.add_files(paths)

    def add_files(self, paths):
        """添加一批 E00 文件（去重）；返回新增数量。供对话框与测试调用。"""
        added = 0
        for path in paths:
            norm = os.path.normcase(os.path.abspath(path))
            if any(os.path.normcase(os.path.abspath(e["path"])) == norm for e in self._entries):
                continue
            self._add_one_file(path)
            added += 1
        if added and not self.out_dir_edit.text().strip():
            first = self._entries[0]["path"]
            self.out_dir_edit.setText(os.path.join(os.path.dirname(first), DEFAULT_OUTPUT_SUBDIR))
        return added

    def _add_one_file(self, path):
        info = core.inspect_e00(path)
        self._syncing = True
        try:
            item = QTreeWidgetItem(self.tree)
            item.setText(COL_FILE, os.path.basename(path))
            item.setToolTip(COL_FILE, path)
            item.setData(COL_FILE, Qt.UserRole, path)
            entry = {
                "path": path,
                "kind": info.kind,
                "message": info.message,
                "layers": info.layers,
                "item": item,
            }
            if info.kind == core.KIND_COVERAGE:
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(COL_FILE, Qt.Checked)
                item.setText(COL_GEOM, "coverage E00")
                item.setText(COL_COUNT, "%d 层" % len(info.layers))
                for layer in info.layers:
                    child = QTreeWidgetItem(item)
                    child.setText(COL_FILE, layer.name)
                    child.setText(COL_GEOM, layer.geom_type)
                    child.setText(COL_COUNT, str(layer.feature_count) if layer.feature_count >= 0 else "")
                    child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                    child.setCheckState(COL_FILE, Qt.Checked)
                    child.setData(COL_FILE, Qt.UserRole, layer.name)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
                item.setText(COL_GEOM, _KIND_LABEL.get(info.kind, "错误"))
                item.setText(COL_COUNT, info.message)
                item.setToolTip(COL_COUNT, info.message)
                item.setForeground(COL_COUNT, QBrush(QColor(190, 30, 30)))
            item.setExpanded(True)
            self._entries.append(entry)
        finally:
            self._syncing = False

    def _do_remove_selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        top_items = []
        for it in items:
            top = it.parent() or it
            if all(top is not existing for existing in top_items):
                top_items.append(top)
        for top in top_items:
            self._entries = [e for e in self._entries if e["item"] is not top]
            index = self.tree.indexOfTopLevelItem(top)
            if index >= 0:
                self.tree.takeTopLevelItem(index)

    def _do_clear(self):
        self.tree.clear()
        self._entries = []

    def _do_browse_outdir(self):
        start = self.out_dir_edit.text().strip()
        if not start and self._entries:
            start = os.path.dirname(self._entries[0]["path"])
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if chosen:
            self.out_dir_edit.setText(chosen)

    def _do_item_changed(self, item, column):
        if self._syncing or column != COL_FILE:
            return
        self._syncing = True
        try:
            parent = item.parent()
            if parent is None:
                state = item.checkState(COL_FILE)
                if state != Qt.PartiallyChecked:
                    for i in range(item.childCount()):
                        item.child(i).setCheckState(COL_FILE, state)
            else:
                states = [parent.child(i).checkState(COL_FILE) for i in range(parent.childCount())]
                if states and all(s == Qt.Checked for s in states):
                    parent.setCheckState(COL_FILE, Qt.Checked)
                elif states and all(s == Qt.Unchecked for s in states):
                    parent.setCheckState(COL_FILE, Qt.Unchecked)
                else:
                    parent.setCheckState(COL_FILE, Qt.PartiallyChecked)
        finally:
            self._syncing = False

    def collect_jobs(self):
        """返回 [(e00_path, [勾选的图层名]), ...]。"""
        jobs = []
        for entry in self._entries:
            if entry["kind"] != core.KIND_COVERAGE:
                continue
            item = entry["item"]
            names = []
            for i in range(item.childCount()):
                child = item.child(i)
                if child.checkState(COL_FILE) != Qt.Unchecked:
                    names.append(child.data(COL_FILE, Qt.UserRole))
            if names:
                jobs.append((entry["path"], names))
        return jobs

    # ────────────────────────── 运行 / 取消 / 收尾 ──────────────────────────

    def _is_running(self):
        task = self._task
        if task is None:
            return False
        try:
            return bool(task.isActive())
        except RuntimeError:
            return False

    def _set_running(self, running):
        self.add_btn.setEnabled(not running)
        self.remove_btn.setEnabled(not running)
        self.clear_btn.setEnabled(not running)
        self.browse_btn.setEnabled(not running)
        self.out_dir_edit.setEnabled(not running)
        self.overwrite_check.setEnabled(not running)
        self.load_check.setEnabled(not running)
        self.tree.setEnabled(not running)
        self.run_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)

    def _do_run_clicked(self):
        if self._is_running():
            return
        jobs = self.collect_jobs()
        out_dir = self.out_dir_edit.text().strip()
        if not jobs:
            QMessageBox.warning(self, "E00 转 SHP", "请先添加可转换的 E00 文件并勾选至少一个图层。")
            return
        if not out_dir:
            QMessageBox.warning(self, "E00 转 SHP", "请先选择输出目录。")
            return
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "E00 转 SHP", "无法创建输出目录：%s" % exc)
            return

        self.log_edit.clear()
        self.progress_bar.setValue(0)
        self._log("开始转换：%d 个文件 → %s" % (len(jobs), out_dir))
        for entry in self._entries:
            if entry["kind"] != core.KIND_COVERAGE:
                self._log("[跳过] %s：%s" % (os.path.basename(entry["path"]), entry["message"]))

        task = E00ConvertTask(jobs, out_dir, self.overwrite_check.isChecked())
        task.progressChanged.connect(self._on_task_progress)
        task.taskCompleted.connect(self._on_task_completed)
        task.taskTerminated.connect(self._on_task_terminated)
        self._task = task
        self._set_running(True)
        self.status_label.setText("转换中…")
        QgsApplication.taskManager().addTask(task)

    def _do_cancel_clicked(self):
        task = self._task
        if task is not None and task.isActive():
            task.cancel()
            self.status_label.setText("正在取消…")
            self._log("已请求取消…")

    def _do_task_progress(self, value):
        try:
            self.progress_bar.setValue(int(max(0.0, min(100.0, float(value)))))
        except (TypeError, ValueError):
            pass

    def _do_task_finished(self, success, terminated):
        task = self._task
        if task is None:
            return
        self._task = None
        self._set_running(False)
        results = list(getattr(task, "results", None) or [])
        error = getattr(task, "error", "")
        if terminated and not error:
            self.status_label.setText("已取消")
        else:
            self.status_label.setText("完成" if success else "结束（有失败）")
        if not terminated:
            self.progress_bar.setValue(100)
        self._write_report(results)
        if error:
            self._log("任务异常：\n" + error)
        if self.load_check.isChecked():
            self._load_results(results)
        self._notify_summary(results, terminated)

    def _write_report(self, results):
        self._log("===== 转换结果 =====")
        if not results:
            self._log("（没有结果）")
            return
        for res in results:
            name = os.path.basename(res.path)
            if res.kind != core.KIND_COVERAGE:
                self._log("[跳过] %s：%s" % (name, res.message))
                continue
            self._log(
                "[%s] %s（%s，%.1fs）"
                % ("成功" if res.ok else "未完成", name, res.message, res.elapsed)
            )
            for lr in res.layers:
                if lr.status == core.STATUS_OK:
                    self._log("    OK   %s：%d 要素 → %s" % (lr.layer_name, lr.feature_count, lr.out_path))
                    if lr.skipped_fields:
                        self._log("         跳过字段（Shapefile 不支持的类型）：%s" % ", ".join(lr.skipped_fields))
                elif lr.status == core.STATUS_SKIPPED_EXISTS:
                    self._log("    跳过 %s：%s" % (lr.layer_name, lr.message))
                elif lr.status == core.STATUS_CANCELLED:
                    self._log("    取消 %s" % lr.layer_name)
                else:
                    self._log("    失败 %s：%s" % (lr.layer_name, lr.message))

    def _load_results(self, results):
        added = 0
        for res in results:
            for lr in res.layers:
                if lr.status != core.STATUS_OK or not lr.out_path:
                    continue
                if not os.path.exists(lr.out_path):
                    self._log("加载失败（文件不存在）：%s" % lr.out_path)
                    continue
                layer_name = os.path.splitext(os.path.basename(lr.out_path))[0]
                layer = QgsVectorLayer(lr.out_path, layer_name, "ogr")
                if layer.isValid():
                    QgsProject.instance().addMapLayer(layer)
                    added += 1
                else:
                    self._log("加载失败：%s" % lr.out_path)
        if added:
            self._log("已加载 %d 个图层到 QGIS" % added)
        return added

    def _notify_summary(self, results, terminated):
        n_ok = sum(1 for r in results if r.ok)
        n_fail = sum(1 for r in results if (not r.ok) and r.kind == core.KIND_COVERAGE)
        n_skip = sum(1 for r in results if r.kind != core.KIND_COVERAGE)
        if terminated:
            text = "已取消"
        elif n_fail:
            text = "%d 个文件失败" % n_fail
        else:
            text = "%d 个文件完成" % n_ok
            if n_skip:
                text += "，%d 个文件不支持已跳过" % n_skip
        try:
            bar = self.iface.messageBar() if self.iface is not None else None
            if bar is not None:
                if terminated or n_fail:
                    bar.pushWarning("E00 转 SHP", text)
                else:
                    bar.pushSuccess("E00 转 SHP", text)
        except (AttributeError, RuntimeError):
            pass

    def _log(self, message):
        try:
            self.log_edit.appendPlainText(message)
        except RuntimeError:
            pass
        try:
            QgsMessageLog.logMessage(message, LOG_CHANNEL, Qgis.Info)
        except Exception:
            pass

    # ────────────────────────── 关闭保护 ──────────────────────────

    def closeEvent(self, event):
        if self._is_running():
            QMessageBox.information(self, "E00 转 SHP", "转换正在进行，请先等待完成或点击“取消”。")
            event.ignore()
            return
        event.accept()

    def reject(self):
        if self._is_running():
            QMessageBox.information(self, "E00 转 SHP", "转换正在进行，请先等待完成或点击“取消”。")
            return
        super().reject()
