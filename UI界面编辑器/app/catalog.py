# -*- coding: utf-8 -*-
"""布局引擎的「目录」：格式常量、节点默认值、屏幕预设、界面枚举。

这里只有数据和纯函数，不依赖 Qt —— 生成示例、单元测试和界面共用同一份默认值。
"""
from __future__ import annotations

import copy
import math
import random
import string

FORMAT = "cuihom.ui-layout"
FORMAT_VERSION = 1

# 多轮廓模块统一叫「形状」；界面名、属性字段与默认图层名从这里取。
SHAPE_LABEL = "形状"

# 节点类型 → 中文名与界面图标（icons.py 里的图标名）
TYPE_META = {
    "panel": {"label": "面板", "icon": "panel", "color": "#77e3bd", "hint": "承载内容的底板 / 卡片"},
    "button": {"label": "按钮", "icon": "button", "color": "#f1c77a", "hint": "可点击的操作控件"},
    "label": {"label": "文本", "icon": "text", "color": "#9db8ff", "hint": "单行或多行说明文字"},
    "slot": {"label": "物品格", "icon": "slot", "color": "#ffb477", "hint": "游戏物品槽 / 图标格"},
    "image": {"label": "图片", "icon": "image", "color": "#c5a8ff", "hint": "本地图片，自动嵌入工程"},
    "progress": {"label": "进度条", "icon": "progress", "color": "#76d8ff", "hint": "数值、进度、经验条"},
    "slider": {"label": "滑块", "icon": "slider", "color": "#84e9cc", "hint": "可拖动数值的滑块 / 音量条"},
    "shape": {"label": SHAPE_LABEL, "icon": "shape", "color": "#ff8fa4", "hint": "装饰色块 / 矢量形状 / 图片蒙版"},
    "scroll": {"label": "长页内容", "icon": "panel", "color": "#6fd7e8", "hint": "可滚轮浏览的长页，右侧带自适应滚动条"},
}

TYPE_ORDER = ["panel", "button", "label", "slot", "image", "progress", "slider", "shape", "scroll"]

DEFAULT_FRAME = {
    "panel": {"x": 0, "y": 0, "width": 360, "height": 220},
    "button": {"x": 0, "y": 0, "width": 220, "height": 48},
    "label": {"x": 0, "y": 0, "width": 280, "height": 32},
    "slot": {"x": 0, "y": 0, "width": 44, "height": 44},
    "image": {"x": 0, "y": 0, "width": 180, "height": 120},
    "progress": {"x": 0, "y": 0, "width": 240, "height": 34},
    "slider": {"x": 0, "y": 0, "width": 280, "height": 54},
    "shape": {"x": 0, "y": 0, "width": 120, "height": 120},
    "scroll": {"x": 0, "y": 0, "width": 360, "height": 300},
}

DEFAULT_STYLE = {
    "panel": {
        "fill": "#1a2434", "fill2": "#111927", "gradientAngle": 145,
        "border": "#40536b", "borderWidth": 1, "radius": 0, "corner": "square",
        "bevel": False, "bevelStyle": "soft", "shadow": True, "opacity": 100, "padding": 22,
    },
    "button": {
        "fill": "#26384e", "fill2": "#1a283b", "gradientAngle": 180,
        "border": "#4a617d", "borderWidth": 1, "radius": 0, "corner": "square",
        "bevel": False, "bevelStyle": "soft", "shadow": False, "opacity": 100,
    },
    "label": {"opacity": 100},
    "slot": {
        "fill": "#111924", "border": "#53657c", "borderWidth": 2,
        "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "soft", "opacity": 100,
    },
    "image": {
        "fill": "#0f1722", "border": "#344459", "borderWidth": 1,
        "radius": 0, "corner": "square", "shadow": False, "opacity": 100,
    },
    "progress": {
        "track": "#0c131e", "fill": "#70e2bf", "fill2": "#27ad9d", "gradientAngle": 90,
        "border": "#33485d", "borderWidth": 1, "radius": 0, "corner": "square",
        "bevel": False, "bevelStyle": "soft", "opacity": 100,
    },
    "slider": {
        "track": "#0c131e", "fill": "#70e2bf", "fill2": "#27ad9d", "gradientAngle": 90,
        "border": "#000000", "borderWidth": 1, "radius": 0, "corner": "square",
        "bevel": False, "bevelStyle": "soft", "knob": "#a7ead6", "knobStyle": "embossed", "shadow": False, "opacity": 100,
    },
    "shape": {
        "fill": "#72e2be", "fill2": "#2e9c98", "gradientAngle": 135,
        "border": "#00000000", "borderWidth": 0, "radius": 0, "corner": "square",
        "shadow": False, "opacity": 100,
    },
    "scroll": {
        "fill": "#132433", "fill2": "#0c1722", "gradientAngle": 180,
        "border": "#3c5b70", "borderWidth": 1, "radius": 10, "corner": "round",
        "bevel": False, "bevelStyle": "soft", "shadow": True, "opacity": 100, "padding": 0,
    },
}

