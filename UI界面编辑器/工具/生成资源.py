# -*- coding: utf-8 -*-
"""重新生成品牌图标（应用图标 PNG / ICO）和小箭头 PNG。

一般不需要运行；只有想改品牌色/图形时才用：
    python 工具/生成资源.py
注意：它会覆盖 资源/app_icon.png、资源/app_icon.ico、资源/assets/chevron-down.png。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# 离屏也可以画图标；不依赖窗口系统。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if Path(r"C:\Windows\Fonts").is_dir():
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")


def main() -> int:
    from PySide6.QtWidgets import QApplication
    from app import theme
    app = QApplication.instance() or QApplication([])
    theme.save_resources()
    print("已重新生成资源/app_icon.png、资源/app_icon.ico、资源/assets/chevron-down.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
