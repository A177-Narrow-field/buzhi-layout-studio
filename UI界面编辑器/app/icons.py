# -*- coding: utf-8 -*-
"""原生矢量图标：用 QSvgRenderer 把线性 SVG 画成 QIcon；品牌图标另外用 QPainter 生成。"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtSvg import QSvgRenderer

_S = 'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"'

ICON_BODIES = {
    "panel": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18"/><path d="M7 6.5h.01M10 6.5h.01"/>',
    "button": '<rect x="3" y="7" width="18" height="10" rx="3"/><path d="M8 12h8"/><path d="M14 9.5 16.5 12 14 14.5"/>',
    "text": '<path d="M5 6h14M12 6v12M8.5 18h7"/>',
    "slot": '<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M4 12h16M12 4v16"/>',
    "image": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.2" cy="9.2" r="1.5"/><path d="m21 15-5-4.5L5 20"/>',
    "progress": '<rect x="3" y="8" width="18" height="8" rx="4"/><path d="M7 12h8" stroke-width="3"/>',
    "slider": '<path d="M3 12h18"/><rect x="9" y="5" width="6" height="14" rx="1.5"/>',
    "shape": '<circle cx="8" cy="8" r="4.5"/><rect x="12.5" y="12.5" width="8" height="8" rx="2"/>',
    "menu": '<path d="M5 7h14M5 12h14M5 17h9"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 16 9 5 9-5"/>',
    "grid": '<rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1.2"/><rect x="14" y="3.5" width="6.5" height="6.5" rx="1.2"/><rect x="3.5" y="14" width="6.5" height="6.5" rx="1.2"/><rect x="14" y="14" width="6.5" height="6.5" rx="1.2"/>',
    "snap": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4"/><circle cx="12" cy="12" r="3.2"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "redo": '<path d="m15 14 5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    "download": '<path d="M12 3v12M7 10l5 5 5-5"/><path d="M5 21h14"/>',
    "upload": '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M5 21h14"/>',
    "save": '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2Z"/><path d="M7 3v6h9V3"/><path d="M7 21v-7h10v7"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6Z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
    "sparkles": '<path d="m12 3 1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8L12 3Z"/><path d="m19 15 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.2 9a2.9 2.9 0 1 1 4.9 2.2c-1 .9-2.1 1.3-2.1 2.8"/><path d="M12 17.2h.01"/>',
    "play": '<path d="M7 4.5v15l12-7.5-12-7.5Z"/>',
    "eye": '<path d="M2.5 12S6 5.8 12 5.8 21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
    "eye-off": '<path d="M3 3l18 18"/><path d="M10.6 6c.5-.1.9-.2 1.4-.2 6 0 9.5 6.2 9.5 6.2a17 17 0 0 1-3.2 4"/><path d="M6.5 6.8A17 17 0 0 0 2.5 12S6 18.2 12 18.2c1.2 0 2.3-.2 3.3-.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "unlock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 7.4-2.1"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
    "duplicate": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/><path d="M14 11v6M11 14h6"/>',
    "edit": '<path d="M4 20h4L19.5 8.5a2.1 2.1 0 0 0-3-3L5 17v3Z"/><path d="m14.5 7.5 3 3"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-up": '<path d="m6 15 6-6 6 6"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m16.5 16.5 4.5 4.5"/>',
    "fit": '<path d="M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M8 21H5a2 2 0 0 1-2-2v-3M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "minus": '<path d="M5 12h14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "align-left": '<path d="M4 3v18"/><rect x="7" y="6" width="12" height="4" rx="1"/><rect x="7" y="14" width="8" height="4" rx="1"/>',
    "align-hcenter": '<path d="M12 3v18"/><rect x="4" y="6" width="16" height="4" rx="1"/><rect x="7" y="14" width="10" height="4" rx="1"/>',
    "align-right": '<path d="M20 3v18"/><rect x="5" y="6" width="12" height="4" rx="1"/><rect x="9" y="14" width="8" height="4" rx="1"/>',
    "align-top": '<path d="M3 4h18"/><rect x="6" y="7" width="4" height="12" rx="1"/><rect x="14" y="7" width="4" height="8" rx="1"/>',
    "align-vcenter": '<path d="M3 12h18"/><rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="7" width="4" height="10" rx="1"/>',
    "align-bottom": '<path d="M3 20h18"/><rect x="6" y="5" width="4" height="12" rx="1"/><rect x="14" y="9" width="4" height="8" rx="1"/>',
    "distribute-h": '<path d="M4 4v16M20 4v16"/><rect x="9" y="7" width="6" height="10" rx="1.2"/><path d="M8 12h-1M17 12h-1"/>',
    "distribute-v": '<path d="M4 4h16M4 20h16"/><rect x="7" y="9" width="10" height="6" rx="1.2"/><path d="M12 8v-1M12 17v-1"/>',
    "arrow-up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "arrow-down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "check": '<path d="m5 12 4 4 10-10"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.3h.01"/>',
    "keyboard": '<rect x="2.5" y="5.5" width="19" height="13" rx="2.5"/><path d="M6 9.5h.01M10 9.5h.01M14 9.5h.01M18 9.5h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18h1.2a2 2 0 0 0 .5-3.9 1.7 1.7 0 0 1 1.1-3.2H17a4 4 0 0 0 4-4.2A9 9 0 0 0 12 3Z"/><path d="M7.5 11.5h.01M10 7.8h.01M14.5 7.8h.01"/>',
    "settings": '<path d="M4 7h7M15 7h5M4 12h2M10 12h10M4 17h10M18 17h2"/><circle cx="13" cy="7" r="2"/><circle cx="8" cy="12" r="2"/><circle cx="16" cy="17" r="2"/>',
}


@lru_cache(maxsize=256)
def icon(name: str, color: str = "#c9d6d4", size: int = 20) -> QIcon:
    body = ICON_BODIES.get(name, ICON_BODIES["info"])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size * 2}" height="{size * 2}" viewBox="0 0 24 24" '
           f'{_S.format(color=color)}>{body}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return QIcon(pixmap)


BRAND_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 64 64">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#9df3d5"/><stop offset="1" stop-color="#39b99a"/></linearGradient></defs>
<rect width="64" height="64" rx="17" fill="#0c2028"/>
<rect x="4" y="4" width="56" height="56" rx="15" fill="url(#g)"/>
<rect x="15" y="14" width="34" height="11" rx="3.2" fill="#082720"/>
<rect x="15" y="29" width="14" height="20" rx="3.2" fill="#082720"/>
<rect x="33" y="29" width="16" height="20" rx="3.2" fill="#082720" fill-opacity=".6"/>
<circle cx="41" cy="39" r="3.2" fill="#a1f3d8"/>
</svg>'''


@lru_cache(maxsize=16)
def brand_icon(size: int = 64) -> QIcon:
    renderer = QSvgRenderer(QByteArray(BRAND_SVG.format(size=size).encode("utf-8")))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


@lru_cache(maxsize=64)
def pixel_icon(asset_id: str, size: int = 32) -> QIcon:
    """把 16×16 像素物品画成 QIcon，用于物品选择面板 / 列表缩略图。"""
    from . import pixel_art
    svg = pixel_art.asset_svg(asset_id, size * 2)
    if not svg:
        return QIcon()
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return QIcon(pixmap)


def save_brand_png(path: str, size: int = 256) -> None:
    """生成资源目录里的应用图标 PNG（打包 / 任务栏使用）。"""
    renderer = QSvgRenderer(QByteArray(BRAND_SVG.format(size=size).encode("utf-8")))
    image = QPixmap(size, size)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    image.save(path, "PNG")