DEFAULT_PROPS = {
    "panel": {
        "title": "面板", "subtitle": "", "showHeader": True, "icon": "", "align": "left",
        "titleColor": "#f1f5f2", "subtitleColor": "#95a7b7", "titleSize": 20,
        "subtitleSize": 12, "fontFamily": "sans", "fontWeight": 700,
        "divider": False, "dividerColor": "#34465b",
    },
    "button": {
        "label": "按钮", "icon": "", "hotkey": "", "action": "", "tooltip": "", "align": "center",
        "textColor": "#f1f6f3", "fontSize": 15, "fontFamily": "sans",
        "fontWeight": 600, "letterSpacing": 0,
    },
    "label": {
        "text": "在这里输入文字", "fontSize": 16, "color": "#edf2ef",
        "fontFamily": "sans", "fontWeight": 500, "align": "left", "valign": "top",
        "lineHeight": 1.4, "letterSpacing": 0, "italic": False,
    },
    "slot": {
        "assetId": "", "glyph": "", "count": None, "glyphColor": "#d6e2ec",
    },
    "image": {"src": "", "alt": "", "fit": "contain", "shape": "rect"},
    "progress": {
        "value": 64, "label": "", "showLabel": True, "showValue": True,
        "labelSize": 12, "labelColor": "#d8e4e6", "suffix": "%",
    },
    "slider": {
        "value": 50, "label": "滑块", "showLabel": True, "showValue": True,
        "labelSize": 14, "labelColor": "#eaf7f3", "fontFamily": "sans", "fontWeight": 600, "suffix": "%",
    },
    "shape": {"shape": "rect"},
    "scroll": {
        "title": "长页内容", "subtitle": "滚轮上下浏览", "content": "第一行内容\n第二行内容",
        "fontFamily": "sans", "fontSize": 14, "fontWeight": 500, "lineHeight": 1.5, "letterSpacing": 0,
        "titleSize": 18, "subtitleSize": 12, "textColor": "#dce9ee", "titleColor": "#f1f5f2", "subtitleColor": "#8fa8b5",
        "itemGap": 8, "contentPadding": 16, "divider": False, "dividerColor": "#2c4656",
        "scrollY": 0, "showScrollbar": True, "scrollbarSide": "right", "scrollbarWidth": 8, "scrollbarGap": 8,
        "scrollbarOffsetX": 0, "scrollbarOffsetY": 0,
        "scrollbarRadius": 4, "scrollbarThumbHeight": 0, "scrollbarMinThumb": 24,
        "scrollbarTrack": "#09121a", "scrollbarThumb": "#53c6a9", "scrollbarBorder": "#00000000",
        "scrollbarBorderWidth": 0, "scrollbarThumbStyle": "embossed",
    },
}

# v1.6.4：长页滚动条可放左/右侧，再用 X/Y 微调位置（不改变滚动语义）。
SCROLLBAR_SIDE_CHOICES = [("right", "右侧（默认）"), ("left", "左侧")]
# v1.7.0：滑块柄 / 长页滚动条滑块共用四种质感；高光与阴影随主色推导，PNG 与 SVG 同构。
THUMB_STYLE_CHOICES = [
    ("embossed", "立体高光（默认）"),
    ("pixel", "像素凸起"),
    ("pill", "圆润胶囊"),
    ("flat", "纯色平面"),
]

