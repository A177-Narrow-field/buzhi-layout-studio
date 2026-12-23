# -*- coding: utf-8 -*-
"""QPainter 渲染引擎：画布预览、示例缩略图、模板预览、PNG / SVG 导出共用这一份绘制代码。

不用 HTML / CSS / WebView；所有图形都是 Qt 原生矢量绘制。手写 SVG 导出只额外负责
把同一份几何写成 <svg> 文本，不参与屏幕渲染。
"""
from __future__ import annotations

import base64
import copy
import hashlib
import html
import math
import re
from collections import OrderedDict
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontDatabase, QFontMetricsF, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPaintDevice, QPen, QPixmap,
                           QPolygonF, QTextLayout, QTextOption)

from . import catalog as C
from . import model as M
from . import pixel_art

FONT_FALLBACKS = {
    "sans": ["Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", "Arial"],
    "serif": ["Noto Serif SC", "Source Han Serif SC", "Songti SC", "SimSun", "STSong", "Microsoft YaHei UI"],
    "mono": ["Cascadia Mono", "Consolas", "JetBrains Mono", "Microsoft YaHei UI", "Courier New"],
}

_TOKEN_RE = re.compile(r"\s+|[A-Za-z0-9_\-\.:/]+|.", re.DOTALL)


def parse_color(value, fallback="#000000", opacity: float | None = None) -> QColor:
    """支持 #RRGGBB / #RRGGBBAA（注意不是 Qt 默认的 #AARRGGBB）。"""
    color = QColor(fallback)
    if isinstance(value, QColor):
        color = QColor(value)
    elif isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
            color = QColor(text)
        elif re.fullmatch(r"#[0-9a-fA-F]{8}", text):
            color = QColor(text[:7])
            color.setAlpha(int(text[7:9], 16))
    if opacity is not None:
        color.setAlpha(max(0, min(255, int(round(color.alpha() * opacity)))))
    return color


def _scroll_opacity(props: dict, key: str) -> float:
    """长页独立透明度的安全读取：旧稿缺省 100%，坏值/越界不会让绘制失败。"""
    try:
        value = float(props.get(key, 100) if props.get(key, 100) is not None else 100)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(value):
        return 1.0
    return max(0.0, min(100.0, value)) / 100.0


@lru_cache(maxsize=8)
def _available_families() -> frozenset:
    return frozenset(QFontDatabase.families())


@lru_cache(maxsize=16)
def font_family(role: str) -> str:
    families = _available_families()
    for name in FONT_FALLBACKS.get(role, FONT_FALLBACKS["sans"]):
        if name in families:
            return name
    return "Arial"


def make_font(size, family="sans", weight=500, italic=False, letter_spacing=0) -> QFont:
    font = QFont(font_family(family or "sans"))
    try:
        font.setPixelSize(max(1, int(round(float(size)))))
    except Exception:
        font.setPixelSize(14)
    try:
        font.setWeight(QFont.Weight(int(max(100, min(900, round(float(weight)))))))
    except Exception:
        font.setWeight(QFont.Weight.Normal)
    font.setItalic(bool(italic))
    if letter_spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(letter_spacing))
    return font


def rounded_or_cut_path(rect: QRectF, corner="round", radius=0) -> QPainterPath:
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    r = max(0.0, min(float(radius or 0), min(w, h) / 2))
    path = QPainterPath()
    if corner == "square" or r <= 0.01:
        path.addRect(rect)
        return path
    if corner == "cut":
        c = min(r, min(w, h) / 2)
        path.addPolygon(QPolygonF([
            QPointF(x + c, y), QPointF(x + w - c, y), QPointF(x + w, y + c),
            QPointF(x + w, y + h - c), QPointF(x + w - c, y + h), QPointF(x + c, y + h),
            QPointF(x, y + h - c), QPointF(x, y + c),
        ]))
        path.closeSubpath()
    else:
        path.addRoundedRect(rect, r, r, Qt.SizeMode.AbsoluteSize)
    return path


def _shape_points(shape: str):
    if shape == "triangle":
        return ((0.5, 0.04), (0.98, 0.96), (0.02, 0.96))
    if shape == "diamond":
        return ((0.5, 0.02), (0.98, 0.5), (0.5, 0.98), (0.02, 0.5))
    if shape in ("pentagon", "hexagon", "octagon"):
        count = {"pentagon": 5, "hexagon": 6, "octagon": 8}[shape]
        return tuple((0.5 + 0.48 * math.cos(math.radians(-90 + i * 360 / count)),
                      0.5 + 0.48 * math.sin(math.radians(-90 + i * 360 / count))) for i in range(count))
    if shape == "star":
        return tuple((0.5 + (0.49 if i % 2 == 0 else 0.21) * math.cos(math.radians(-90 + i * 36)),
                      0.51 + (0.49 if i % 2 == 0 else 0.21) * math.sin(math.radians(-90 + i * 36))) for i in range(10))
    if shape == "arrow":
        return ((0.02, 0.28), (0.57, 0.28), (0.57, 0.04), (0.98, 0.5), (0.57, 0.96), (0.57, 0.72), (0.02, 0.72))
    if shape == "plus":
        return ((0.35, 0.02), (0.65, 0.02), (0.65, 0.35), (0.98, 0.35), (0.98, 0.65), (0.65, 0.65),
                (0.65, 0.98), (0.35, 0.98), (0.35, 0.65), (0.02, 0.65), (0.02, 0.35), (0.35, 0.35))
    if shape == "message":
        return ((0.04, 0.04), (0.96, 0.04), (0.96, 0.74), (0.71, 0.74), (0.4, 0.97), (0.44, 0.74), (0.04, 0.74))
    return ()


def _append_heart(path: QPainterPath, rect: QRectF) -> None:
    def point(u, v):
        return QPointF(rect.x() + u * rect.width(), rect.y() + v * rect.height())
    path.moveTo(point(0.5, 0.96))
    path.cubicTo(point(0.12, 0.68), point(0.0, 0.45), point(0.06, 0.26))
    path.cubicTo(point(0.12, 0.05), point(0.37, 0.02), point(0.5, 0.23))
    path.cubicTo(point(0.63, 0.02), point(0.88, 0.05), point(0.94, 0.26))
    path.cubicTo(point(1.0, 0.45), point(0.88, 0.68), point(0.5, 0.96))
    path.closeSubpath()


def vector_shape_path(rect: QRectF, shape: str = "rect", corner: str = "square", radius: float = 0) -> QPainterPath:
    path = QPainterPath()
    if shape == "ellipse":
        path.addEllipse(rect)
        return path
    points = _shape_points(shape)
    if points:
        path.addPolygon(QPolygonF([QPointF(rect.x() + u * rect.width(), rect.y() + v * rect.height()) for u, v in points]))
        path.closeSubpath()
        return path
    if shape == "heart":
        _append_heart(path, rect)
        return path
    return rounded_or_cut_path(rect, corner, radius)


def gradient_brush(color_a: str, color_b: str, angle: float, rect: QRectF) -> QBrush:
    first = parse_color(color_a)
    if not color_b:
        return QBrush(first)
    second = parse_color(color_b)
    rad = math.radians(float(angle))
    dx, dy = math.cos(rad), math.sin(rad)
    cx, cy = rect.center().x(), rect.center().y()
    length = abs(rect.width() * dx) + abs(rect.height() * dy)
    if length < 0.01:
        return QBrush(first)
    grad = QLinearGradient(QPointF(cx - dx * length / 2, cy - dy * length / 2),
                           QPointF(cx + dx * length / 2, cy + dy * length / 2))
    grad.setColorAt(0.0, first)
    grad.setColorAt(1.0, second)
    return QBrush(grad)


