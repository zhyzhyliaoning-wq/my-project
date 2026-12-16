# -*- coding: utf-8 -*-
"""自适应模式设置回归测试（加载部署目录代码）。

覆盖：默认模式为 adaptive + 0.05（旧 QSettings 键不覆盖）、对话框三种模式切换、
容差持久化、越界/非法值回退。测试结束后恢复 QSettings 原值。
"""
import importlib.util
import os
import sys
import types

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QGIS_DISABLE_MESSAGE_HOOK"] = "1"

from qgis.core import QgsApplication
from PyQt5.QtCore import QSettings

app = QgsApplication([], False)
app.initQgis()

DEPLOY = os.path.join(
    os.path.expandvars(r"%APPDATA%"), "QGIS", "QGIS3", "profiles", "default",
    "python", "plugins", "auto_spline",
)
assert os.path.isdir(DEPLOY), "部署目录不存在：%s" % DEPLOY
assert not list(__import__("pathlib").Path(DEPLOY).rglob("*.pyd")), "部署目录存在 .pyd"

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


const = load("config_constants")
dlg_mod = load("settings_dialog")

results = []


def check(name, condition):
    results.append((name, bool(condition)))
    print(("PASS" if condition else "FAIL") + " " + name)


s = QSettings()
KEYS = (
    const.SETTINGS_MODE,
    const.SETTINGS_VALUE,
    "auto_spline/sample_mode",
    "auto_spline/sample_value",
)
saved = {k: s.value(k, None) for k in KEYS}


def restore_all():
    for k, v in saved.items():
        if v is None:
            s.remove(k)
        else:
            s.setValue(k, v)
    s.sync()


try:
    # 模拟升级：旧键仍是 fixed_count / 10，新键不存在
    for k in (const.SETTINGS_MODE, const.SETTINGS_VALUE):
        s.remove(k)
    s.setValue("auto_spline/sample_mode", "fixed_count")
    s.setValue("auto_spline/sample_value", 10)
    s.sync()

    # 1. 默认进入自适应模式 0.05，旧键不覆盖
    mode, value = dlg_mod.SettingsDialog.get_values()
    check("default mode is adaptive", mode == const.MODE_ADAPTIVE)
    check("default adaptive tolerance 0.05",
          abs(value - const.DEFAULT_ADAPTIVE_TOLERANCE) < 1e-12)

    # 2. 对话框默认状态
    dlg = dlg_mod.SettingsDialog()
    check("combo has 3 modes", dlg._combo.count() == 3)
    check("adaptive listed first", dlg._combo.itemData(0) == const.MODE_ADAPTIVE)
    check("default index adaptive", dlg._combo.currentData() == const.MODE_ADAPTIVE)
    check("default spin value 0.05", abs(dlg._spin.value() - 0.05) < 1e-9)
    check("adaptive label", dlg._value_label.text() == const.ADAPTIVE_TOLERANCE_LABEL)
    check("adaptive decimals",
          dlg._spin.decimals() == const.ADAPTIVE_TOLERANCE_DECIMALS)
    check("adaptive min",
          abs(dlg._spin.minimum() - const.MIN_ADAPTIVE_TOLERANCE) < 1e-15)
    check("adaptive max",
          abs(dlg._spin.maximum() - const.MAX_ADAPTIVE_TOLERANCE) < 1e-9)

    # 3. 切换模式：各自数值与范围独立
    idx_fc = dlg._combo.findData(const.MODE_FIXED_COUNT)
    dlg._combo.setCurrentIndex(idx_fc)
    check("fixed_count label restored",
          dlg._value_label.text() == const.SAMPLE_VALUE_LABEL)
    check("fixed_count default value 10", abs(dlg._spin.value() - 10.0) < 1e-9)
    check("fixed_count decimals 3", dlg._spin.decimals() == 3)
    idx_ad = dlg._combo.findData(const.MODE_ADAPTIVE)
    dlg._combo.setCurrentIndex(idx_ad)
    check("adaptive value remembered after switch",
          abs(dlg._spin.value() - 0.05) < 1e-9)

    # 4. 修改容差并应用 -> 持久化
    emitted = []
    dlg.settings_changed.connect(lambda: emitted.append(1))
    dlg._spin.setValue(0.2)
    dlg.apply_settings()
    s.sync()
    check("apply emits settings_changed", len(emitted) == 1)
    check("saved adaptive tolerance",
          dlg_mod.SettingsDialog.get_values() == (const.MODE_ADAPTIVE, 0.2))

    # 5. 切换到固定段数并保存
    dlg._combo.setCurrentIndex(idx_fc)
    dlg._spin.setValue(25.0)
    dlg.apply_settings()
    s.sync()
    m2, v2 = dlg_mod.SettingsDialog.get_values()
    check("saved fixed_count mode",
          m2 == const.MODE_FIXED_COUNT and abs(v2 - 25.0) < 1e-9)

    # 6. 越界/非法值回退默认
    s.setValue(const.SETTINGS_MODE, const.MODE_ADAPTIVE)
    s.setValue(const.SETTINGS_VALUE, 0)
    s.sync()
    check("adaptive zero tolerance falls back",
          dlg_mod.SettingsDialog.get_values()
          == (const.MODE_ADAPTIVE, const.DEFAULT_ADAPTIVE_TOLERANCE))
    s.setValue(const.SETTINGS_VALUE, 1e9)
    s.sync()
    check("adaptive huge tolerance falls back",
          dlg_mod.SettingsDialog.get_values()
          == (const.MODE_ADAPTIVE, const.DEFAULT_ADAPTIVE_TOLERANCE))
    s.setValue(const.SETTINGS_MODE, "bogus")
    s.setValue(const.SETTINGS_VALUE, 10)
    s.sync()
    check("unknown mode falls back to adaptive",
          dlg_mod.SettingsDialog.get_values()
          == (const.MODE_ADAPTIVE, const.DEFAULT_ADAPTIVE_TOLERANCE))
    s.setValue(const.SETTINGS_MODE, const.MODE_FIXED_COUNT)
    s.setValue(const.SETTINGS_VALUE, 999)
    s.sync()
    check("fixed_count out of range falls back",
          dlg_mod.SettingsDialog.get_values()
          == (const.MODE_FIXED_COUNT, const.DEFAULT_SAMPLE_VALUE))
finally:
    restore_all()

passed = sum(1 for _, ok in results if ok)
total = len(results)
print("TOTAL %d PASS %d FAIL %d" % (total, passed, total - passed))
app.exitQgis()
sys.exit(0 if total > 0 and passed == total else 1)