DEFAULT_BACKGROUND = {
    "type": "gradient", "from": "#0d1722", "to": "#17283a", "angle": 145,
    "image": "", "imageOpacity": 100, "imageFit": "cover",
}

# v1.3.0：自定义背景图片的适配方式。缺省/旧工程 cover 保持原来“等比铺满并居中裁切”的行为。
BG_IMAGE_FIT_CHOICES = [
    ("cover", "填满裁切（等比铺满，居中裁切）"),
    ("contain", "完整显示（等比缩放，居中留空）"),
    ("stretch", "拉伸填满（不保持比例）"),
]

# v1.4.0：物品格「拉伸格阵」的缺省参数与安全上限。
# slotGrid 是按需存在于 slot.props 的可选对象；没有该对象的旧物品格/示例结构完全不变。
SLOT_GRID_DEFAULT = {"rows": 2, "cols": 2, "gap": 4, "fixedSize": True, "cellWidth": 44, "cellHeight": 44}
SLOT_GRID_MAX_ROWS = 40
SLOT_GRID_MAX_COLS = 40
SLOT_GRID_MAX_CELLS = 600
SLOT_GRID_GAP_MAX = 24
SLOT_GRID_CELL_MIN = 8
SLOT_GRID_CELL_MAX = 400

DEFAULT_SCREEN = {
    "name": "16:9 · 全高清桌面", "width": 1920, "height": 1080,
    "background": DEFAULT_BACKGROUND, "grid": 8,
}

# 检查器「外观」区块按类型展示哪些字段
STYLE_CONFIG = {
    "panel": {"fill": "填充色", "gradient": True, "border": True, "corner": True, "bevel": True, "shadow": True, "padding": True, "opacity": True},
    "button": {"fill": "填充色", "gradient": True, "border": True, "corner": True, "bevel": True, "shadow": True, "padding": False, "opacity": True},
    "label": {"fill": None, "gradient": False, "border": False, "corner": False, "bevel": False, "shadow": False, "padding": False, "opacity": True},
    "slot": {"fill": "槽位底色", "gradient": False, "border": True, "corner": True, "bevel": True, "shadow": False, "padding": False, "opacity": True},
    "image": {"fill": "底色", "gradient": False, "border": True, "corner": True, "bevel": False, "shadow": True, "padding": False, "opacity": True},
    "progress": {"fill": "进度色", "gradient": True, "border": True, "corner": True, "bevel": False, "shadow": False, "padding": False, "opacity": True},
    "slider": {"fill": "进度色", "gradient": True, "border": True, "corner": True, "bevel": False, "shadow": False, "padding": False, "opacity": True},
    "shape": {"fill": "填充色", "gradient": True, "border": True, "corner": True, "bevel": False, "shadow": True, "padding": False, "opacity": True},
    "scroll": {"fill": "长页底色", "gradient": True, "border": True, "corner": True, "bevel": True, "shadow": True, "padding": False, "opacity": True},
}

COLOR_STYLE_KEYS = {"fill", "fill2", "border", "track", "knob"}
COLOR_PROP_KEYS = {
    "titleColor", "subtitleColor", "dividerColor", "textColor", "color",
    "glyphColor", "labelColor", "scrollbarTrack", "scrollbarThumb", "scrollbarBorder",
}

