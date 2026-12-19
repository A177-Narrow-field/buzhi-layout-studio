# -*- coding: utf-8 -*-
"""配色常量、字体与原生 Qt 样式表加载。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from . import icons
from .storage import resource_path

# 给自绘控件 / 画布用的颜色常量
BG_0 = "#0b1015"
BG_1 = "#10161d"
BG_2 = "#131b25"
LINE = "#202c38"
TEXT = "#e7eeeb"
TEXT_2 = "#a9bcbd"
MUTED = "#748990"
ACCENT = "#74e2bd"
ACCENT_HOVER = "#94efd2"
ACCENT_DARK = "#1a3a32"
ACCENT_INK = "#06251c"
GOLD = "#f1c77a"
DANGER = "#ff858d"
BLUE = "#80cfff"

UI_FONT = "Microsoft YaHei UI"


def load_stylesheet() -> str:
    """读取资源/theme.qss，并把相对资源路径替换成程序目录的绝对路径。"""
    qss_path = resource_path("资源", "theme.qss")
    assets_dir = resource_path("资源").as_posix()
    text = qss_path.read_text(encoding="utf-8")
    # 注意：QSS 的 url() 用正斜杠；中文路径加引号避免被空格截断。
    import re
    return re.sub(r"url\(assets/([^)]+)\)", lambda m: f'url("{assets_dir}/assets/{m.group(1)}")', text)


def apply_theme(app: QApplication, icon_path: str | None = None) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0d1218"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0d141c"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#131c25"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor("#19232e"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#2c6659"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1b2632"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#edf4f1"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#657a84"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#61747d"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#61747d"))
    app.setPalette(palette)
    app.setStyleSheet(load_stylesheet())
    font = QFont(UI_FONT)
    font.setPixelSize(13)
    app.setFont(font)
    app.setWindowIcon(icons.brand_icon(64))
    if icon_path and Path(icon_path).exists():
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(icon_path))


def save_resources() -> None:
    """生成 QSS 用的小箭头 PNG、应用图标 PNG / ICO。由工具/生成资源.py 调用。"""
    from PIL import Image, ImageDraw
    assets = resource_path("资源", "assets")
    assets.mkdir(parents=True, exist_ok=True)
    # 下拉箭头（2x 分辨率，显示更清晰）
    for name, color in (("chevron-down.png", (154, 176, 181, 255)),):
        img = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.line([(5, 8), (12, 15), (19, 8)], fill=color, width=3, joint="curve")
        img.resize((12, 12), Image.Resampling.LANCZOS).save(assets / name)
    # 应用图标用 Qt 的矢量品牌图渲染
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    png_path = resource_path("资源", "app_icon.png")
    ico_path = resource_path("资源", "app_icon.ico")
    icons.save_brand_png(str(png_path), 256)
    image = Image.open(png_path).convert("RGBA")
    image.save(ico_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
