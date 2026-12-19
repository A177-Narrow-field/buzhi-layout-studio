# -*- coding: utf-8 -*-
"""Qt 测试共用：离屏平台、字体目录、单例 QApplication。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 逻辑 / 交互测试不需要真实显示窗口；真实平台的截图和 EXE 启动在《验证记录》单独记录。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if Path(r"C:\Windows\Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

_app = None


def get_app():
    global _app
    if _app is None:
        from PySide6.QtWidgets import QApplication
        from app import theme
        _app = QApplication.instance() or QApplication([])
        theme.apply_theme(_app)
    return _app