FONT_CHOICES = [("sans", "现代黑体"), ("serif", "典雅宋体"), ("mono", "等宽字体")]
FONT_WEIGHTS = [400, 500, 600, 700, 800]
# 直角=四边方正（忽略半径）；圆角/切角才使用 radius。显式选项避免把“半径 0 的圆角”误当成没有直角。
CORNER_CHOICES = [("square", "直角"), ("round", "圆角"), ("cut", "切角")]
# 凸起边线风格：柔和=原来的半透明细线；raised/recessed=原版 Minecraft 界面那种硬边亮暗高光。
BEVEL_STYLE_CHOICES = [("soft", "柔和"), ("raised", "凸起（原版按钮/面板）"), ("recessed", "凹入（原版物品格）")]
ALIGN_CHOICES = {
    "panel": [("left", "靠左"), ("center", "居中")],
    "button": [("center", "居中"), ("left", "靠左")],
    "label": [("left", "靠左"), ("center", "居中"), ("right", "靠右")],
}
VALIGN_CHOICES = [("top", "靠上"), ("middle", "居中"), ("bottom", "靠下")]
CONSTRAINT_H = [("left", "靠左"), ("center", "居中"), ("right", "靠右"), ("stretch", "拉伸")]
CONSTRAINT_V = [("top", "靠上"), ("middle", "居中"), ("bottom", "靠下"), ("stretch", "拉伸")]
SHAPE_CHOICES = [
    ("rect", "矩形"), ("ellipse", "椭圆"), ("triangle", "三角形"), ("diamond", "菱形"),
    ("pentagon", "五边形"), ("hexagon", "六边形"), ("octagon", "八边形"), ("star", "五角星"),
    ("heart", "心形"), ("arrow", "右箭头"), ("plus", "十字"), ("message", "气泡"),
]
SHAPE_KEYS = {key for key, _label in SHAPE_CHOICES}
IMAGE_FIT_CHOICES = [("contain", "完整显示"), ("cover", "填满裁切"), ("fill", "拉伸填满")]
BG_CHOICES = [("gradient", "渐变"), ("solid", "纯色"), ("transparent", "透明")]

SCREEN_PRESETS = [
    {"id": "hd", "ratio": "16:9", "label": "全高清桌面", "width": 1920, "height": 1080, "tag": "推荐 · 高清", "desc": "默认 1080p 桌面界面，细节更充足"},
    {"id": "desktop", "ratio": "16:9", "label": "标清设计稿", "width": 960, "height": 540, "tag": "标清", "desc": "较轻量的 540p 画布，适合快速草稿"},
    {"id": "laptop", "ratio": "16:10", "label": "笔记本屏幕", "width": 1280, "height": 800, "tag": "16:10", "desc": "常见 16:10 笔记本 / 平板横屏"},
    {"id": "classic", "ratio": "4:3", "label": "经典比例", "width": 640, "height": 480, "tag": "4:3", "desc": "复古显示器、老式游戏界面"},
    {"id": "ultrawide", "ratio": "21:9", "label": "超宽屏", "width": 1680, "height": 720, "tag": "带鱼屏", "desc": "超宽游戏界面 / 电影感布局"},
    {"id": "square", "ratio": "1:1", "label": "方形画布", "width": 720, "height": 720, "tag": "1:1", "desc": "头像、启动图、方形卡片"},
    {"id": "portrait", "ratio": "9:16", "label": "竖屏画布 · 9:16", "width": 540, "height": 960, "tag": "9:16", "desc": "手机竖屏界面、信息流与窄窗口布局"},
    {"id": "portrait34", "ratio": "3:4", "label": "办公竖屏", "width": 900, "height": 1200, "tag": "3:4", "desc": "电子书、竖版海报与办公平板界面"},
    {"id": "portrait12", "ratio": "1:2", "label": "细长竖屏", "width": 720, "height": 1440, "tag": "1:2", "desc": "长图、活动页与超窄竖向界面"},
    {"id": "wide2", "ratio": "2:1", "label": "双倍宽屏", "width": 1600, "height": 800, "tag": "2:1", "desc": "超宽桌面、双栏对比与横向状态板"},
    {"id": "cinema235", "ratio": "2.35:1", "label": "宽银幕电影", "width": 1880, "height": 800, "tag": "2.35:1", "desc": "2.35:1 宽银幕比例，适合横向标题与分镜"},
    {"id": "cinema185", "ratio": "1.85:1", "label": "标准电影画幅", "width": 1480, "height": 800, "tag": "1.85:1", "desc": "1.85:1 标准电影比例，兼顾宽度与高度"},
    {"id": "mc3", "ratio": "16:9", "label": "Minecraft · GUI 3", "width": 640, "height": 360, "tag": "MC", "desc": "1080p 屏幕，GUI 缩放 3 时的虚拟坐标"},
    {"id": "mc4", "ratio": "16:9", "label": "Minecraft · GUI 4", "width": 480, "height": 270, "tag": "MC", "desc": "1080p 屏幕，GUI 缩放 4 时的虚拟坐标"},
    {"id": "mc720", "ratio": "16:9", "label": "Minecraft · 720p / GUI 3", "width": 427, "height": 240, "tag": "MC", "desc": "720p 屏幕，GUI 缩放 3 时的经典尺寸"},
]