@lru_cache(maxsize=32)
def pixel_image(asset_id: str) -> QImage:
    image = QImage(pixel_art.GRID, pixel_art.GRID, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    for x, y, color in pixel_art.asset_pixels(asset_id):
        image.setPixelColor(x, y, parse_color(color))
    return image


def wrap_text(text: str, metrics: QFontMetricsF, max_width: float) -> list[str]:
    """按词 / 中文字符折行，保证长文本在模块宽度里放得下。"""
    lines = []
    for paragraph in str(text).split("\n"):
        if not paragraph:
            lines.append("")
            continue
        tokens = _TOKEN_RE.findall(paragraph)
        current = ""
        for token in tokens:
            if "\n" in token:
                token = token.replace("\n", "")
            trial = current + token
            if not current or metrics.horizontalAdvance(trial) <= max_width:
                if metrics.horizontalAdvance(trial) > max_width:
                    # 单个超长词：按字符切开
                    for ch in trial:
                        if current and metrics.horizontalAdvance(current + ch) > max_width:
                            lines.append(current.rstrip())
                            current = ch
                        else:
                            current += ch
                else:
                    current = trial
            else:
                lines.append(current.rstrip())
                if token.isspace():
                    current = ""
                else:
                    current = token
                    if metrics.horizontalAdvance(current) > max_width:
                        buf = ""
                        for ch in current:
                            if buf and metrics.horizontalAdvance(buf + ch) > max_width:
                                lines.append(buf)
                                buf = ch
                            else:
                                buf += ch
                        current = buf
        lines.append(current.rstrip())
    return lines


def _draw_soft_shadow(p: QPainter, path: QPainterPath) -> None:
    """多层描边模拟柔和阴影，离线导出和屏幕预览一致。"""
    p.save()
    p.translate(0.0, 5.0)
    for i in range(5, 0, -1):
        pen = QPen(QColor(0, 0, 0, 12), i * 3.2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.strokePath(path, pen)
    p.fillPath(path, QColor(0, 0, 0, 48))
    p.restore()


def _draw_bevel(p: QPainter, rect: QRectF, corner: str, radius: float, inset: float = 2.4) -> None:
    if rect.width() <= inset * 3 or rect.height() <= inset * 3:
        return
    inner = rect.adjusted(inset, inset, -inset, -inset)
    r = max(0.0, min(float(radius or 0) - inset, min(inner.width(), inner.height()) / 2))
    if corner == "cut":
        path = rounded_or_cut_path(inner, "cut", r)
    else:
        path = rounded_or_cut_path(inner, "square" if corner == "square" else "round", r)
    pen = QPen(QColor(255, 255, 255, 34), 1.3)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.strokePath(path, pen)
    if corner == "cut":
        # 在上沿 / 左沿再补一条亮线，像游戏里的凸起槽位。
        off = max(r, 1.5)
        high = QPen(QColor(255, 255, 255, 26), 1.2)
        p.setPen(high)
        p.drawLine(QPointF(inner.left() + off, inner.top()), QPointF(inner.right() - off, inner.top()))
        p.drawLine(QPointF(inner.left(), inner.top() + off), QPointF(inner.left(), inner.bottom() - off))
        p.setPen(QPen(QColor(0, 0, 0, 58), 1.2))
        p.drawLine(QPointF(inner.left() + off, inner.bottom()), QPointF(inner.right() - off, inner.bottom()))
        p.drawLine(QPointF(inner.right(), inner.top() + off), QPointF(inner.right(), inner.bottom() - off))


def _thumb_bevel_layers(rect: QRectF, mode: str) -> list[tuple[str, QRectF]]:
    """滑块柄/滚动条滑块的凸缘色带；只叠加在主色上，不改用户选的主色。"""
    if mode == "pixel":
        return _pixel_bevel_rects(rect, "raised", 2.0)
    if mode not in ("embossed", "pill") or rect.width() <= 1 or rect.height() <= 1:
        return []
    t = max(1.0, min(2.6, rect.width() / 4.0, rect.height() / 4.0))
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    return [("#00000066", QRectF(x, y + h - t, w, t)),
            ("#00000040", QRectF(x + w - t, y, t, h)),
            ("#ffffffa6", QRectF(x, y, w, t)),
            ("#ffffff59", QRectF(x, y, t, h))]


def _paint_thumb_bevel(p: QPainter, rect: QRectF, path: QPainterPath, mode: str) -> None:
    layers = _thumb_bevel_layers(rect, mode)
    if not layers:
        return
    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    for color, band in layers:
        p.fillRect(band, parse_color(color))
    p.restore()


def _pixel_bevel_rects(rect: QRectF, mode: str, thickness: float = 2.0) -> list[tuple[str, QRectF]]:
    """原版 Minecraft 式硬边高光的四条色带（PNG 与 SVG 共用，按顺序画，后画覆盖先画）。

    raised：亮上左、暗下右（按钮/面板凸起）；recessed：暗上左、亮下右（物品槽凹入）。
    固定 2px 厚，适合 radii=0 的直角控件；带圆角时由调用方按控件路径裁切。
    """
    t = max(1.0, float(thickness))
    w, h = rect.width(), rect.height()
    if w <= t * 2 or h <= t * 2:
        return []
    x, y = rect.x(), rect.y()
    if mode == "raised":
        return [("#555555", QRectF(x + w - t, y, t, h)),
                ("#555555", QRectF(x, y + h - t, w, t)),
                ("#ffffff", QRectF(x, y, w - t, t)),
                ("#ffffff", QRectF(x, y + t, t, h - 2 * t))]
    if mode == "recessed":
        return [("#373737", QRectF(x, y, w - t, t)),
                ("#373737", QRectF(x, y + t, t, h - 2 * t)),
                ("#ffffff", QRectF(x + w - t, y, t, h)),
                ("#ffffff", QRectF(x, y + h - t, w, t))]
    return []


def _is_hard_bevel(style: dict) -> bool:
    return bool(style.get("bevel")) and style.get("bevelStyle", "soft") in ("raised", "recessed")


def _hard_border_width(style: dict) -> float:
    if not _is_hard_bevel(style):
        return 0.0
    width = max(0.0, float(style.get("borderWidth", 0) or 0))
    if width <= 0 or parse_color(style.get("border", "#00000000")).alpha() <= 0:
        return 0.0
    return width


def _hard_bevel_bands(style: dict, rect: QRectF) -> list[tuple[str, QRectF]]:
    width = _hard_border_width(style)
    inset = min(width, rect.width() / 4, rect.height() / 4)
    return _pixel_bevel_rects(rect.adjusted(inset, inset, -inset, -inset), style.get("bevelStyle"))


def _hard_border_rects(style: dict, rect: QRectF) -> list[tuple[str, QRectF]]:
    width = _hard_border_width(style)
    if width <= 0:
        return []
    width = min(width, rect.width() / 2, rect.height() / 2)
    color = style.get("border", "#000000")
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    return [(color, QRectF(x, y, w, width)), (color, QRectF(x, y + h - width, w, width)),
            (color, QRectF(x, y, width, h)), (color, QRectF(x + w - width, y, width, h))]


def _flat_outline_rects(style: dict, rect: QRectF) -> list[tuple[str, QRectF]]:
    width = max(0.0, float(style.get("borderWidth", 0) or 0))
    color = style.get("border", "#00000000")
    if width <= 0 or parse_color(color).alpha() <= 0:
        return []
    width = min(width, rect.width() / 2, rect.height() / 2)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    return [(color, QRectF(x, y, w, width)), (color, QRectF(x, y + h - width, w, width)),
            (color, QRectF(x, y, width, h)), (color, QRectF(x + w - width, y, width, h))]


def _paint_flat_outline(p: QPainter, style: dict, rect: QRectF, path: QPainterPath) -> None:
    layers = _flat_outline_rects(style, rect)
    if not layers:
        return
    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    for color, band in layers:
        p.fillRect(band, QColor(color))
    p.restore()


def _paint_hard_layers(p: QPainter, style: dict, rect: QRectF, path: QPainterPath) -> None:
    layers = _hard_bevel_bands(style, rect) + _hard_border_rects(style, rect)
    if not layers:
        return
    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    for color, band in layers:
        p.fillRect(band, QColor(color))
    p.restore()


class DocumentRenderer:
    """把 doc 画到任意 QPainter 上，或者渲染成 QImage / QPixmap。"""

    _image_cache: "OrderedDict[tuple, QImage]" = OrderedDict()

    # ------------------------------------------------------------------ 图片缓存
    @classmethod
    def decode_image(cls, src: str):
        if not src or not isinstance(src, str):
            return None
        key = (len(src), hash(src))
        cached = cls._image_cache.get(key)
        if cached is not None:
            cls._image_cache.move_to_end(key)
            return cached if not cached.isNull() else None
        image = QImage()
        try:
            if src.startswith("data:image/"):
                payload = src.split(",", 1)[1]
                raw = base64.b64decode(payload)
                image = QImage.fromData(raw)
            else:
                raw = base64.b64decode(src)
                image = QImage.fromData(raw)
        except Exception:
            image = QImage()
        if image.isNull():
            return None
        cls._image_cache[key] = image
        while len(cls._image_cache) > 16:
            cls._image_cache.popitem(last=False)
        return image

    # ------------------------------------------------------------------ 底层绘制
    @classmethod
    def _surface(cls, p: QPainter, style: dict, rect: QRectF, path: QPainterPath, *,
                 gradient=True, shadow=True, bevel=False, border=True,
                 fill_key="fill", fill2_key="fill2", border_key="border", width_key="borderWidth") -> None:
        if shadow and style.get("shadow"):
            _draw_soft_shadow(p, path)
        fill_a = style.get(fill_key, "#1a2434")
        fill_b = style.get(fill2_key, "") if gradient else ""
        brush = gradient_brush(fill_a, fill_b, style.get("gradientAngle", 180), rect)
        if brush.style() != Qt.BrushStyle.NoBrush:
            p.fillPath(path, brush)
        hard = bool(bevel and _is_hard_bevel(style))
        if bevel and style.get("bevel"):
            if hard:
                _paint_hard_layers(p, style, rect, path)
            else:
                _draw_bevel(p, rect, style.get("corner", "round"), style.get("radius", 0))
        width = float(style.get(width_key, 1) or 0)
        border_color = style.get(border_key, "#00000000")
        if border and width > 0 and not hard:
            color = parse_color(border_color)
            if color.alpha() > 0:
                pen = QPen(color, width)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin if style.get("corner") in ("cut", "square") else Qt.PenJoinStyle.RoundJoin)
                p.strokePath(path, pen)

    @staticmethod
    def _text_flags(align_h="left", align_v="top", wrap=False) -> int:
        flags = 0
        flags |= {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight}.get(align_h, Qt.AlignmentFlag.AlignLeft)
        flags |= {"top": Qt.AlignmentFlag.AlignTop, "middle": Qt.AlignmentFlag.AlignVCenter, "bottom": Qt.AlignmentFlag.AlignBottom}.get(align_v, Qt.AlignmentFlag.AlignTop)
        if wrap:
            flags |= Qt.TextFlag.TextWordWrap
        return int(flags)

    # ------------------------------------------------------------------ 背景
    @classmethod
    def paint_background(cls, p: QPainter, doc: dict) -> None:
        screen = doc["screen"]
        bg = screen["background"]
        w, h = float(screen["width"]), float(screen["height"])
        rect = QRectF(0, 0, w, h)
        kind = bg.get("type", "gradient")
        if kind == "gradient":
            p.fillRect(rect, gradient_brush(bg.get("from", "#000000"), bg.get("to", ""), bg.get("angle", 90), rect))
        elif kind == "solid":
            p.fillRect(rect, parse_color(bg.get("from", "#000000")))
        # v1.3.0：transparent 只表示不铺底色；自定义背景图片仍可画在透明底色上，透明/半透明区域保留。
        image = cls.decode_image(bg.get("image", ""))
        if image is not None and not image.isNull():
            p.save()
            p.setOpacity(max(0.0, min(1.0, float(bg.get("imageOpacity", 100)) / 100.0)))
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            iw, ih = image.width(), image.height()
            fit = bg.get("imageFit", "cover")
            if fit == "stretch":
                # 非等比拉伸到整张画布；透明区域仍为透明。
                p.drawImage(rect, image)
            else:
                # cover=等比最大缩放、居中裁切（旧版默认）；contain=等比最小缩放、居中留空。
                scale = min(w / iw, h / ih) if fit == "contain" else max(w / iw, h / ih)
                dw, dh = iw * scale, ih * scale
                p.drawImage(QRectF((w - dw) / 2, (h - dh) / 2, dw, dh), image)
            p.restore()

    # ------------------------------------------------------------------ 单节点
    @classmethod
    def paint_node(cls, p: QPainter, node: dict, children: list[dict] | None = None) -> None:
        p.save()
        opacity = float(node["style"].get("opacity", 100)) / 100.0
        if opacity < 0.999:
            p.setOpacity(max(0.0, min(1.0, p.opacity() * opacity)))
        f = node["frame"]
        p.translate(float(f["x"]), float(f["y"]))
        rect = QRectF(0, 0, float(f["width"]), float(f["height"]))
        angle = float(node.get("rotation", 0) or 0)
        if angle:
            p.translate(rect.center())
            p.rotate(angle)
            p.translate(-rect.center())
        handlers = {
            "panel": cls._paint_panel, "button": cls._paint_button, "label": cls._paint_label,
            "slot": cls._paint_slot, "image": cls._paint_image, "progress": cls._paint_progress,
            "slider": cls._paint_slider, "shape": cls._paint_shape, "scroll": cls._paint_scroll,
        }
        handler = handlers.get(node["type"])
        if handler:
            p.save()
            if node["type"] == "scroll":
                handler(p, node, rect, children or [])
            else:
                handler(p, node, rect)
            p.restore()
        p.restore()

    @classmethod
    def _paint_panel(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        path = rounded_or_cut_path(rect, style.get("corner", "round"), style.get("radius", 0))
        cls._surface(p, style, rect, path, gradient=True, shadow=True, bevel=True)
        if not props.get("showHeader", True):
            return
        title = str(props.get("title", "") or "")
        subtitle = str(props.get("subtitle", "") or "")
        icon = str(props.get("icon", "") or "")
        if not (title or subtitle):
            return
        pad = max(0.0, min(float(style.get("padding", 22)), min(rect.width(), rect.height()) / 2 - 2))
        inner_w = max(0.0, rect.width() - pad * 2)
        if inner_w <= 2:
            return
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        align_center = props.get("align", "left") == "center"
        flags_h = Qt.AlignmentFlag.AlignHCenter if align_center else Qt.AlignmentFlag.AlignLeft
        title_size = float(props.get("titleSize", 20))
        title_font = make_font(title_size, props.get("fontFamily", "sans"), props.get("fontWeight", 700))
        title_h = title_size * 1.35
        if title:
            p.setFont(title_font)
            p.setPen(parse_color(props.get("titleColor", "#f1f5f2")))
            shown = (icon + "  " + title) if icon else title
            tx = pad + float(props.get("titleOffsetX", 0) or 0)
            ty = pad + float(props.get("titleOffsetY", 0) or 0)
            p.drawText(QRectF(tx, ty, inner_w, title_h + 1), int(flags_h | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextSingleLine), shown)
        cursor_y = pad + (title_h if title else 0)
        sub_size = float(props.get("subtitleSize", 12))
        if subtitle:
            cursor_y += 3 if title else 0
            sub_font = make_font(sub_size, props.get("fontFamily", "sans"), 400, letter_spacing=0.4)
            sub_h = sub_size * 1.45
            p.setFont(sub_font)
            p.setPen(parse_color(props.get("subtitleColor", "#95a7b7")))
            sx = pad + float(props.get("subtitleOffsetX", 0) or 0)
            sy = cursor_y + float(props.get("subtitleOffsetY", 0) or 0)
            p.drawText(QRectF(sx, sy, inner_w, sub_h + 2), int(flags_h | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextSingleLine), subtitle)
            cursor_y += sub_h
        if props.get("divider", False):
            line_y = min(rect.height() - 4, cursor_y + 11)
            pen = QPen(parse_color(props.get("dividerColor", "#34465b")), 1.0)
            p.setPen(pen)
            p.drawLine(QPointF(pad, line_y), QPointF(rect.width() - pad, line_y))
        p.restore()

    @classmethod
    def _paint_button(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        path = rounded_or_cut_path(rect, style.get("corner", "round"), style.get("radius", 0))
        cls._surface(p, style, rect, path, gradient=True, shadow=True, bevel=True)
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        fs = float(props.get("fontSize", 15))
        font = make_font(fs, props.get("fontFamily", "sans"),
                         props.get("fontWeight", 600), letter_spacing=props.get("letterSpacing", 0))
        p.setFont(font)
        text_color = parse_color(props.get("textColor", "#f1f6f3"))
        p.setPen(text_color)
        metrics = QFontMetricsF(font)
        label = str(props.get("label", "") or "")
        icon = str(props.get("icon", "") or "")
        gap = 8.0 if icon and label else 0.0
        icon_w = metrics.horizontalAdvance(icon) if icon else 0.0
        text_w = metrics.horizontalAdvance(label) if label else 0.0
        total = icon_w + gap + text_w
        hotkey = str(props.get("hotkey", "") or "").strip()
        hint_rect = None
        available = rect.width()
        if hotkey:
            # v1.1.0 键帽：只画按键提示（外观标注），不执行热键。文字在左侧剩余区域内居中，避免与键帽叠字。
            hint_size = max(9.0, fs * 0.72)
            hint_font = make_font(hint_size, "mono", 600)
            hint_metrics = QFontMetricsF(hint_font)
            hint_w = min(max(hint_metrics.horizontalAdvance(hotkey) + 12, 20.0), max(18.0, rect.width() * 0.36))
            hint_h = min(max(hint_size * 1.45, 18.0), max(12.0, rect.height() - 8))
            hint_rect = QRectF(rect.right() - 8 - hint_w, rect.center().y() - hint_h / 2, hint_w, hint_h)
            available = max(1.0, rect.width() - hint_w - 18.0)
        if props.get("align", "center") == "left":
            start = 18.0
        else:
            start = max(0.0, (available - total) / 2)
        start += float(props.get("textOffsetX", 0) or 0)
        baseline = rect.center().y() + (metrics.ascent() - metrics.descent()) / 2 + float(props.get("textOffsetY", 0) or 0)
        p.save()
        if hotkey:
            p.setClipRect(QRectF(rect.left(), rect.top(), available, rect.height()), Qt.ClipOperation.IntersectClip)
        if icon:
            p.drawText(QPointF(start, baseline), icon)
        if label:
            p.drawText(QPointF(start + icon_w + gap, baseline), label)
        p.restore()
        if hint_rect is not None:
            key_pen = QColor(text_color)
            key_pen.setAlpha(170)
            key_text = QColor(text_color)
            key_text.setAlpha(235)
            p.setPen(QPen(key_pen, 1.0))
            p.setBrush(QColor(0, 0, 0, 42))
            key_radius = min(5.0, hint_rect.height() * 0.24)
            p.drawRoundedRect(hint_rect, key_radius, key_radius)
            p.setFont(hint_font)
            p.setPen(key_text)
            p.drawText(hint_rect, int(Qt.AlignmentFlag.AlignCenter), hotkey)
        p.restore()

    @classmethod
    def _paint_label(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        props = node["props"]
        text = str(props.get("text", "") or "")
        if not text:
            return
        font = make_font(props.get("fontSize", 16), props.get("fontFamily", "sans"),
                         props.get("fontWeight", 500), bool(props.get("italic", False)),
                         float(props.get("letterSpacing", 0) or 0))
        metrics = QFontMetricsF(font)
        line_h = float(props.get("lineHeight", 1.4) or 1.4) * float(props.get("fontSize", 16))
        lines = wrap_text(text, metrics, max(1.0, rect.width()))
        ascent, descent = metrics.ascent(), metrics.descent()
        block_h = ascent + descent + max(0, len(lines) - 1) * line_h
        valign = props.get("valign", "top")
        if valign == "middle":
            top = rect.top() + (rect.height() - block_h) / 2
        elif valign == "bottom":
            top = rect.bottom() - block_h
        else:
            top = rect.top()
        align = props.get("align", "left")
        p.save()
        p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        p.setFont(font)
        p.setPen(parse_color(props.get("color", "#edf2ef")))
        for i, line in enumerate(lines):
            if not line:
                continue
            width = metrics.horizontalAdvance(line)
            if align == "center":
                x = rect.left() + (rect.width() - width) / 2
            elif align == "right":
                x = rect.right() - width
            else:
                x = rect.left()
            p.drawText(QPointF(x, top + ascent + i * line_h), line)
        p.restore()

    @classmethod
    def _paint_slot(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        """v1.4.0：可选 slotGrid 拉伸成多格；每个格子画同样的槽位/图标，保持原始像素比例。"""
        grid = C.normalise_slot_grid(node.get("props", {}).get("slotGrid"))
        if grid:
            cells = C.slot_grid_rects(rect.width(), rect.height(), grid)
            if len(cells) > 1:
                for cx, cy, cw, ch in cells:
                    p.save()
                    cls._paint_slot_cell(p, node, QRectF(rect.x() + cx, rect.y() + cy, cw, ch))
                    p.restore()
                return
        cls._paint_slot_cell(p, node, rect)

    @classmethod
    def _paint_slot_cell(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        path = rounded_or_cut_path(rect, style.get("corner", "round"), style.get("radius", 0))
        cls._surface(p, style, rect, path, gradient=False, shadow=False, bevel=True)
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        asset_id = props.get("assetId", "")
        if asset_id in pixel_art.ASSETS:
            # 原版凹槽通常 18×18、16×16 图标几乎填满，只留 1px 内边距；普通风格的槽位仍用宽松留白。
            fill_factor = 0.86 if style.get("bevelStyle") == "recessed" else 0.68
            size = min(rect.width(), rect.height()) * fill_factor
            # 必须带上当前格子的绝对左上偏移：格阵的第2格起 rect.x/y 不再是0，
            # 若仍用局部坐标会把所有图标都画向第一格并被本格裁剪，只留下第一个图标。
            target = QRectF(rect.left() + (rect.width() - size) / 2,
                            rect.top() + (rect.height() - size) / 2, size, size)
            p.save()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            p.drawImage(target, pixel_image(asset_id))
            p.restore()
        elif props.get("glyph"):
            glyph_size = float(props.get("glyphSize", 0) or 0) or min(rect.width(), rect.height()) * 0.5
            font = make_font(glyph_size, "sans", 600)
            p.setFont(font)
            p.setPen(parse_color(props.get("glyphColor", "#d6e2ec")))
            glyph_rect = rect.translated(float(props.get("glyphOffsetX", 0) or 0), float(props.get("glyphOffsetY", 0) or 0))
            p.drawText(glyph_rect, int(Qt.AlignmentFlag.AlignCenter), str(props["glyph"]))
        count = props.get("count")
        if count is not None:
            try:
                number = int(count)
            except (TypeError, ValueError):
                number = 0
            if number > 1:
                compact = style.get("bevelStyle") == "recessed"
                count_size = float(props.get("countSize", 0) or 0) or max(8.0 if compact else 11.0, min(rect.width(), rect.height()) * 0.4 if compact else min(rect.width(), rect.height()) * 0.28)
                font = make_font(count_size, "sans", 700)
                metrics = QFontMetricsF(font)
                text = str(number)
                x = rect.right() - (2 if compact else 4) - metrics.horizontalAdvance(text) + float(props.get("countOffsetX", 0) or 0)
                baseline = rect.bottom() - (2 if compact else 3) - metrics.descent() + float(props.get("countOffsetY", 0) or 0)
                p.setFont(font)
                p.setPen(QColor("#0b1017"))
                for dx, dy in ((-1.4, 0), (1.4, 0), (0, -1.4), (0, 1.4), (-1, -1), (1, 1), (-1, 1), (1, -1)):
                    p.drawText(QPointF(x + dx, baseline + dy), text)
                p.setPen(QColor("#f7f4e8"))
                p.drawText(QPointF(x, baseline), text)
        p.restore()

    @classmethod
    def _image_target(cls, image: QImage, rect: QRectF, fit: str) -> QRectF:
        iw, ih = image.width(), image.height()
        if iw <= 0 or ih <= 0:
            return rect
        if fit == "fill":
            return rect
        if fit == "cover":
            scale = max(rect.width() / iw, rect.height() / ih)
        else:
            scale = min(rect.width() / iw, rect.height() / ih)
        dw, dh = iw * scale, ih * scale
        return QRectF(rect.left() + (rect.width() - dw) / 2, rect.top() + (rect.height() - dh) / 2, dw, dh)

    @classmethod
    def _paint_image(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        path = vector_shape_path(rect, props.get("shape", "rect"), style.get("corner", "square"), style.get("radius", 0))
        cls._surface(p, style, rect, path, gradient=False, shadow=True, bevel=False)
        image = cls.decode_image(props.get("src", ""))
        if image is not None and not image.isNull():
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            if props.get("fit", "contain") == "fill":
                target = rect
            elif props.get("fit", "contain") == "cover":
                target = cls._image_target(image, rect, "cover")
            else:
                target = cls._image_target(image, rect, "contain")
            p.drawImage(target, image)
            p.restore()
        else:
            # 空图片占位：再画一次描边，中间是简洁的图片图标和提示。
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            color = QColor("#526a80")
            pen = QPen(color, 2.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            small = min(rect.width(), rect.height()) * 0.32
            small = max(16.0, min(48.0, small))
            box = QRectF(rect.center().x() - small / 2, rect.center().y() - small / 2 - 7, small, small * 0.74)
            p.drawRoundedRect(box, 4, 4)
            p.drawEllipse(QPointF(box.left() + box.width() * 0.28, box.top() + box.height() * 0.3), small * 0.055, small * 0.055)
            p.drawPolyline(QPolygonF([QPointF(box.left() + box.width() * 0.12, box.bottom() - box.height() * 0.12),
                                      QPointF(box.left() + box.width() * 0.43, box.top() + box.height() * 0.48),
                                      QPointF(box.left() + box.width() * 0.63, box.bottom() - box.height() * 0.28),
                                      QPointF(box.left() + box.width() * 0.78, box.top() + box.height() * 0.52),
                                      QPointF(box.right() - box.width() * 0.08, box.bottom() - box.height() * 0.12)]))
            text_font = make_font(max(11.0, min(14.0, rect.height() * 0.11)), "sans", 500)
            p.setFont(text_font)
            p.setPen(QColor("#6e879c"))
            p.drawText(QRectF(rect.left() + 6, box.bottom() + 8, rect.width() - 12, max(20, small * 0.45)),
                       int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextSingleLine), "未选择图片")
            p.restore()

    @classmethod
    def _paint_progress(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        label = str(props.get("label", "") or "")
        show_label = bool(props.get("showLabel", True)) and bool(label)
        show_value = bool(props.get("showValue", True))
        has_header = show_label or show_value
        label_size = float(props.get("labelSize", 12))
        header_h = label_size * 1.25 + 7 if has_header else 0
        if has_header:
            p.save()
            font = make_font(label_size, "sans", 600)
            p.setFont(font)
            p.setPen(parse_color(props.get("labelColor", "#d8e4e6")))
            header_rect = QRectF(0, 0, rect.width(), label_size * 1.4)
            label_rect = header_rect.translated(float(props.get("labelOffsetX", 0) or 0), float(props.get("labelOffsetY", 0) or 0))
            value_rect = header_rect.translated(float(props.get("valueOffsetX", 0) or 0), float(props.get("valueOffsetY", 0) or 0))
            if show_label:
                p.drawText(label_rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), label)
            if show_value:
                value = props.get("value", 0)
                try:
                    value_text = (str(int(value)) if float(value).is_integer() else f"{float(value):.1f}") + str(props.get("suffix", "%"))
                except Exception:
                    value_text = str(value)
                p.drawText(value_rect, int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop), value_text)
            p.restore()
        bar_h = max(1.0, rect.height() - header_h)
        bar = QRectF(0, header_h, rect.width(), bar_h)
        path = rounded_or_cut_path(bar, style.get("corner", "round"), style.get("radius", 0))
        p.fillPath(path, QBrush(parse_color(style.get("track", "#0c131e"))))
        try:
            fraction = max(0.0, min(1.0, float(props.get("value", 0)) / 100.0))
        except (TypeError, ValueError):
            fraction = 0.0
        if fraction > 0:
            p.save()
            p.setClipPath(path, Qt.ClipOperation.IntersectClip)
            fill_rect = QRectF(bar.left(), bar.top(), bar.width() * fraction, bar.height())
            p.fillRect(fill_rect, gradient_brush(style.get("fill", "#70e2bf"), style.get("fill2", ""),
                                                 style.get("gradientAngle", 90), bar))
            p.restore()
        hard = _is_hard_bevel(style)
        if hard:
            _paint_hard_layers(p, style, bar, path)
        else:
            border_w = float(style.get("borderWidth", 0) or 0)
            if border_w > 0:
                color = parse_color(style.get("border", "#33485d"))
                if color.alpha() > 0:
                    pen = QPen(color, border_w)
                    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin if style.get("corner") in ("cut", "square") else Qt.PenJoinStyle.RoundJoin)
                    p.strokePath(path, pen)

    @classmethod
    def _paint_slider(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        label = str(props.get("label", "") or "")
        show_label = bool(props.get("showLabel", True)) and bool(label)
        show_value = bool(props.get("showValue", True))
        value_text = ""
        if show_value:
            value = props.get("value", 0)
            try:
                value_text = (str(int(value)) if float(value).is_integer() else f"{float(value):.1f}") + str(props.get("suffix", "%"))
            except Exception:
                value_text = str(value)
        text = (label + ("：" + value_text if show_value else "")) if show_label else value_text
        label_size = float(props.get("labelSize", 14))
        header_h = label_size * 1.25 + 7 if text else 0.0
        if header_h > rect.height() * 0.58:
            label_size *= rect.height() * 0.58 / header_h
            header_h = label_size * 1.25 + 7
        bar = QRectF(rect.x(), rect.y() + header_h, rect.width(), max(1.0, rect.height() - header_h))
        path = vector_shape_path(bar, "rect", style.get("corner", "square"), style.get("radius", 0))
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        p.fillPath(path, QBrush(parse_color(style.get("track", "#0c131e"))))
        try:
            fraction = max(0.0, min(1.0, float(props.get("value", 0)) / 100.0))
        except (TypeError, ValueError):
            fraction = 0.0
        if fraction > 0:
            p.fillRect(QRectF(bar.x(), bar.y(), bar.width() * fraction, bar.height()),
                       gradient_brush(style.get("fill", "#70e2bf"), style.get("fill2", ""), style.get("gradientAngle", 90), bar))
        p.restore()
        _paint_flat_outline(p, style, bar, path)
        knob_w = min(bar.width(), 12.0)
        knob_rect = QRectF(bar.x() + fraction * max(0.0, bar.width() - knob_w), bar.y(), knob_w, bar.height())
        knob_color = style.get("knob", "#a7ead6")
        knob_style = dict(style, fill=knob_color, fill2="", border=style.get("border", "#33485d"),
                          borderWidth=style.get("borderWidth", 1), bevel=False, bevelStyle="soft", shadow=False,
                          radius=0, corner="square")
        mode = style.get("knobStyle", "embossed")
        knob_visible = parse_color(knob_color).alpha() > 0
        if mode == "pill" and knob_visible:
            knob_style.update(fill2=C.mix_hex(knob_color, "#000000", 0.38), gradientAngle=90,
                              bevel=True, corner="round", radius=min(knob_w, knob_rect.height()) / 2)
            knob_path = rounded_or_cut_path(knob_rect, "round", knob_style["radius"])
            cls._surface(p, knob_style, knob_rect, knob_path, gradient=True, shadow=False, bevel=True, border=True)
        else:
            if mode in ("embossed", "pill"):
                knob_style.update(corner=style.get("corner", "square") if mode == "embossed" else "round",
                                  radius=min(float(style.get("radius", 0) or 0), min(knob_w, knob_rect.height()) / 2) if mode == "embossed" else min(knob_w, knob_rect.height()) / 2)
            knob_path = rounded_or_cut_path(knob_rect, knob_style["corner"], knob_style["radius"])
            if knob_visible:
                p.fillPath(knob_path, QBrush(parse_color(knob_color)))
                if mode != "flat":
                    _paint_thumb_bevel(p, knob_rect, knob_path, mode)
            _paint_flat_outline(p, knob_style, knob_rect, knob_path)
        if text:
            p.save()
            p.setFont(make_font(label_size, props.get("fontFamily", "sans"), props.get("fontWeight", 600)))
            p.setPen(parse_color(props.get("labelColor", "#eaf7f3")))
            p.drawText(QRectF(rect.x() + float(props.get("labelOffsetX", 0) or 0),
                              rect.y() + float(props.get("labelOffsetY", 0) or 0), rect.width(), header_h),
                       int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine), text)
            p.restore()

    @staticmethod
    def scroll_metrics(props: dict, rect: QRectF, children: list[dict] | None = None) -> dict:
        """长页内容与滚动条的唯一布局来源；PNG、SVG、画布滚轮、内嵌模块都用同一份度量。

        v1.6.4：滚动条可放左侧/右侧并支持 X/Y 微调；children 是挂在当前长页下的普通模块，
        它们的 frame 使用「正文内容坐标」：X 从正文视口左边起、Y 从滚动到顶部时的视口上边起。
        """
        w, h = max(1.0, rect.width()), max(1.0, rect.height())
        pad = max(0.0, min(float(props.get("contentPadding", 16) or 0), min(w, h) / 2 - 1))
        title, subtitle = str(props.get("title", "") or ""), str(props.get("subtitle", "") or "")
        ts, ss = float(props.get("titleSize", 18) or 18), float(props.get("subtitleSize", 12) or 12)
        title_h = ts * 1.35 if title else 0.0
        subtitle_h = ss * 1.45 if subtitle else 0.0
        header_content_h = title_h + (3.0 if title and subtitle else 0.0) + subtitle_h
        header_gap = (12.0 if props.get("divider") else 9.0) if header_content_h else 0.0
        body_top = pad + header_content_h + header_gap
        body_h = max(1.0, h - pad - body_top)
        show_bar = bool(props.get("showScrollbar", True))
        gap = max(0.0, float(props.get("scrollbarGap", 8) or 0))
        bar_w = max(2.0, float(props.get("scrollbarWidth", 8) or 8))
        if show_bar:
            bar_w = max(2.0, min(bar_w, max(2.0, w - pad * 2 - gap - 12.0)))
        side = props.get("scrollbarSide", "right") if props.get("scrollbarSide", "right") in ("left", "right") else "right"
        track = QRectF()
        track_x = 0.0
        if show_bar:
            offset_x = float(props.get("scrollbarOffsetX", 0) or 0)
            offset_y = float(props.get("scrollbarOffsetY", 0) or 0)
            base_x = (pad + offset_x) if side == "left" else (w - pad - bar_w + offset_x)
            track_x = max(0.0, min(w - bar_w, base_x))
            # Y 调整的是轨道顶部：向下移动时保留下沿并缩短轨道；向上可延伸到长页顶边内。
            track_top = max(0.0, min(h - 1.0, pad + offset_y))
            track_bottom = max(track_top + 1.0, h - pad)
            track = QRectF(rect.x() + track_x, rect.y() + track_top, bar_w, track_bottom - track_top)
        # v1.6.6：文字列按滚动条实际水平位置避让；v1.6.9 把同一公式提取到 model，
        # 让内嵌模块的左右移动边界也使用与渲染完全相同的正文净宽，避免两处漂移。
        body_x, body_w = M.scroll_text_column(props, w, h)
        body = QRectF(rect.x() + body_x, rect.y() + body_top, body_w, body_h)
        fs = max(1.0, float(props.get("fontSize", 14) or 14))
        font = make_font(fs, props.get("fontFamily", "sans"), props.get("fontWeight", 500),
                         letter_spacing=float(props.get("letterSpacing", 0) or 0))
        metrics = QFontMetricsF(font)
        line_h = fs * max(0.6, float(props.get("lineHeight", 1.5) or 1.5))
        item_gap = max(0.0, float(props.get("itemGap", 8) or 0))
        rows = []
        top = 0.0
        for raw in str(props.get("content", "") or "").splitlines():
            if not raw.strip():
                rows.append({"top": top, "lines": [], "height": line_h * 0.55})
                top += line_h * 0.55 + item_gap
                continue
            lines = wrap_text(raw, metrics, max(1.0, body_w))
            row_h = max(line_h, len(lines) * line_h)
            rows.append({"top": top, "lines": lines, "height": row_h})
            top += row_h + item_gap
        text_h = max(0.0, top - item_gap) if rows else 0.0
        # 内嵌模块可以独立撑长页面；隐藏模块不参与滚动范围。旋转按外接盒下沿计入。
        child_bottom = 0.0
        for child in children or []:
            if not child.get("visible", True):
                continue
            f = child["frame"]
            cw, ch = float(f["width"]), float(f["height"])
            rad = math.radians(float(child.get("rotation", 0) or 0))
            half_ext_y = abs(cw / 2.0 * math.sin(rad)) + abs(ch / 2.0 * math.cos(rad))
            child_bottom = max(child_bottom, float(f["y"]) + ch / 2.0 + half_ext_y)
        content_h = max(text_h, child_bottom)
        auto_max = max(0.0, content_h - body_h)

        def _scroll_number(key):
            try:
                value = max(0.0, float(props.get(key, 0) or 0))
            except (TypeError, ValueError):
                return 0.0
            return value if math.isfinite(value) else 0.0

        stored_offset = _scroll_number("scrollY")
        # 拖动底部的内嵌模块向上/缩短时，自动内容高度会瞬间缩小。只动画布拖拽时由
        # CanvasView 记下 scrollHold（原滚动位置），在滚回真实内容底部之前保留这块
        # 底部空间，模块才能跟住指针且松手不弹回。普通隐藏/删除内容仍立即收缩范围。
        hold = _scroll_number("scrollHold")
        max_scroll = max(auto_max, hold) if stored_offset > auto_max else auto_max
        offset = max(0.0, min(max_scroll, stored_offset))
        total_h = max_scroll + body_h if max_scroll > auto_max else content_h
        radius = min(max(0.0, float(props.get("scrollbarRadius", 4) or 0)), bar_w / 2, track.height() / 2) if show_bar else 0.0
        thumb = QRectF()
        if show_bar:
            minimum = max(1.0, min(track.height(), float(props.get("scrollbarMinThumb", 24) or 24)))
            auto_h = track.height() if total_h <= body_h or total_h <= 0 else track.height() * (body_h / total_h)
            auto_h = max(minimum, min(track.height(), auto_h))
            fixed = max(0.0, float(props.get("scrollbarThumbHeight", 0) or 0))
            thumb_h = max(1.0, min(track.height(), fixed if fixed > 0 else auto_h))
            position = offset / max_scroll if max_scroll > 0 else 0.0
            thumb = QRectF(track.x(), track.y() + (track.height() - thumb_h) * position, track.width(), thumb_h)
        return {
            "rect": rect, "pad": pad, "title": title, "subtitle": subtitle, "title_h": title_h, "subtitle_h": subtitle_h,
            "header_content_h": header_content_h, "header_gap": header_gap, "body": body, "font": font, "ascent": metrics.ascent(),
            "line_h": line_h, "rows": rows, "text_h": text_h, "child_bottom": child_bottom,
            "total_h": total_h, "max_scroll": max_scroll, "auto_max_scroll": auto_max, "offset": offset,
            "show_bar": show_bar, "track": track, "thumb": thumb, "bar_radius": radius, "side": side,
        }

    @classmethod
    def _paint_scroll(cls, p: QPainter, node: dict, rect: QRectF, children: list[dict] | None = None) -> None:
        style, props = node["style"], node["props"]
        path = rounded_or_cut_path(rect, style.get("corner", "round"), style.get("radius", 0))
        # 背景（底色/渐变/边框/投影）与内容的透明度分开乘；style.opacity 仍是最外层的整体透明度。
        base_opacity = p.opacity()
        background_opacity = _scroll_opacity(props, "backgroundOpacity")
        if background_opacity < 0.999:
            p.setOpacity(base_opacity * background_opacity)
        cls._surface(p, style, rect, path, gradient=True, shadow=True, bevel=True)
        p.setOpacity(base_opacity)
        m = cls.scroll_metrics(props, rect, children or [])
        p.save()
        p.setClipPath(path, Qt.ClipOperation.IntersectClip)
        # 标题、副标题、分隔线、正文与内嵌模块属于内容；滚动条保持清楚可辨，不跟着正文变淡。
        content_opacity = _scroll_opacity(props, "contentOpacity")
        if content_opacity < 0.999:
            p.setOpacity(base_opacity * content_opacity)
        bottom_line = m["body"].top() - m["header_gap"]
        body = m["body"]
        column_left, column_width = body.left(), body.width()
        if m["title"]:
            p.setFont(make_font(float(props.get("titleSize", 18) or 18), props.get("fontFamily", "sans"), props.get("fontWeight", 700)))
            p.setPen(parse_color(props.get("titleColor", "#f1f5f2")))
            p.drawText(QRectF(column_left, rect.y() + m["pad"], column_width, m["title_h"] + 1),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextSingleLine), m["title"])
        if m["subtitle"]:
            sy = rect.y() + m["pad"] + m["title_h"] + (3.0 if m["title"] else 0.0)
            p.setFont(make_font(float(props.get("subtitleSize", 12) or 12), props.get("fontFamily", "sans"), 400, letter_spacing=0.4))
            p.setPen(parse_color(props.get("subtitleColor", "#8fa8b5")))
            p.drawText(QRectF(column_left, sy, column_width, m["subtitle_h"] + 2),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextSingleLine), m["subtitle"])
        if props.get("divider") and m["header_content_h"]:
            p.setPen(QPen(parse_color(props.get("dividerColor", "#2c4656")), 1.0))
            ly = rect.y() + m["pad"] + m["header_content_h"] + 4.0
            p.drawLine(QPointF(column_left, ly), QPointF(column_left + column_width, ly))
        p.save()
        p.setClipRect(body, Qt.ClipOperation.IntersectClip)
        p.setFont(m["font"])
        p.setPen(parse_color(props.get("textColor", "#dce9ee")))
        for row in m["rows"]:
            row_top = body.top() + row["top"] - m["offset"]
            if row_top + row["height"] < body.top() or row_top > body.bottom():
                continue
            for i, line in enumerate(row["lines"]):
                if line:
                    p.drawText(QPointF(body.left(), row_top + m["ascent"] + i * m["line_h"]), line)
        p.restore()
        # 内嵌模块作为页面的上层内容一起滚动；裁切到正文视口，标题/副标题固定不动。
        if children:
            p.save()
            p.setClipRect(body, Qt.ClipOperation.IntersectClip)
            p.translate(body.left(), body.top() - m["offset"])
            for child in children:
                if child.get("visible", True):
                    cls.paint_node(p, child)
            p.restore()
        p.setOpacity(base_opacity)
        if m["show_bar"]:
            track_path = rounded_or_cut_path(m["track"], "round", m["bar_radius"])
            p.fillPath(track_path, QBrush(parse_color(props.get("scrollbarTrack", "#09121a"))))
            bw = float(props.get("scrollbarBorderWidth", 0) or 0)
            bc = parse_color(props.get("scrollbarBorder", "#00000000"))
            if bw > 0 and bc.alpha() > 0:
                pen = QPen(bc, bw)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin if m["bar_radius"] <= 0 else Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(track_path)
            part = m["thumb"]
            thumb_color = props.get("scrollbarThumb", "#53c6a9")
            mode = props.get("scrollbarThumbStyle", "embossed")
            thumb_visible = parse_color(thumb_color).alpha() > 0
            if mode == "pill" and thumb_visible:
                radius = min(part.width(), part.height()) / 2
                thumb_style = {"fill": thumb_color, "fill2": C.mix_hex(thumb_color, "#000000", 0.38),
                               "gradientAngle": 90, "border": props.get("scrollbarBorder", "#00000000"),
                               "borderWidth": props.get("scrollbarBorderWidth", 0), "corner": "round",
                               "radius": radius, "bevel": True, "bevelStyle": "soft", "shadow": False}
                part_path = rounded_or_cut_path(part, "round", radius)
                cls._surface(p, thumb_style, part, part_path, gradient=True, shadow=False, bevel=True, border=True)
            else:
                radius = 0.0 if mode == "pixel" else (min(part.width(), part.height()) / 2 if mode == "pill" else m["bar_radius"])
                part_path = rounded_or_cut_path(part, "square" if mode == "pixel" else "round", radius)
                if thumb_visible:
                    p.fillPath(part_path, QBrush(parse_color(thumb_color)))
                    if mode != "flat":
                        _paint_thumb_bevel(p, part, part_path, mode)
                if bw > 0 and bc.alpha() > 0:
                    p.setPen(QPen(bc, bw))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawPath(part_path)
        p.restore()

    @classmethod
    def _paint_shape(cls, p: QPainter, node: dict, rect: QRectF) -> None:
        style, props = node["style"], node["props"]
        path = vector_shape_path(rect, props.get("shape", "rect"), style.get("corner", "square"), style.get("radius", 0))
        cls._surface(p, style, rect, path, gradient=True, shadow=True, bevel=False)

    # ------------------------------------------------------------------ 整份文档
    @classmethod
    def paint_document(cls, p: QPainter, doc: dict, *, background=True, only_visible=True, skip=None) -> None:
        if background:
            cls.paint_background(p, doc)
        skip = set(skip or [])
        children = {}
        for item in doc["nodes"]:
            parent_id = item.get("parentId")
            if isinstance(parent_id, str) and parent_id:
                children.setdefault(parent_id, []).append(item)
        for node in doc["nodes"]:
            if node.get("parentId") or node["id"] in skip:
                continue
            if only_visible and not node.get("visible", True):
                continue
            cls.paint_node(p, node, children.get(node["id"], []))

    @classmethod
    def render_to_image(cls, doc: dict, scale: float = 1.0, *, background=True, only_visible=True,
                        pixel: bool = False) -> QImage:
        """渲染为图像。pixel=True 供 Minecraft / 像素风参考：关闭形状、文字抗锯齿与渐变色抖动，
        得到硬边像素；它不改变布局数据，也不会改变普通 PNG 导出/缩略图。"""
        width = max(1, int(round(float(doc["screen"]["width"]) * scale)))
        height = max(1, int(round(float(doc["screen"]["height"]) * scale)))
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, not pixel)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, not pixel)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.scale(scale, scale)
        cls.paint_document(p, doc, background=background, only_visible=only_visible)
        p.end()
        image.setDevicePixelRatio(1.0)
        return image

    @classmethod
    def render_to_pixmap(cls, doc: dict, max_width: float, max_height: float | None = None) -> QPixmap:
        sw, sh = float(doc["screen"]["width"]), float(doc["screen"]["height"])
        scale = max_width / sw
        if max_height is not None:
            scale = min(scale, max_height / sh)
        scale = max(0.02, min(scale, 4.0))
        image = cls.render_to_image(doc, scale)
        return QPixmap.fromImage(image)

    @classmethod
    def render_nodes_preview(cls, nodes: list, max_width: float = 224, max_height: float = 122) -> QPixmap:
        """给「我的模板」卡片生成透明底缩略图（自动适配可用宽高）。"""
        if not nodes:
            pixmap = QPixmap(int(max_width), int(max_height))
            pixmap.fill(Qt.GlobalColor.transparent)
            return pixmap
        roots = [n for n in nodes if not n.get("parentId")] or nodes
        min_x = min(n["frame"]["x"] for n in roots)
        min_y = min(n["frame"]["y"] for n in roots)
        max_x = max(n["frame"]["x"] + n["frame"]["width"] for n in roots)
        max_y = max(n["frame"]["y"] + n["frame"]["height"] for n in roots)
        pad = 12.0
        bw = max(1.0, max_x - min_x + pad * 2)
        bh = max(1.0, max_y - min_y + pad * 2)
        temp = C.create_screen(int(math.ceil(bw)), int(math.ceil(bh)), "模板预览")
        temp["background"] = {"type": "transparent", "from": "#0e1722", "to": "#17283a", "angle": 145, "image": "", "imageOpacity": 100}
        temp["grid"] = 8
        shifted = []
        for node in nodes:
            item = copy.deepcopy(node)
            if not item.get("parentId"):
                item["frame"]["x"] = item["frame"]["x"] - min_x + pad
                item["frame"]["y"] = item["frame"]["y"] - min_y + pad
            shifted.append(item)
        doc = {"format": C.FORMAT, "version": 1, "meta": {}, "screen": temp, "nodes": shifted}
        return cls.render_to_pixmap(doc, max_width, max_height)

    # ------------------------------------------------------------------ 导出 SVG（与 QPainter 相同的几何与样式）
    @classmethod
    def export_svg(cls, doc: dict) -> str:
        w, h = int(doc["screen"]["width"]), int(doc["screen"]["height"])
        builder = _SvgBuilder(w, h)
        builder.start_background(doc["screen"]["background"], w, h)
        children = {}
        for item in doc["nodes"]:
            parent_id = item.get("parentId")
            if isinstance(parent_id, str) and parent_id:
                children.setdefault(parent_id, []).append(item)
        for node in doc["nodes"]:
            if not node.get("parentId") and node.get("visible", True):
                builder.add_node(node, children.get(node["id"], []))
        return builder.finish()


class _SvgBuilder:
    """把 doc 写成标准 SVG 文本；供矢量导出 & 二次编辑使用。"""

    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.defs: list[str] = []
        self.body: list[str] = []
        self.counter = 0

    def _uid(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}{self.counter}"

    @staticmethod
    def _esc(value) -> str:
        return html.escape(str(value), quote=True)

    def _gradient(self, color_a, color_b, angle, x, y, w, h) -> str:
        gid = self._uid("g")
        if not color_b:
            return color_a if str(color_a).startswith("#") or str(color_a).startswith("rgb") else "#000000"
        rad = math.radians(float(angle))
        dx, dy = math.cos(rad), math.sin(rad)
        cx, cy = x + w / 2, y + h / 2
        length = abs(w * dx) + abs(h * dy)
        x1, y1 = cx - dx * length / 2, cy - dy * length / 2
        x2, y2 = cx + dx * length / 2, cy + dy * length / 2
        self.defs.append(
            f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}">'
            f'<stop offset="0" stop-color="{self._esc(color_a)}"/><stop offset="1" stop-color="{self._esc(color_b)}"/></linearGradient>')
        return f"url(#{gid})"

    @staticmethod
    def _shape(rect: QRectF, corner: str, radius: float, shape: str = "rect") -> str:
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        points = _shape_points(shape)
        if points:
            coords = [(x + u * w, y + v * h) for u, v in points]
            return "M" + " L".join(f"{px:.2f},{py:.2f}" for px, py in coords) + " Z"
        if shape == "heart":
            return (f"M{x + .5 * w:.2f},{y + .96 * h:.2f} "
                    f"C{x + .12 * w:.2f},{y + .68 * h:.2f} {x:.2f},{y + .45 * h:.2f} {x + .06 * w:.2f},{y + .26 * h:.2f} "
                    f"C{x + .12 * w:.2f},{y + .05 * h:.2f} {x + .37 * w:.2f},{y + .02 * h:.2f} {x + .5 * w:.2f},{y + .23 * h:.2f} "
                    f"C{x + .63 * w:.2f},{y + .02 * h:.2f} {x + .88 * w:.2f},{y + .05 * h:.2f} {x + .94 * w:.2f},{y + .26 * h:.2f} "
                    f"C{x + w:.2f},{y + .45 * h:.2f} {x + .88 * w:.2f},{y + .68 * h:.2f} {x + .5 * w:.2f},{y + .96 * h:.2f} Z")
        if shape == "ellipse":
            rx, ry = w / 2, h / 2
            kx, ky = rx * 0.5522847498, ry * 0.5522847498
            cx, cy = x + rx, y + ry
            return (f"M{cx:.2f},{y:.2f} C{cx + kx:.2f},{y:.2f} {x + w:.2f},{cy - ky:.2f} {x + w:.2f},{cy:.2f} "
                    f"C{x + w:.2f},{cy + ky:.2f} {cx + kx:.2f},{y + h:.2f} {cx:.2f},{y + h:.2f} "
                    f"C{cx - kx:.2f},{y + h:.2f} {x:.2f},{cy + ky:.2f} {x:.2f},{cy:.2f} "
                    f"C{x:.2f},{cy - ky:.2f} {cx - kx:.2f},{y:.2f} {cx:.2f},{y:.2f} Z")
        r = max(0.0, min(float(radius or 0), min(w, h) / 2))
        if corner == "square" or r <= 0.01:
            return f"M{x:.2f},{y:.2f} h{w:.2f} v{h:.2f} h{-w:.2f} Z"
        if corner == "cut":
            c = min(r, min(w, h) / 2)
            return (f"M{x + c:.2f},{y:.2f} H{x + w - c:.2f} L{x + w:.2f},{y + c:.2f} V{y + h - c:.2f} "
                    f"L{x + w - c:.2f},{y + h:.2f} H{x + c:.2f} L{x:.2f},{y + h - c:.2f} V{y + c:.2f} Z")
        return (f"M{x + r:.2f},{y:.2f} H{x + w - r:.2f} Q{x + w:.2f},{y:.2f} {x + w:.2f},{y + r:.2f} "
                f"V{y + h - r:.2f} Q{x + w:.2f},{y + h:.2f} {x + w - r:.2f},{y + h:.2f} H{x + r:.2f} "
                f"Q{x:.2f},{y + h:.2f} {x:.2f},{y + h - r:.2f} V{y + r:.2f} Q{x:.2f},{y:.2f} {x + r:.2f},{y:.2f} Z")

    def _filter_shadow(self) -> str:
        fid = self._uid("sh")
        self.defs.append(f'<filter id="{fid}" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="5" stdDeviation="5" flood-color="#000000" flood-opacity=".42"/></filter>')
        return f'url(#{fid})'

    def start_background(self, bg: dict, w: int, h: int) -> None:
        kind = bg.get("type", "gradient")
        if kind == "gradient":
            fill = self._gradient(bg.get("from", "#000000"), bg.get("to", ""), bg.get("angle", 90), 0, 0, w, h)
            self.body.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="{fill}"/>')
        elif kind == "solid":
            fill = self._esc(bg.get("from", "#000000"))
            self.body.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="{fill}"/>')
        # transparent 不铺底色，但仍输出可选背景图片（v1.3.0与PNG一致）。
        image = bg.get("image", "")
        if image:
            fit = bg.get("imageFit", "cover")
            aspect = {"contain": "xMidYMid meet", "stretch": "none"}.get(fit, "xMidYMid slice")
            self.body.append(f'<image x="0" y="0" width="{w}" height="{h}" preserveAspectRatio="{aspect}" opacity="{float(bg.get("imageOpacity", 100)) / 100:.2f}" href="{self._esc(image)}"/>')

    def _svg_flat_outline(self, style: dict, rect: QRectF, d: str) -> None:
        layers = _flat_outline_rects(style, rect)
        if not layers:
            return
        cid = self._uid("outlineclip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
        self.body.append(f'<g clip-path="url(#{cid})" shape-rendering="crispEdges">')
        for color, band in layers:
            self.body.append(f'<rect x="{band.x():.2f}" y="{band.y():.2f}" width="{band.width():.2f}" height="{band.height():.2f}" fill="{self._esc(color)}"/>')
        self.body.append("</g>")

    def _svg_thumb_bevel(self, rect: QRectF, d: str, mode: str) -> None:
        layers = _thumb_bevel_layers(rect, mode)
        if not layers:
            return
        cid = self._uid("thumbbevel")
        self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
        crisp = ' shape-rendering="crispEdges"' if mode == "pixel" else ""
        self.body.append(f'<g clip-path="url(#{cid})"{crisp}>')
        for color, band in layers:
            self.body.append(f'<rect x="{band.x():.2f}" y="{band.y():.2f}" width="{band.width():.2f}" height="{band.height():.2f}" fill="{self._esc(color)}"/>')
        self.body.append("</g>")

    def _svg_hard_layers(self, style: dict, rect: QRectF, d: str) -> None:
        layers = _hard_bevel_bands(style, rect) + _hard_border_rects(style, rect)
        if not layers:
            return
        cid = self._uid("bevelclip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
        self.body.append(f'<g clip-path="url(#{cid})" shape-rendering="crispEdges">')
        for color, band in layers:
            self.body.append(f'<rect x="{band.x():.2f}" y="{band.y():.2f}" width="{band.width():.2f}" height="{band.height():.2f}" fill="{color}"/>')
        self.body.append("</g>")

    def _surface(self, style: dict, rect: QRectF, *, gradient=True, shadow=True, border=True, fill_key="fill", fill2_key="fill2", shape="rect") -> str:
        d = self._shape(rect, style.get("corner", "round"), style.get("radius", 0), shape)
        fill = self._gradient(style.get(fill_key, "#1a2434"), style.get(fill2_key, "") if gradient else "",
                              style.get("gradientAngle", 180), rect.x(), rect.y(), rect.width(), rect.height())
        attrs = [f'd="{d}"', f'fill="{fill}"']
        if shadow and style.get("shadow"):
            attrs.append(f'filter="{self._filter_shadow()}"')
        hard = _is_hard_bevel(style)
        width = float(style.get("borderWidth", 1) or 0)
        if border and width > 0 and not hard and parse_color(style.get("border", "#00000000")).alpha() > 0:
            attrs += [f'stroke="{self._esc(style.get("border", "#000000"))}"', f'stroke-width="{width:.2f}"',
                      f'stroke-linejoin="{"miter" if style.get("corner") == "cut" else "round"}"']
        self.body.append("<path " + " ".join(attrs) + "/>")
        if style.get("bevel"):
            mode = style.get("bevelStyle", "soft")
            if mode in ("raised", "recessed"):
                self._svg_hard_layers(style, rect, d)
            else:
                inset = 2.4
                if rect.width() > inset * 3 and rect.height() > inset * 3:
                    inner = rect.adjusted(inset, inset, -inset, -inset)
                    inner_radius = max(0.0, min(float(style.get("radius", 0)) - inset, min(inner.width(), inner.height()) / 2))
                    self.body.append(f'<path d="{self._shape(inner, style.get("corner", "round"), inner_radius)}" fill="none" stroke="#ffffff" stroke-opacity=".14" stroke-width="1.3"/>')
        return d

    def add_node(self, node: dict, children: list[dict] | None = None) -> None:
        f = node["frame"]
        style, props = node["style"], node["props"]
        x, y, w, h = float(f["x"]), float(f["y"]), float(f["width"]), float(f["height"])
        rotation = float(node.get("rotation", 0) or 0)
        transform = f"translate({x:.2f},{y:.2f})" + (f" rotate({rotation:.3f},{w / 2:.2f},{h / 2:.2f})" if rotation else "")
        self.body.append(f'<g data-node-id="{self._esc(node["id"])}" opacity="{float(style.get("opacity", 100)) / 100:.3f}" transform="{transform}">')
        local = QRectF(0, 0, w, h)
        node_type = node["type"]
        if node_type == "panel":
            self._surface(style, local, gradient=True, shadow=True, border=True)
            self._svg_panel(props, style, w, h)
        elif node_type == "button":
            path_d = self._surface(style, local, gradient=True, shadow=True, border=True)
            self._svg_button(props, w, h, path_d)
        elif node_type == "label":
            self._svg_label(props, w, h)
        elif node_type == "slot":
            grid = C.normalise_slot_grid(props.get("slotGrid"))
            cells = C.slot_grid_rects(w, h, grid) if grid else [(0.0, 0.0, w, h)]
            for j, (cx, cy, cw, ch) in enumerate(cells):
                if len(cells) > 1:
                    self.body.append(f'<g data-slot-cell="{j}" transform="translate({cx:.2f},{cy:.2f})">')
                cell_rect = QRectF(0, 0, cw, ch)
                path_d = self._surface(style, cell_rect, gradient=False, shadow=False, border=True)
                self._svg_slot(props, style, cw, ch, path_d)
                if len(cells) > 1:
                    self.body.append("</g>")
        elif node_type == "image":
            path_d = self._surface(style, local, gradient=False, shadow=True, border=True, shape=props.get("shape", "rect"))
            self._svg_image(props, w, h, path_d)
        elif node_type == "progress":
            self._svg_progress(style, props, w, h)
        elif node_type == "slider":
            self._svg_slider(style, props, w, h)
        elif node_type == "shape":
            self._surface(style, local, gradient=True, shadow=True, border=True, shape=props.get("shape", "rect"))
        elif node_type == "scroll":
            background_opacity = _scroll_opacity(props, "backgroundOpacity")
            if background_opacity < 0.999:
                self.body.append(f'<g opacity="{background_opacity:.3f}">')
            self._surface(style, local, gradient=True, shadow=True, border=True)
            if background_opacity < 0.999:
                self.body.append("</g>")
            self._svg_scroll(style, props, w, h, children or [])
        self.body.append("</g>")

    def _svg_panel(self, props, style, w, h):
        if not props.get("showHeader", True):
            return
        title, subtitle, icon = str(props.get("title", "") or ""), str(props.get("subtitle", "") or ""), str(props.get("icon", "") or "")
        if not (title or subtitle):
            return
        pad = min(float(style.get("padding", 22)), min(w, h) / 2 - 2)
        center = props.get("align", "left") == "center"
        anchor = "middle" if center else "start"
        x = w / 2 if center else pad
        family = self._esc(FONT_FALLBACKS.get(props.get("fontFamily", "sans"), FONT_FALLBACKS["sans"])[0])
        cy = pad
        if title:
            ts = float(props.get("titleSize", 20))
            cy += ts * 0.92
            tx = x + float(props.get("titleOffsetX", 0) or 0)
            ty = cy + float(props.get("titleOffsetY", 0) or 0)
            self.body.append(f'<text x="{tx:.2f}" y="{ty:.2f}" text-anchor="{anchor}" font-family="{family},sans-serif" font-size="{ts:.2f}" font-weight="{int(props.get("fontWeight", 700))}" fill="{self._esc(props.get("titleColor", "#f1f5f2"))}">{self._esc((icon + "  " + title) if icon else title)}</text>')
            cy += ts * 0.43
        if subtitle:
            ss = float(props.get("subtitleSize", 12))
            cy += (3 if title else 0) + ss * 0.92
            sx = x + float(props.get("subtitleOffsetX", 0) or 0)
            sy = cy + float(props.get("subtitleOffsetY", 0) or 0)
            self.body.append(f'<text x="{sx:.2f}" y="{sy:.2f}" text-anchor="{anchor}" font-family="{family},sans-serif" font-size="{ss:.2f}" fill="{self._esc(props.get("subtitleColor", "#95a7b7"))}">{self._esc(subtitle)}</text>')
            cy += ss * 0.53
        if props.get("divider", False):
            ly = min(h - 4, cy + 11)
            self.body.append(f'<line x1="{pad:.2f}" y1="{ly:.2f}" x2="{w - pad:.2f}" y2="{ly:.2f}" stroke="{self._esc(props.get("dividerColor", "#34465b"))}" stroke-width="1"/>')

    def _svg_button(self, props, w, h, clip_d):
        label, icon = str(props.get("label", "") or ""), str(props.get("icon", "") or "")
        fs = float(props.get("fontSize", 15))
        family = self._esc(FONT_FALLBACKS.get(props.get("fontFamily", "sans"), FONT_FALLBACKS["sans"])[0])
        anchor = "start" if props.get("align", "center") == "left" else "middle"
        hotkey = str(props.get("hotkey", "") or "").strip()
        available = w
        hint_w = hint_h = 0.0
        if hotkey:
            hint_size = max(9.0, fs * 0.72)
            hint_metrics = QFontMetricsF(make_font(hint_size, "mono", 600))
            hint_w = min(max(hint_metrics.horizontalAdvance(hotkey) + 12, 20.0), max(18.0, w * 0.36))
            hint_h = min(max(hint_size * 1.45, 18.0), max(12.0, h - 8))
            available = max(1.0, w - hint_w - 18.0)
        x = 18.0 if anchor == "start" else available / 2
        cid = self._uid("clip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{clip_d}"/></clipPath>')
        x += float(props.get("textOffsetX", 0) or 0)
        y = h / 2 + fs * 0.35 + float(props.get("textOffsetY", 0) or 0)
        text = (icon + "  " + label) if icon and label else (label or icon)
        self.body.append(f'<g clip-path="url(#{cid})"><text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" font-family="{family},sans-serif" font-size="{fs:.2f}" font-weight="{int(props.get("fontWeight", 600))}" letter-spacing="{float(props.get("letterSpacing", 0) or 0):.2f}" fill="{self._esc(props.get("textColor", "#f1f6f3"))}">{self._esc(text)}</text></g>')
        if hotkey:
            # 与 PNG 相同：在按钮右侧画独立键帽，不是把快捷键拼进按钮名称；仅外观标注。
            base_color = parse_color(props.get("textColor", "#f1f6f3"))
            stroke_color = f"#{base_color.red():02x}{base_color.green():02x}{base_color.blue():02x}{170:02x}"
            key_color = f"#{base_color.red():02x}{base_color.green():02x}{base_color.blue():02x}{235:02x}"
            hx, hy = w - 8 - hint_w, (h - hint_h) / 2
            radius = min(5.0, hint_h * 0.24)
            hint_family = self._esc(FONT_FALLBACKS["mono"][0])
            self.body.append(f'<g clip-path="url(#{cid})"><rect x="{hx:.2f}" y="{hy:.2f}" width="{hint_w:.2f}" height="{hint_h:.2f}" rx="{radius:.2f}" fill="#0000002b" stroke="{stroke_color}" stroke-width="1"/><text x="{hx + hint_w / 2:.2f}" y="{h / 2 + hint_size * 0.35:.2f}" text-anchor="middle" font-family="{hint_family},monospace" font-size="{hint_size:.2f}" font-weight="600" fill="{key_color}">{self._esc(hotkey)}</text></g>')

    def _svg_label(self, props, w, h):
        # SVG 导出用逐行文本；换行宽度按字号估算，PNG 以 QPainter 精确排版为准。
        fs = float(props.get("fontSize", 16))
        family = self._esc(FONT_FALLBACKS.get(props.get("fontFamily", "sans"), FONT_FALLBACKS["sans"])[0])
        text = str(props.get("text", "") or "")
        if not text:
            return
        from PySide6.QtGui import QFontMetricsF as _FM
        metrics = _FM(make_font(fs, props.get("fontFamily", "sans"), props.get("fontWeight", 500), bool(props.get("italic")), float(props.get("letterSpacing", 0) or 0)))
        lines = wrap_text(text, metrics, max(1.0, w))
        lh = fs * float(props.get("lineHeight", 1.4))
        block = metrics.ascent() + metrics.descent() + max(0, len(lines) - 1) * lh
        valign = props.get("valign", "top")
        top = 0 if valign == "top" else ((h - block) / 2 if valign == "middle" else h - block)
        align = props.get("align", "left")
        anchor = {"left": "start", "center": "middle", "right": "end"}.get(align, "start")
        x = {"left": 0, "center": w / 2, "right": w}.get(align, 0)
        for i, line in enumerate(lines):
            if not line:
                continue
            y = top + metrics.ascent() + i * lh
            self.body.append(f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" font-family="{family},sans-serif" font-size="{fs:.2f}" font-style="{"italic" if props.get("italic") else "normal"}" font-weight="{int(props.get("fontWeight", 500))}" fill="{self._esc(props.get("color", "#edf2ef"))}">{self._esc(line)}</text>')

    def _svg_slot(self, props, style, w, h, clip_d):
        cid = self._uid("clip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{clip_d}"/></clipPath>')
        size = min(w, h) * (0.86 if style.get("bevelStyle") == "recessed" else 0.68)
        ax, ay = (w - size) / 2, (h - size) / 2
        cell = size / 16.0
        self.body.append(f'<g clip-path="url(#{cid})">')
        asset_id = props.get("assetId", "")
        if asset_id in pixel_art.ASSETS:
            self.body.append(f'<g transform="translate({ax:.2f},{ay:.2f})" shape-rendering="crispEdges">')
            for px, py, color in pixel_art.asset_pixels(asset_id):
                self.body.append(f'<rect x="{px * cell:.2f}" y="{py * cell:.2f}" width="{cell + .05:.2f}" height="{cell + .05:.2f}" fill="{color}"/>')
            self.body.append("</g>")
        elif props.get("glyph"):
            gx = w / 2 + float(props.get("glyphOffsetX", 0) or 0)
            gy = h / 2 + float(props.get("glyphOffsetY", 0) or 0)
            gs = float(props.get("glyphSize", 0) or 0) or min(w, h) * 0.5
            self.body.append(f'<text x="{gx:.2f}" y="{gy:.2f}" text-anchor="middle" dominant-baseline="central" font-family="sans-serif" font-size="{gs:.2f}" font-weight="600" fill="{self._esc(props.get("glyphColor", "#d6e2ec"))}">{self._esc(props["glyph"])}</text>')
        count = props.get("count")
        if count is not None:
            try:
                number = int(count)
            except Exception:
                number = 0
            if number > 1:
                compact = style.get("bevelStyle") == "recessed"
                fs = float(props.get("countSize", 0) or 0) or max(8.0 if compact else 11.0, min(w, h) * (0.4 if compact else 0.28))
                inset = 2 if compact else 4
                cx = w - inset + float(props.get("countOffsetX", 0) or 0)
                cy = h - inset + float(props.get("countOffsetY", 0) or 0)
                self.body.append(f'<text x="{cx:.2f}" y="{cy:.2f}" text-anchor="end" font-family="sans-serif" font-size="{fs:.2f}" font-weight="700" fill="#f7f4e8" stroke="#0b1017" stroke-width="2.4" paint-order="stroke">{number}</text>')
        self.body.append("</g>")

    def _svg_image(self, props, w, h, clip_d):
        cid = self._uid("clip")
        self.defs.append(f'<clipPath id="{cid}"><path d="{clip_d}"/></clipPath>')
        src = props.get("src", "")
        if src:
            fit = props.get("fit", "contain")
            par = {"cover": "xMidYMid slice", "contain": "xMidYMid meet", "fill": "none"}.get(fit, "xMidYMid meet")
            self.body.append(f'<image x="0" y="0" width="{w:.2f}" height="{h:.2f}" preserveAspectRatio="{par}" href="{self._esc(src)}" clip-path="url(#{cid})"/>')

    def _svg_progress(self, style, props, w, h):
        ls = float(props.get("labelSize", 12))
        label, show_label, show_value = str(props.get("label", "") or ""), bool(props.get("showLabel", True)) and bool(props.get("label", "")), bool(props.get("showValue", True))
        has_header = show_label or show_value
        header_h = ls * 1.25 + 7 if has_header else 0
        if has_header:
            y = ls * 0.98
            color = self._esc(props.get("labelColor", "#d8e4e6"))
            lx = float(props.get("labelOffsetX", 0) or 0)
            ly = y + float(props.get("labelOffsetY", 0) or 0)
            vx = w + float(props.get("valueOffsetX", 0) or 0)
            vy = y + float(props.get("valueOffsetY", 0) or 0)
            if show_label:
                self.body.append(f'<text x="{lx:.2f}" y="{ly:.2f}" font-family="{self._esc(FONT_FALLBACKS["sans"][0])},sans-serif" font-size="{ls:.2f}" font-weight="600" fill="{color}">{self._esc(label)}</text>')
            if show_value:
                value = props.get("value", 0)
                try:
                    val = (str(int(value)) if float(value).is_integer() else f"{float(value):.1f}") + str(props.get("suffix", "%"))
                except Exception:
                    val = str(value)
                self.body.append(f'<text x="{vx:.2f}" y="{vy:.2f}" text-anchor="end" font-family="{self._esc(FONT_FALLBACKS["sans"][0])},sans-serif" font-size="{ls:.2f}" font-weight="600" fill="{color}">{self._esc(val)}</text>')
        bar = QRectF(0, header_h, w, max(1.0, h - header_h))
        d = self._shape(bar, style.get("corner", "round"), style.get("radius", 0))
        self.body.append(f'<path d="{d}" fill="{self._esc(style.get("track", "#0c131e"))}"/>')
        try:
            frac = max(0.0, min(1.0, float(props.get("value", 0)) / 100.0))
        except Exception:
            frac = 0.0
        if frac > 0:
            cid = self._uid("clip")
            self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
            fill = self._gradient(style.get("fill", "#70e2bf"), style.get("fill2", ""), style.get("gradientAngle", 90), 0, header_h, w, bar.height())
            self.body.append(f'<rect x="0" y="{header_h:.2f}" width="{w * frac:.2f}" height="{bar.height():.2f}" fill="{fill}" clip-path="url(#{cid})"/>')
        bw = float(style.get("borderWidth", 0) or 0)
        if _is_hard_bevel(style):
            self._svg_hard_layers(style, bar, d)
        elif bw > 0 and parse_color(style.get("border", "#33485d")).alpha() > 0:
            self.body.append(f'<path d="{d}" fill="none" stroke="{self._esc(style.get("border"))}" stroke-width="{bw:.2f}"/>')

    def _svg_slider(self, style, props, w, h):
        label = str(props.get("label", "") or "")
        show_label = bool(props.get("showLabel", True)) and bool(label)
        show_value = bool(props.get("showValue", True))
        value_text = ""
        if show_value:
            value = props.get("value", 0)
            try:
                value_text = (str(int(value)) if float(value).is_integer() else f"{float(value):.1f}") + str(props.get("suffix", "%"))
            except (TypeError, ValueError):
                value_text = str(value)
        text = (label + ("：" + value_text if show_value else "")) if show_label else value_text
        label_size = float(props.get("labelSize", 14))
        header_h = label_size * 1.25 + 7 if text else 0.0
        if header_h > h * 0.58:
            label_size *= h * 0.58 / header_h
            header_h = label_size * 1.25 + 7
        rect = QRectF(0, header_h, w, max(1.0, h - header_h))
        d = self._shape(rect, style.get("corner", "square"), style.get("radius", 0))
        self.body.append(f'<path d="{d}" fill="{self._esc(style.get("track", "#0c131e"))}"/>')
        try:
            frac = max(0.0, min(1.0, float(props.get("value", 0)) / 100.0))
        except (TypeError, ValueError):
            frac = 0.0
        if frac > 0:
            cid = self._uid("clip")
            self.defs.append(f'<clipPath id="{cid}"><path d="{d}"/></clipPath>')
            fill = self._gradient(style.get("fill", "#70e2bf"), style.get("fill2", ""), style.get("gradientAngle", 90), 0, header_h, w, rect.height())
            self.body.append(f'<rect x="0" y="{header_h:.2f}" width="{w * frac:.2f}" height="{rect.height():.2f}" fill="{fill}" clip-path="url(#{cid})"/>')
        self._svg_flat_outline(style, rect, d)
        knob_w = min(w, 12.0)
        knob_rect = QRectF(frac * max(0.0, w - knob_w), header_h, knob_w, rect.height())
        knob_color = style.get("knob", "#a7ead6")
        knob_style = dict(style, fill=knob_color, fill2="", border=style.get("border", "#33485d"),
                          borderWidth=style.get("borderWidth", 1), bevel=False, bevelStyle="soft", shadow=False,
                          radius=0, corner="square")
        mode = style.get("knobStyle", "embossed")
        knob_visible = parse_color(knob_color).alpha() > 0
        if mode == "pill" and knob_visible:
            knob_style.update(fill2=C.mix_hex(knob_color, "#000000", 0.38), gradientAngle=90,
                              bevel=True, corner="round", radius=min(knob_w, knob_rect.height()) / 2)
            knob_d = self._surface(knob_style, knob_rect, gradient=True, shadow=False, border=True)
        else:
            if mode in ("embossed", "pill"):
                knob_style.update(corner=style.get("corner", "square") if mode == "embossed" else "round",
                                  radius=min(float(style.get("radius", 0) or 0), min(knob_w, knob_rect.height()) / 2) if mode == "embossed" else min(knob_w, knob_rect.height()) / 2)
            knob_d = self._shape(knob_rect, knob_style["corner"], knob_style["radius"])
            self.body.append(f'<path d="{knob_d}" fill="{self._esc(knob_color)}"/>')
            if knob_visible and mode != "flat":
                self._svg_thumb_bevel(knob_rect, knob_d, mode)
            self._svg_flat_outline(knob_style, knob_rect, knob_d)
        if text:
            family = self._esc(FONT_FALLBACKS.get(props.get("fontFamily", "sans"), FONT_FALLBACKS["sans"])[0])
            tx = w / 2 + float(props.get("labelOffsetX", 0) or 0)
            ty = header_h / 2 + label_size * 0.35 + float(props.get("labelOffsetY", 0) or 0)
            self.body.append(f'<text x="{tx:.2f}" y="{ty:.2f}" text-anchor="middle" font-family="{family},sans-serif" font-size="{label_size:.2f}" font-weight="{int(props.get("fontWeight", 600))}" fill="{self._esc(props.get("labelColor", "#eaf7f3"))}">{self._esc(text)}</text>')

    def _svg_scroll(self, style, props, w, h, children=None):
        rect = QRectF(0, 0, w, h)
        children = children or []
        m = DocumentRenderer.scroll_metrics(props, rect, children)
        family = self._esc(FONT_FALLBACKS.get(props.get("fontFamily", "sans"), FONT_FALLBACKS["sans"])[0])
        body = m["body"]
        column_left, column_width = body.left(), body.width()
        content_opacity = _scroll_opacity(props, "contentOpacity")
        if content_opacity < 0.999:
            self.body.append(f'<g opacity="{content_opacity:.3f}">')
        if m["title"] or m["subtitle"]:
            header_id = self._uid("scrollheaderclip")
            self.defs.append(f'<clipPath id="{header_id}"><rect x="{column_left:.2f}" y="0" width="{column_width:.2f}" height="{body.top():.2f}"/></clipPath>')
            self.body.append(f'<g clip-path="url(#{header_id})">')
            if m["title"]:
                ts = float(props.get("titleSize", 18) or 18)
                self.body.append(f'<text x="{column_left:.2f}" y="{m["pad"] + ts * 0.92:.2f}" font-family="{family},sans-serif" font-size="{ts:.2f}" font-weight="{int(props.get("fontWeight", 700))}" fill="{self._esc(props.get("titleColor", "#f1f5f2"))}">{self._esc(m["title"])}</text>')
            if m["subtitle"]:
                ss = float(props.get("subtitleSize", 12) or 12)
                sy = m["pad"] + m["title_h"] + (3.0 if m["title"] else 0.0) + ss * 0.92
                self.body.append(f'<text x="{column_left:.2f}" y="{sy:.2f}" font-family="{family},sans-serif" font-size="{ss:.2f}" letter-spacing=".4" fill="{self._esc(props.get("subtitleColor", "#8fa8b5"))}">{self._esc(m["subtitle"])}</text>')
            self.body.append("</g>")
        if props.get("divider") and m["header_content_h"]:
            ly = m["pad"] + m["header_content_h"] + 4.0
            self.body.append(f'<line x1="{column_left:.2f}" y1="{ly:.2f}" x2="{column_left + column_width:.2f}" y2="{ly:.2f}" stroke="{self._esc(props.get("dividerColor", "#2c4656"))}" stroke-width="1"/>')
        cid = self._uid("scrollclip")
        self.defs.append(f'<clipPath id="{cid}"><rect x="{body.x():.2f}" y="{body.y():.2f}" width="{body.width():.2f}" height="{body.height():.2f}"/></clipPath>')
        self.body.append(f'<g clip-path="url(#{cid})" font-family="{family},sans-serif" font-size="{float(props.get("fontSize", 14) or 14):.2f}" font-weight="{int(props.get("fontWeight", 500))}" letter-spacing="{float(props.get("letterSpacing", 0) or 0):.2f}" fill="{self._esc(props.get("textColor", "#dce9ee"))}">')
        for row in m["rows"]:
            row_top = body.top() + row["top"] - m["offset"]
            if row_top + row["height"] < body.top() or row_top > body.bottom():
                continue
            for i, line in enumerate(row["lines"]):
                if line:
                    self.body.append(f'<text x="{body.left():.2f}" y="{row_top + m["ascent"] + i * m["line_h"]:.2f}">{self._esc(line)}</text>')
        self.body.append("</g>")
        if children:
            # 外层负责视口裁切；内层平移到正文内容坐标并随 scrollY 滚动。子模块保留自己的旋转与透明度。
            self.body.append(f'<g clip-path="url(#{cid})"><g transform="translate({body.x():.2f},{body.y() - m["offset"]:.2f})">')
            for child in children:
                if child.get("visible", True):
                    self.add_node(child)
            self.body.append("</g></g>")
        if content_opacity < 0.999:
            self.body.append("</g>")
        if m["show_bar"]:
            track_d = self._shape(m["track"], "round", m["bar_radius"])
            self.body.append(f'<path d="{track_d}" fill="{self._esc(props.get("scrollbarTrack", "#09121a"))}"/>')
            bw = float(props.get("scrollbarBorderWidth", 0) or 0)
            bc = props.get("scrollbarBorder", "#00000000")
            if bw > 0 and parse_color(bc).alpha() > 0:
                self.body.append(f'<path d="{track_d}" fill="none" stroke="{self._esc(bc)}" stroke-width="{bw:.2f}"/>')
            part = m["thumb"]
            thumb_color = props.get("scrollbarThumb", "#53c6a9")
            mode = props.get("scrollbarThumbStyle", "embossed")
            thumb_visible = parse_color(thumb_color).alpha() > 0
            if mode == "pill" and thumb_visible:
                radius = min(part.width(), part.height()) / 2
                thumb_style = {"fill": thumb_color, "fill2": C.mix_hex(thumb_color, "#000000", 0.38),
                               "gradientAngle": 90, "border": bc, "borderWidth": bw, "corner": "round",
                               "radius": radius, "bevel": True, "bevelStyle": "soft", "shadow": False}
                self._surface(thumb_style, part, gradient=True, shadow=False, border=True)
            else:
                radius = 0.0 if mode == "pixel" else (min(part.width(), part.height()) / 2 if mode == "pill" else m["bar_radius"])
                d = self._shape(part, "square" if mode == "pixel" else "round", radius)
                self.body.append(f'<path d="{d}" fill="{self._esc(thumb_color)}"/>')
                if thumb_visible and mode != "flat":
                    self._svg_thumb_bevel(part, d, mode)
                if bw > 0 and parse_color(bc).alpha() > 0:
                    self.body.append(f'<path d="{d}" fill="none" stroke="{self._esc(bc)}" stroke-width="{bw:.2f}"/>')

    @staticmethod
    def _split_hex_alpha(svg: str) -> str:
        """SVG 颜色用 #RRGGBB，透明度必须单独写 opacity 属性。

        编辑器内部为了和 QPainter 一致，颜色允许 #RRGGBBAA；如果直接塞进
        SVG 的 fill/stroke/stop-color，多数查看器会把它当成无效颜色（显示成黑色）。
        这里统一拆成 RGB + *-opacity，渐变、描边和柔和边线才能正确显示。
        """
        pattern = re.compile(r'\b(fill|stroke|stop-color|flood-color)="(#[0-9a-fA-F]{8})"')
        opacity_attr = {"fill": "fill-opacity", "stroke": "stroke-opacity",
                        "stop-color": "stop-opacity", "flood-color": "flood-opacity"}

        def repl(match):
            attr, color = match.group(1), match.group(2)
            alpha = int(color[7:9], 16) / 255.0
            return f'{attr}="#{color[1:7].lower()}" {opacity_attr[attr]}="{alpha:.3f}"'

        return pattern.sub(repl, svg)

    def finish(self) -> str:
        defs = "".join(self.defs)
        body = "".join(self.body)
        svg = (f'<?xml version="1.0" encoding="UTF-8"?>\n'
               f'<svg xmlns="http://www.w3.org/2000/svg" xml:space="preserve" width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}">'
               f'<defs>{defs}</defs>{body}</svg>')
        return self._split_hex_alpha(svg)