def new_id(prefix: str = "n") -> str:
    """短的稳定格式随机 ID，例如 n_k3f9a2c1。"""
    alphabet = string.ascii_lowercase + string.digits
    return f"{prefix}_{''.join(random.choice(alphabet) for _ in range(8))}"


def deep_copy(value):
    return copy.deepcopy(value)


def normalise_slot_grid(raw) -> dict | None:
    """校验可选的物品格格阵配置；没有这个对象返回 None。只做纯数据钳制，不依赖 Qt。"""
    if not isinstance(raw, dict):
        return None
    def number(value, default, low, high, integer=False):
        if isinstance(value, bool):
            return default
        try:
            out = float(value)
        except (TypeError, ValueError):
            return default
        if not math.isfinite(out):
            return default
        out = max(low, min(high, out))
        return int(round(out)) if integer else round(out, 2)

    rows = number(raw.get("rows", SLOT_GRID_DEFAULT["rows"]), SLOT_GRID_DEFAULT["rows"], 1, SLOT_GRID_MAX_ROWS, True)
    cols = number(raw.get("cols", SLOT_GRID_DEFAULT["cols"]), SLOT_GRID_DEFAULT["cols"], 1, SLOT_GRID_MAX_COLS, True)
    if rows * cols > SLOT_GRID_MAX_CELLS:
        cols = max(1, min(cols, SLOT_GRID_MAX_CELLS // rows))
    fixed_raw = raw.get("fixedSize", SLOT_GRID_DEFAULT["fixedSize"])
    fixed = bool(fixed_raw) if isinstance(fixed_raw, (bool, int)) else SLOT_GRID_DEFAULT["fixedSize"]
    return {
        "rows": rows, "cols": cols,
        "gap": number(raw.get("gap", SLOT_GRID_DEFAULT["gap"]), SLOT_GRID_DEFAULT["gap"], 0, SLOT_GRID_GAP_MAX, True),
        "fixedSize": fixed,
        "cellWidth": number(raw.get("cellWidth", SLOT_GRID_DEFAULT["cellWidth"]), SLOT_GRID_DEFAULT["cellWidth"],
                            SLOT_GRID_CELL_MIN, SLOT_GRID_CELL_MAX),
        "cellHeight": number(raw.get("cellHeight", SLOT_GRID_DEFAULT["cellHeight"]), SLOT_GRID_DEFAULT["cellHeight"],
                             SLOT_GRID_CELL_MIN, SLOT_GRID_CELL_MAX),
    }


def slot_grid_rects(width: float, height: float, grid: dict) -> list[tuple[float, float, float, float]]:
    """把物品格的 frame 均分成 rows×cols 个同尺寸格子；返回每格局部 (x,y,w,h)。

    固定尺寸时 frame 是由行列与格子大小算出来的；非固定时 frame 不变、格子等比铺满。
    间距在极小 frame 下按可用空间收窄，避免出现负宽高。
    """
    try:
        rows, cols = max(1, int(grid.get("rows", 1))), max(1, int(grid.get("cols", 1)))
        gap = max(0.0, float(grid.get("gap", 0) or 0))
    except (TypeError, ValueError):
        rows, cols, gap = 1, 1, 0.0
    w, h = max(1.0, float(width)), max(1.0, float(height))
    gx = min(gap, max(0.0, (w - cols) / (cols - 1))) if cols > 1 else 0.0
    gy = min(gap, max(0.0, (h - rows) / (rows - 1))) if rows > 1 else 0.0
    cw, ch = (w - gx * (cols - 1)) / cols, (h - gy * (rows - 1)) / rows
    return [(round(col * (cw + gx), 4), round(row * (ch + gy), 4), round(cw, 4), round(ch, 4))
            for row in range(rows) for col in range(cols)]


def slot_grid_outer_size(cols: int, rows: int, gap: int | float, cell_width: float, cell_height: float) -> tuple[float, float]:
    """固定格子大小时，给定行列/间距/单格尺寸计算外框宽高。"""
    cols, rows, gap = max(1, int(cols)), max(1, int(rows)), float(gap)
    return (round(cols * float(cell_width) + (cols - 1) * gap, 2),
            round(rows * float(cell_height) + (rows - 1) * gap, 2))


def fit_slot_grid_to_size(grid: dict, width: float, height: float) -> dict:
    """固定格子大小时，拖动外框：按目标宽高吸附到最接近的整列/整行数量并返回新尺寸。"""
    cols, rows = int(grid["cols"]), int(grid["rows"])
    gap = float(grid["gap"])
    cw, ch = float(grid["cellWidth"]), float(grid["cellHeight"])
    def nearest(target, cell):
        return max(1, int(math.floor((float(target) + gap) / (cell + gap) + 0.5)))
    new_cols = min(SLOT_GRID_MAX_COLS, nearest(width, cw))
    new_rows = min(SLOT_GRID_MAX_ROWS, nearest(height, ch))
    if new_cols * new_rows > SLOT_GRID_MAX_CELLS:
        new_cols = max(1, min(new_cols, SLOT_GRID_MAX_CELLS // new_rows))
    new_w, new_h = slot_grid_outer_size(new_cols, new_rows, gap, cw, ch)
    return {"rows": new_rows, "cols": new_cols, "width": new_w, "height": new_h}


def create_node(node_type: str, overrides: dict | None = None) -> dict:
    """按默认值创建一个完整节点；overrides 可覆盖任意字段。"""
    if node_type not in TYPE_META:
        raise ValueError(f"未知的节点类型：{node_type}")
    overrides = copy.deepcopy(overrides or {})
    node = {
        "id": overrides.pop("id", None) or new_id("n"),
        "type": node_type,
        "name": overrides.pop("name", TYPE_META[node_type]["label"]),
        "frame": {**DEFAULT_FRAME[node_type], **overrides.pop("frame", {})},
        "constraints": {"h": "left", "v": "top", **overrides.pop("constraints", {})},
        "visible": overrides.pop("visible", True),
        "locked": overrides.pop("locked", False),
        "lockAspect": overrides.pop("lockAspect", node_type == "slot"),
        "note": overrides.pop("note", ""),
        "rotation": overrides.pop("rotation", 0),
        "style": {**copy.deepcopy(DEFAULT_STYLE[node_type]), **overrides.pop("style", {})},
        "props": {**copy.deepcopy(DEFAULT_PROPS[node_type]), **overrides.pop("props", {})},
    }
    return node


def create_screen(width: int = 1920, height: int = 1080, name: str | None = None) -> dict:
    screen = copy.deepcopy(DEFAULT_SCREEN)
    screen["width"] = int(width)
    screen["height"] = int(height)
    screen["name"] = name or f"{ratio_label(width, height)} · 自定义画布"
    return screen


def ratio_label(width: int, height: int) -> str:
    """把尺寸折算成人能一眼看懂的屏幕比例。"""
    if not width or not height:
        return "自定义"
    r = float(width) / float(height)
    common = [(16 / 9, "16:9"), (16 / 10, "16:10"), (4 / 3, "4:3"), (21 / 9, "21:9"),
              (1.0, "1:1"), (9 / 16, "9:16"), (3 / 2, "3:2"), (32 / 9, "32:9"),
              (47 / 20, "2.35:1"), (37 / 20, "1.85:1"), (2.0, "2:1"), (3 / 4, "3:4"), (1 / 2, "1:2")]
    for value, label in common:
        if abs(r - value) < 0.013:
            return label
    g = math.gcd(int(width), int(height)) or 1
    return f"{int(width) // g}:{int(height) // g}"


def mix_hex(color_a: str, color_b: str, t: float) -> str:
    """混合两个十六进制颜色，用来给渐变开关生成一个合理的默认结束色。"""
    def rgb(value: str, fallback=(20, 28, 40)):
        value = value.strip().lstrip("#")
        if len(value) in (3, 4):
            value = "".join(ch * 2 for ch in value)
        if len(value) not in (6, 8):
            return fallback
        try:
            return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return fallback
    a, b = rgb(color_a), rgb(color_b)
    out = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return "#{:02x}{:02x}{:02x}".format(*out)
