# -*- coding: utf-8 -*-
"""布局数据模型（纯 Python，不依赖 Qt，可在命令行里单测 / 给 AI 直接调用）。

数据格式：format = "cuihom.ui-layout", version = 1
字段说明见《UI界面编辑器规则或文档/布局文件格式.md》。
"""
from __future__ import annotations

import copy
import json
import math
import re
from datetime import datetime

from . import catalog as C
from . import pixel_art

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
MAX_NODES = 1000
MIN_SIZE = 8

STYLE_NUMBER_LIMITS = {
    "gradientAngle": (0, 360, False),
    "borderWidth": (0, 24, False),
    "radius": (0, 1000000, False),
    "padding": (0, 200, False),
    "opacity": (0, 100, False),
}
PROP_NUMBER_LIMITS = {
    "titleSize": (6, 300, False), "subtitleSize": (6, 200, False),
    "fontSize": (6, 300, False), "labelSize": (6, 200, False),
    "letterSpacing": (-10, 100, False), "lineHeight": (0.6, 4, False),
    "fontWeight": (100, 900, True), "value": (0, 100, False),
    "textOffsetX": (-20000, 20000, False), "textOffsetY": (-20000, 20000, False),
    "titleOffsetX": (-20000, 20000, False), "titleOffsetY": (-20000, 20000, False),
    "subtitleOffsetX": (-20000, 20000, False), "subtitleOffsetY": (-20000, 20000, False),
    "labelOffsetX": (-20000, 20000, False), "labelOffsetY": (-20000, 20000, False),
    "valueOffsetX": (-20000, 20000, False), "valueOffsetY": (-20000, 20000, False),
    "glyphOffsetX": (-20000, 20000, False), "glyphOffsetY": (-20000, 20000, False),
    "glyphSize": (0, 1000, False), "countOffsetX": (-20000, 20000, False), "countOffsetY": (-20000, 20000, False),
    "countSize": (0, 1000, False),
    "itemGap": (0, 500, False), "contentPadding": (0, 400, False),
    "scrollY": (0, 10000000, False), "scrollbarWidth": (2, 80, False), "scrollbarGap": (0, 240, False),
    "scrollbarRadius": (0, 80, False), "scrollbarThumbHeight": (0, 10000000, False),
    "scrollbarMinThumb": (4, 4000, False), "scrollbarBorderWidth": (0, 24, False),
    "scrollbarOffsetX": (-20000, 20000, False), "scrollbarOffsetY": (-20000, 20000, False),
    "contentOpacity": (0, 100, False), "backgroundOpacity": (0, 100, False),
}

# v1.6.3：模块内嵌文字的坐标微调属于可选字段；旧工程未设置时不凭空写入，保持原序列化完全不变。
EMBEDDED_TEXT_OFFSETS = {
    "panel": ("titleOffsetX", "titleOffsetY", "subtitleOffsetX", "subtitleOffsetY"),
    "button": ("textOffsetX", "textOffsetY"),
    "progress": ("labelOffsetX", "labelOffsetY", "valueOffsetX", "valueOffsetY"),
    "slider": ("labelOffsetX", "labelOffsetY"),
    "slot": ("glyphOffsetX", "glyphOffsetY", "glyphSize", "countOffsetX", "countOffsetY", "countSize"),
}


class LayoutError(ValueError):
    """导入 / 读取布局文件时的可读错误。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def is_color(value, allow_empty=False) -> bool:
    if not isinstance(value, str):
        return False
    if allow_empty and value == "":
        return True
    return bool(HEX_RE.match(value.strip()))


def _number(value, default, low=None, high=None, integer=False):
    if isinstance(value, bool) or value is None:
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    if integer:
        num = int(round(num))
    if low is not None and num < low:
        num = low
    if high is not None and num > high:
        num = high
    return num


def clean_number(value, low=None, high=None, integer=False, default=0):
    """给界面 / 模型用的数字整理：整数值不带小数点。"""
    num = _number(value, default, low, high, integer)
    if isinstance(num, float) and num.is_integer():
        return int(num)
    if isinstance(num, float):
        return round(num, 3)
    return num


def _str(value, default="", limit=20000) -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        value = str(value)
    return value[:limit]


def _normalise_style(node_type: str, raw_style) -> dict:
    defaults = copy.deepcopy(C.DEFAULT_STYLE[node_type])
    if not isinstance(raw_style, dict):
        return defaults
    out = {}
    for key, default in defaults.items():
        value = raw_style.get(key, default)
        if key in C.COLOR_STYLE_KEYS:
            allow_empty = key == "fill2"
            out[key] = _str(value, default, 16).strip() if is_color(value, allow_empty) else default
            if key != "fill2" and out[key] == "":
                out[key] = default
        elif key in ("bevel", "shadow"):
            out[key] = bool(value) if isinstance(value, (bool, int)) else default
        elif key == "corner":
            out[key] = value if value in {item[0] for item in C.CORNER_CHOICES} else default
        elif key == "bevelStyle":
            out[key] = value if value in {item[0] for item in C.BEVEL_STYLE_CHOICES} else default
        elif key == "knobStyle":
            out[key] = value if value in {item[0] for item in C.THUMB_STYLE_CHOICES} else default
        elif key in STYLE_NUMBER_LIMITS:
            lo, hi, integer = STYLE_NUMBER_LIMITS[key]
            out[key] = clean_number(value, lo, hi, integer, default)
        else:
            out[key] = copy.deepcopy(default)
    if node_type in ("progress", "shape") and isinstance(raw_style, dict):
        for key in ("bevel", "bevelStyle"):
            if key not in raw_style:
                out.pop(key, None)
    return out


def _normalise_props(node_type: str, raw_props) -> dict:
    defaults = copy.deepcopy(C.DEFAULT_PROPS[node_type])
    if not isinstance(raw_props, dict):
        return defaults
    out = {}
    for key, default in defaults.items():
        value = raw_props.get(key, default)
        if key in C.COLOR_PROP_KEYS:
            out[key] = value.strip() if is_color(value) else default
        elif key in PROP_NUMBER_LIMITS:
            lo, hi, integer = PROP_NUMBER_LIMITS[key]
            out[key] = clean_number(value, lo, hi, integer, default)
        elif key == "fontFamily":
            out[key] = value if value in {item[0] for item in C.FONT_CHOICES} else default
        elif key == "align":
            choices = {item[0] for item in C.ALIGN_CHOICES.get(node_type, [("left", "")])}
            out[key] = value if value in choices else default
        elif key == "valign":
            choices = {item[0] for item in C.VALIGN_CHOICES}
            out[key] = value if value in choices else default
        elif key == "shape":
            out[key] = value if value in C.SHAPE_KEYS else default
        elif key == "fit":
            out[key] = value if value in ("contain", "cover", "fill") else default
        elif key == "scrollbarSide":
            out[key] = value if value in {item[0] for item in C.SCROLLBAR_SIDE_CHOICES} else default
        elif key == "scrollbarThumbStyle":
            out[key] = value if value in {item[0] for item in C.THUMB_STYLE_CHOICES} else default
        elif key == "assetId":
            out[key] = value if isinstance(value, str) and value in pixel_art.ASSETS else ""
        elif key == "count":
            if value is None or value == "":
                out[key] = None
            else:
                parsed = _number(value, None, 1, 99999, True)
                out[key] = int(parsed) if parsed is not None else None
        elif key in ("showHeader", "divider", "showLabel", "showValue", "italic", "showScrollbar"):
            out[key] = bool(value) if isinstance(value, (bool, int)) else default
        elif key == "suffix":
            out[key] = _str(value, default, 8)
        elif key == "src":
            out[key] = _str(value, default, 30_000_000)
        elif key == "glyph":
            out[key] = _str(value, default, 4)
        elif key == "icon":
            out[key] = _str(value, default, 12)
        elif key == "hotkey":
            out[key] = _str(value, default, 24)
        elif key in ("action", "tooltip", "alt"):
            out[key] = _str(value, default, 200)
        else:
            out[key] = _str(value, default, 20000)
    # v1.6.3：内嵌文字坐标/独立字号可按需出现在任意文本型模块上；缺省使用各绘制器的原始布局。
    for key in EMBEDDED_TEXT_OFFSETS.get(node_type, ()):
        if key in raw_props:
            lo, hi, integer = PROP_NUMBER_LIMITS[key]
            out[key] = clean_number(raw_props.get(key), lo, hi, integer, 0)
    # 长页的背景与内容可分别调透明度。缺省 100%，旧工程不凭空多字段；PNG / SVG 共用这两个值。
    if node_type == "scroll":
        for key in ("contentOpacity", "backgroundOpacity"):
            if key in raw_props:
                lo, hi, integer = PROP_NUMBER_LIMITS[key]
                out[key] = clean_number(raw_props.get(key), lo, hi, integer, 100)
        # 内部滚动锚定：只在底部内嵌模块被拖小时保留原滚动范围，滚回真实内容后自动清除。
        if "scrollHold" in raw_props:
            out["scrollHold"] = clean_number(raw_props.get("scrollHold"), 0, 10000000, False, 0)
    # v1.4.0：可选物品格阵配置。只有原始对象带 slotGrid 才保留；普通物品格不会凭空多字段。
    if node_type == "slot" and isinstance(raw_props.get("slotGrid"), dict):
        grid = C.normalise_slot_grid(raw_props.get("slotGrid"))
        if grid is not None:
            out["slotGrid"] = grid
    if node_type == "image" and "shape" not in raw_props:
        out.pop("shape", None)
    return out


def _normalise_frame(raw_frame, node_type: str) -> dict:
    source = C.DEFAULT_FRAME[node_type]
    if not isinstance(raw_frame, dict):
        raw_frame = {}
    return {
        "x": clean_number(raw_frame.get("x", source["x"]), -100000, 100000, False, source["x"]),
        "y": clean_number(raw_frame.get("y", source["y"]), -100000, 100000, False, source["y"]),
        "width": clean_number(raw_frame.get("width", source["width"]), MIN_SIZE, 20000, False, source["width"]),
        "height": clean_number(raw_frame.get("height", source["height"]), MIN_SIZE, 20000, False, source["height"]),
    }


def normalise_node(raw_node, seen_ids: set | None = None) -> dict:
    if not isinstance(raw_node, dict):
        raise LayoutError("节点必须是 JSON 对象。")
    node_type = raw_node.get("type")
    if node_type not in C.TYPE_META:
        raise LayoutError(f"不支持的节点类型：{node_type!r}。可用类型：{', '.join(C.TYPE_ORDER)}")
    seen_ids = seen_ids if seen_ids is not None else set()

    node_id = raw_node.get("id")
    if not isinstance(node_id, str) or not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", node_id) or node_id in seen_ids:
        node_id = C.new_id("n")
        while node_id in seen_ids:
            node_id = C.new_id("n")
    seen_ids.add(node_id)

    raw_constraints = raw_node.get("constraints") if isinstance(raw_node.get("constraints"), dict) else {}
    h = raw_constraints.get("h", "left")
    v = raw_constraints.get("v", "top")
    constraints = {
        "h": h if h in ("left", "center", "right", "stretch") else "left",
        "v": v if v in ("top", "middle", "bottom", "stretch") else "top",
    }
    name = _str(raw_node.get("name"), "", 80).strip() or C.TYPE_META[node_type]["label"]
    node = {
        "id": node_id,
        "type": node_type,
        "name": name,
        "frame": _normalise_frame(raw_node.get("frame"), node_type),
        "constraints": constraints,
        "visible": bool(raw_node.get("visible", True)),
        "locked": bool(raw_node.get("locked", False)),
        "lockAspect": bool(raw_node.get("lockAspect", node_type == "slot")),
        "note": _str(raw_node.get("note"), "", 4000),
        "style": _normalise_style(node_type, raw_node.get("style")),
        "props": _normalise_props(node_type, raw_node.get("props")),
    }
    if "rotation" in raw_node:
        node["rotation"] = clean_number(raw_node.get("rotation"), -360, 360, False, 0)
    # v1.6.4：可选的内嵌关系。只有普通模块可以写 parentId；引用必须指向同一文档的长页节点。
    # 旧工程没有此字段，不凭空添加；normalise_document 会清掉悬空引用和长页套长页。
    parent_id = raw_node.get("parentId")
    if node_type != "scroll" and isinstance(parent_id, str) and re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", parent_id) and parent_id != node_id:
        node["parentId"] = parent_id
    # 可选组合关系：同一 groupId 的多个模块在编辑时作为一个整体选择/移动。它不是父子层级，
    # 不改变节点自身坐标、类型或样式；旧工程没有该字段时不凭空写入。
    group_id = raw_node.get("groupId")
    if isinstance(group_id, str) and re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", group_id) and group_id != node_id:
        node["groupId"] = group_id
    return node


def _normalise_background(raw) -> dict:
    defaults = copy.deepcopy(C.DEFAULT_BACKGROUND)
    if not isinstance(raw, dict):
        return defaults
    bg_type = raw.get("type", defaults["type"])
    if bg_type not in ("gradient", "solid", "transparent"):
        bg_type = defaults["type"]
    out = {"type": bg_type}
    for key in ("from", "to"):
        value = raw.get(key, defaults[key])
        out[key] = value.strip() if is_color(value) else defaults[key]
    out["angle"] = clean_number(raw.get("angle", defaults["angle"]), 0, 360, False, defaults["angle"])
    image = raw.get("image", "")
    out["image"] = _str(image, "", 30_000_000) if isinstance(image, str) else ""
    out["imageOpacity"] = clean_number(raw.get("imageOpacity", 100), 0, 100, False, 100)
    # v1.3.0：背景图片适配。缺失/非法回到 cover，旧工程保持“等比铺满裁切”旧观感。
    image_fit = raw.get("imageFit", defaults["imageFit"])
    out["imageFit"] = image_fit if isinstance(image_fit, str) and image_fit in {key for key, _label in C.BG_IMAGE_FIT_CHOICES} else defaults["imageFit"]
    return out


def normalise_screen(raw) -> dict:
    if not isinstance(raw, dict):
        raise LayoutError("布局缺少 screen（屏幕画布）信息。")
    width = clean_number(raw.get("width"), 64, 8192, True, default=None)
    height = clean_number(raw.get("height"), 64, 8192, True, default=None)
    if not width or not height:
        raise LayoutError("screen.width / screen.height 必须是 64 到 8192 之间的整数。")
    name = _str(raw.get("name"), "", 60).strip() or f"{C.ratio_label(width, height)} · 画布"
    return {
        "name": name,
        "width": int(width),
        "height": int(height),
        "background": _normalise_background(raw.get("background")),
        "grid": int(clean_number(raw.get("grid"), 1, 128, True, 8)),
    }


def _normalise_meta(raw, *, new: bool = False) -> dict:
    defaults = {
        "name": "未命名布局", "description": "", "useCase": "", "author": "",
        "language": "zh-CN", "createdAt": now_iso(), "updatedAt": now_iso(),
    }
    if not isinstance(raw, dict):
        raw = {}
    stamp = now_iso()
    out = {
        "name": _str(raw.get("name"), defaults["name"], 120).strip() or defaults["name"],
        "description": _str(raw.get("description"), "", 4000),
        "useCase": _str(raw.get("useCase"), "", 1000),
        "author": _str(raw.get("author"), "", 80),
        "language": _str(raw.get("language"), "zh-CN", 20),
        "createdAt": _str(raw.get("createdAt"), stamp, 40),
        "updatedAt": _str(raw.get("updatedAt"), stamp, 40),
    }
    if new:
        out["createdAt"] = out["updatedAt"] = stamp
    return out


def normalise_document(raw) -> dict:
    """校验并补全一份布局，返回规范化的新字典；不合法时抛 LayoutError。"""
    if not isinstance(raw, dict):
        raise LayoutError("布局文件的根节点必须是 JSON 对象。")
    if raw.get("format") != C.FORMAT:
        raise LayoutError(f"这不是布置工坊布局文件（format 应为 {C.FORMAT!r}）。")
    version = raw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise LayoutError("version 必须是正整数。")
    if version > C.FORMAT_VERSION:
        raise LayoutError(f"这份布局的版本是 {version}，当前程序只认识 {C.FORMAT_VERSION}。请升级布置工坊。")
    raw_nodes = raw.get("nodes")
    if not isinstance(raw_nodes, list):
        raise LayoutError("布局缺少 nodes 数组。")
    if len(raw_nodes) > MAX_NODES:
        raise LayoutError(f"节点数量超过上限 {MAX_NODES}。请拆分工程或删除部分模块。")
    seen = set()
    nodes = [normalise_node(item, seen) for item in raw_nodes]
    by_id = {node["id"]: node for node in nodes}
    for node in nodes:
        parent_id = node.get("parentId")
        if parent_id is not None:
            if by_id.get(parent_id, {}).get("type") != "scroll" or by_id[parent_id]["id"] == node["id"]:
                node.pop("parentId", None)
            else:
                # v1.7.0：旧稿按当前旋转外接框收回顶部/左右边；未旋转时仍是 X∈[0,正文宽-W]、Y≥0。
                # 顶层模块的负坐标语义不变；本身放不进正文的固定在最靠左的可见位置。
                clamp_embedded_frame(node, by_id[parent_id])
    _clean_group_memberships(nodes)
    return {
        "format": C.FORMAT,
        "version": C.FORMAT_VERSION,
        "meta": _normalise_meta(raw.get("meta")),
        "screen": normalise_screen(raw.get("screen")),
        "nodes": nodes,
    }


def create_blank_document(name: str = "未命名布局") -> dict:
    stamp = now_iso()
    return {
        "format": C.FORMAT,
        "version": C.FORMAT_VERSION,
        "meta": {
            "name": name, "description": "", "useCase": "", "author": "",
            "language": "zh-CN", "createdAt": stamp, "updatedAt": stamp,
        },
        "screen": copy.deepcopy(C.DEFAULT_SCREEN),
        "nodes": [],
    }


# --------------------------------------------------------------------------- 物品格拉伸格阵（v1.4.0）
def get_slot_grid(node: dict) -> dict | None:
    """返回物品格的可选格阵配置（规范副本）；普通物品格返回 None。"""
    if not isinstance(node, dict) or node.get("type") != "slot":
        return None
    return C.normalise_slot_grid(node.get("props", {}).get("slotGrid"))


def enable_slot_grid(node: dict, rows: int | None = None, cols: int | None = None, gap: int | None = None) -> bool:
    """把单个物品格拉伸为同尺寸格阵。固定单格尺寸取原 frame 宽高，外框按行列扩大。"""
    if not isinstance(node, dict) or node.get("type") != "slot" or get_slot_grid(node) is not None:
        return False
    f = node["frame"]
    cw = max(C.SLOT_GRID_CELL_MIN, min(C.SLOT_GRID_CELL_MAX, float(f["width"])))
    ch = max(C.SLOT_GRID_CELL_MIN, min(C.SLOT_GRID_CELL_MAX, float(f["height"])))
    raw = {"rows": C.SLOT_GRID_DEFAULT["rows"] if rows is None else rows,
           "cols": C.SLOT_GRID_DEFAULT["cols"] if cols is None else cols,
           "gap": C.SLOT_GRID_DEFAULT["gap"] if gap is None else gap,
           "fixedSize": True, "cellWidth": round(cw, 2), "cellHeight": round(ch, 2)}
    grid = C.normalise_slot_grid(raw)
    w, h = C.slot_grid_outer_size(grid["cols"], grid["rows"], grid["gap"], grid["cellWidth"], grid["cellHeight"])
    node["props"]["slotGrid"] = grid
    f["width"], f["height"] = w, h
    return True


def update_slot_grid(node: dict, **changes) -> bool:
    """修改行列/间距/是否固定单格尺寸；固定时自动保持外框=行列×单格+间距。"""
    grid = get_slot_grid(node)
    if grid is None:
        return False
    f = node["frame"]
    before = (copy.deepcopy(grid), copy.deepcopy(f))
    if changes.get("fixedSize") is True and not grid["fixedSize"]:
        # 从“随外框拉伸”重新开启固定时，锁住当前实际显示的单格尺寸，不跳回旧值。
        cell = C.slot_grid_rects(float(f["width"]), float(f["height"]), grid)[0]
        grid["cellWidth"], grid["cellHeight"] = round(cell[2], 2), round(cell[3], 2)
    merged = dict(grid)
    for key in ("rows", "cols", "gap", "fixedSize"):
        if key in changes:
            merged[key] = changes[key]
    grid = C.normalise_slot_grid(merged)
    node["props"]["slotGrid"] = grid
    if grid["fixedSize"]:
        w, h = C.slot_grid_outer_size(grid["cols"], grid["rows"], grid["gap"], grid["cellWidth"], grid["cellHeight"])
        f["width"] = clean_number(w, MIN_SIZE, 20000, False, f["width"])
        f["height"] = clean_number(h, MIN_SIZE, 20000, False, f["height"])
    return (grid != before[0]) or (f != before[1])


def stretch_slot_grid_to_frame(node: dict, width: float | None = None, height: float | None = None) -> bool:
    """固定格子大小时把目标外框宽高吸附为整列/整行；返回是否改变。"""
    grid = get_slot_grid(node)
    if grid is None or not grid["fixedSize"]:
        return False
    f = node["frame"]
    target_w = float(f["width"] if width is None else width)
    target_h = float(f["height"] if height is None else height)
    fit = C.fit_slot_grid_to_size(grid, target_w, target_h)
    changed = (grid["cols"], grid["rows"]) != (fit["cols"], fit["rows"])
    grid["cols"], grid["rows"] = fit["cols"], fit["rows"]
    if (float(f["width"]), float(f["height"])) != (fit["width"], fit["height"]):
        changed = True
    node["props"]["slotGrid"] = grid
    f["width"], f["height"] = fit["width"], fit["height"]
    return changed


def reset_slot_grid(node: dict) -> bool:
    """取消格阵，回到一个格子；取当前实际单格大小，原样式/内容不变。"""
    grid = get_slot_grid(node)
    if grid is None:
        return False
    f = node["frame"]
    cell = C.slot_grid_rects(float(f["width"]), float(f["height"]), grid)[0]
    f["width"], f["height"] = round(cell[2], 2), round(cell[3], 2)
    node["props"].pop("slotGrid", None)
    return True


def explode_slot_grid(doc: dict, node_id: str) -> list[str]:
    """把格阵拆成每格一个独立 slot 节点（同样式/内容/尺寸）；超节点上限则不动。"""
    for i, node in enumerate(doc["nodes"]):
        if node["id"] != node_id:
            continue
        grid = get_slot_grid(node)
        if grid is None:
            return []
        f = node["frame"]
        cells = C.slot_grid_rects(float(f["width"]), float(f["height"]), grid)
        if len(doc["nodes"]) - 1 + len(cells) > MAX_NODES:
            return []
        copies = []
        for j, (cx, cy, cw, ch) in enumerate(cells):
            item = copy.deepcopy(node)
            item["id"] = C.new_id("n")
            item["name"] = f'{node["name"]} · {j + 1:02d}'[:80]
            item["frame"].update({"x": clean_number(float(f["x"]) + cx, -100000, 100000),
                                  "y": clean_number(float(f["y"]) + cy, -100000, 100000),
                                  "width": clean_number(cw, MIN_SIZE, 20000, False),
                                  "height": clean_number(ch, MIN_SIZE, 20000, False)})
            item["props"].pop("slotGrid", None)
            copies.append(item)
        doc["nodes"][i:i + 1] = copies
        return [item["id"] for item in copies]
    return []


def snapshot(doc: dict) -> dict:
    return copy.deepcopy(doc)


def get_node(doc: dict, node_id: str):
    for node in doc.get("nodes", []):
        if node.get("id") == node_id:
            return node
    return None


def selected_nodes(doc: dict, ids) -> list:
    wanted = set(ids)
    return [node for node in doc.get("nodes", []) if node.get("id") in wanted]


def node_parent_id(node: dict | None) -> str | None:
    """返回内嵌长页的 id；普通顶层节点返回 None。"""
    value = node.get("parentId") if isinstance(node, dict) else None
    return value if isinstance(value, str) and value else None


def top_level_nodes(doc: dict) -> list[dict]:
    """画布直属图层（不含长页内嵌内容），保持文档顺序。"""
    return [node for node in doc.get("nodes", []) if not node_parent_id(node)]


def scroll_children(doc: dict, parent_id: str, *, visible_only: bool = False) -> list[dict]:
    """某个长页的直接内嵌模块，文档顺序即内容内的前后层级。"""
    return [node for node in doc.get("nodes", [])
            if node_parent_id(node) == parent_id and (not visible_only or node.get("visible", True))]


def scroll_text_column(props: dict, width, height) -> tuple[float, float]:
    """v1.6.9：长页正文文字列的局部左缘与净宽（与 painting.scroll_metrics 同一公式）。

    仅依赖 props/尺寸，供不加载 Qt 的模型校验和画布内嵌模块横向边界共用。
    """
    w, h = max(1.0, float(width)), max(1.0, float(height))
    pad = max(0.0, min(float(props.get("contentPadding", 16) or 0), min(w, h) / 2 - 1))
    if not bool(props.get("showScrollbar", True)):
        return pad, max(1.0, w - pad * 2)
    gap = max(0.0, float(props.get("scrollbarGap", 8) or 0))
    bar_w = max(2.0, float(props.get("scrollbarWidth", 8) or 8))
    bar_w = max(2.0, min(bar_w, max(2.0, w - pad * 2 - gap - 12.0)))
    side = props.get("scrollbarSide", "right") if props.get("scrollbarSide", "right") in ("left", "right") else "right"
    offset_x = float(props.get("scrollbarOffsetX", 0) or 0)
    base_x = (pad + offset_x) if side == "left" else (w - pad - bar_w + offset_x)
    track_x = max(0.0, min(w - bar_w, base_x))
    left_w = max(0.0, min(w - pad, track_x - gap) - pad)
    right_start = max(pad, track_x + bar_w + gap)
    right_w = max(0.0, w - pad - right_start)
    use_right = right_w > left_w or (abs(right_w - left_w) < 0.001 and side == "left")
    return (right_start, max(1.0, right_w)) if use_right else (pad, max(1.0, left_w))


def embedded_rotated_half_extents(width, height, rotation=0) -> tuple[float, float]:
    """旋转后外接框的半宽/半高（frame 中心不变，角度顺时针）。"""
    rad = math.radians(float(rotation or 0))
    c, s = abs(math.cos(rad)), abs(math.sin(rad))
    c, s = 0.0 if c < 1e-12 else c, 0.0 if s < 1e-12 else s
    hw, hh = max(1.0, float(width)) / 2, max(1.0, float(height)) / 2
    return hw * c + hh * s, hw * s + hh * c


def embedded_x_bounds(parent: dict, child_width, child_height=None, rotation=0) -> tuple[float, float]:
    """内嵌模块 frame.x 的可达范围：旋转后的真实外接框须留在父长页正文横向视口内。

    frame.x 是未旋转矩形左上角；旋转后外接框左右各伸出 hx，因此范围需扣除 hx。
    转斜后可以略微负 X / 超旧右界来让外接框恰好贴边；外接框比正文还宽时固定 frame.x=0。
    """
    f = parent["frame"]
    _, body_w = scroll_text_column(parent["props"], f["width"], f["height"])
    w = max(1.0, float(child_width))
    hx = w / 2 if child_height is None else embedded_rotated_half_extents(w, child_height, rotation)[0]
    x_min = hx - w / 2
    x_max = body_w - hx - w / 2
    if x_max < x_min:
        pin = max(0.0, body_w / 2 - w / 2)
        return pin, pin
    return x_min, x_max


def embedded_y_minimum(child: dict) -> float:
    """内嵌模块 frame.y 的下界：旋转外接框最上沿不能越过正文顶部。"""
    f = child["frame"]
    _, hy = embedded_rotated_half_extents(f["width"], f["height"], child.get("rotation", 0))
    return hy - float(f["height"]) / 2


def clamp_embedded_frame(node: dict, parent: dict | None) -> bool:
    """按当前旋转/宽高把内嵌节点收进可抓取范围；返回是否改动。"""
    if parent is None:
        return False
    f = node["frame"]
    x_min, x_max = embedded_x_bounds(parent, f["width"], f["height"], node.get("rotation", 0))
    x = max(x_min, min(x_max, float(f["x"])))
    y = max(embedded_y_minimum(node), float(f["y"]))
    if x == float(f["x"]) and y == float(f["y"]):
        return False
    f["x"], f["y"] = x, y
    return True


def subtree_ids(doc: dict, ids) -> list[str]:
    """所选节点及其内嵌子模块；删除/复制长页时不能丢下孤儿。"""
    wanted = set(ids)
    wanted.update(node["id"] for node in doc.get("nodes", []) if node_parent_id(node) in wanted)
    return [node["id"] for node in doc.get("nodes", []) if node["id"] in wanted]


# ---------------------------------------------------------------------------
# 组合（平级逻辑编组，不新增可见节点）
# ---------------------------------------------------------------------------

def _clean_group_memberships(nodes: list[dict]) -> None:
    """去掉不足两个成员或跨坐标层级的 groupId；只清理组合标记，不动模块内容。"""
    by_group: dict[str, list[dict]] = {}
    for node in nodes:
        group_id = node.get("groupId")
        if isinstance(group_id, str) and group_id:
            by_group.setdefault(group_id, []).append(node)
    broken = {group_id for group_id, members in by_group.items()
              if len(members) < 2 or len({node_parent_id(node) for node in members}) != 1}
    if not broken:
        return
    for node in nodes:
        if node.get("groupId") in broken:
            node.pop("groupId", None)


def group_members(doc: dict, group_id: str) -> list[dict]:
    """按绘制顺序返回同一组合的全部节点。"""
    if not group_id:
        return []
    return [node for node in doc.get("nodes", []) if node.get("groupId") == group_id]


def expand_group_ids(doc: dict, ids) -> list[str]:
    """把选区中的任一组合成员补成完整组合；保留原输入顺序，再追加组内其他成员。"""
    nodes = doc.get("nodes", [])
    valid = {node["id"] for node in nodes}
    out = []
    for item in ids or []:
        if item in valid and item not in out:
            out.append(item)
    group_ids = {node.get("groupId") for node in nodes if node["id"] in out and node.get("groupId")}
    if group_ids:
        for node in nodes:
            if node.get("groupId") in group_ids and node["id"] not in out:
                out.append(node["id"])
    return out


def group_nodes(doc: dict, ids) -> str | None:
    """把同一层级的多个模块组成一个整体，返回新 groupId。

    已属于组合的成员会带同组伙伴一起并入新组合（不支持嵌套组合）。若所选本来就恰好
    是同一个完整组合则不修改并返回 None；不在同一父级/不足两个节点时抛出 ValueError。
    """
    expanded = set(expand_group_ids(doc, ids))
    selected = [node for node in doc.get("nodes", []) if node["id"] in expanded]
    if len(selected) < 2:
        raise ValueError("至少选择两个同一层级的模块才能组合。")
    if len({node_parent_id(node) for node in selected}) != 1:
        raise ValueError("只能组合同一层级的模块：画布模块与长页内嵌模块不能混在一个组合里。")
    common = {node.get("groupId") for node in selected}
    if len(common) == 1 and next(iter(common)) is not None:
        return None
    existing = {node["id"] for node in doc.get("nodes", [])}
    group_id = C.new_id("g")
    while group_id in existing or any(node.get("groupId") == group_id for node in doc.get("nodes", [])):
        group_id = C.new_id("g")
    for node in selected:
        node["groupId"] = group_id
    return group_id


def ungroup_nodes(doc: dict, ids) -> bool:
    """取消所选节点涉及的组合；返回是否移除了至少一个组合标记。"""
    valid = set(ids or [])
    group_ids = {node.get("groupId") for node in doc.get("nodes", [])
                 if node["id"] in valid and node.get("groupId")}
    if not group_ids:
        return False
    changed = False
    for node in doc.get("nodes", []):
        if node.get("groupId") in group_ids:
            node.pop("groupId", None)
            changed = True
    return changed


def embed_nodes(doc: dict, ids, parent_id: str, left: float, top: float) -> bool:
    """把画布顶层的普通模块/完整组合一起移入长页正文，保留彼此相对位置和 groupId。

    left/top 是这组模块包围盒左上角在长页正文内容坐标中的位置。长页自身或已内嵌的
    模块不能再次嵌入；调用方负责先把 left/top 放进正文可见宽度。返回是否移动成功。
    """
    parent = get_node(doc, parent_id)
    if parent is None or parent.get("type") != "scroll" or node_parent_id(parent):
        return False
    nodes = selected_nodes(doc, expand_group_ids(doc, ids))
    if not nodes or any(node.get("type") == "scroll" or node_parent_id(node) for node in nodes):
        return False
    min_x = min(node["frame"]["x"] for node in nodes)
    min_y = min(node["frame"]["y"] for node in nodes)
    for node in nodes:
        node["parentId"] = parent_id
        node["frame"]["x"] = clean_number(left + node["frame"]["x"] - min_x, -100000, 100000)
        node["frame"]["y"] = clean_number(top + node["frame"]["y"] - min_y, -100000, 100000)
        clamp_embedded_frame(node, parent)
    return True


def rotated_corners(frame: dict, rotation) -> list[tuple[float, float]]:
    x, y, w, h = (float(frame[k]) for k in ("x", "y", "width", "height"))
    angle = float(rotation or 0)
    if not angle:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    cx, cy = x + w / 2, y + h / 2
    return [(cx + dx * cos - dy * sin, cy + dx * sin + dy * cos)
            for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def selection_bounds(doc: dict, ids) -> dict | None:
    nodes = [n for n in selected_nodes(doc, ids) if n.get("visible", True)]
    if not nodes:
        nodes = selected_nodes(doc, ids)
    if not nodes:
        return None
    corners = [point for n in nodes for point in rotated_corners(n["frame"], n.get("rotation", 0))]
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def fully_enclosed_top_level_ids(doc: dict, bounds: dict) -> list[str]:
    """返回完全落在画布矩形内的顶层可见模块；部分相交、仅贴边或越界的都不算。

    旋转模块按旋转后的四角判断。组合以一个整体判断：所有成员都完整框入才选中，
    只框住组内一部分成员时整组都不算；只处理没有 parentId 的顶层模块，不把长页
    内嵌子模块的页面坐标当作画布坐标。
    """
    left, top = float(bounds["x"]), float(bounds["y"])
    right, bottom = left + float(bounds["width"]), top + float(bounds["height"])
    eps = 1e-6
    nodes = doc.get("nodes", [])

    def inside(node: dict) -> bool:
        return all(left - eps <= x <= right + eps and top - eps <= y <= bottom + eps
                   for x, y in rotated_corners(node["frame"], node.get("rotation", 0)))

    complete_groups: set[str] = set()
    examined: set[str] = set()
    for node in nodes:
        group_id = node.get("groupId")
        if not group_id or group_id in examined:
            continue
        examined.add(group_id)
        members = group_members(doc, group_id)
        if (len(members) >= 2
                and all(not n.get("parentId") and n.get("visible", True) and inside(n) for n in members)):
            complete_groups.add(group_id)

    chosen = set()
    for node in nodes:
        if node.get("parentId") or not node.get("visible", True):
            continue
        group_id = node.get("groupId")
        if group_id:
            if group_id in complete_groups:
                chosen.add(node["id"])
        elif inside(node):
            chosen.add(node["id"])
    return [node["id"] for node in nodes if node["id"] in chosen]


# ---------------------------------------------------------------------------
# 编辑操作（都直接修改传入的 doc；界面层负责快照 / 撤销）
# ---------------------------------------------------------------------------

def delete_nodes(doc: dict, ids) -> list:
    # 删除长页会连同其内嵌页面内容一起删除；一次撤销整体恢复。
    wanted = set(subtree_ids(doc, ids))
    doc["nodes"] = [n for n in doc["nodes"] if n["id"] not in wanted]
    _clean_group_memberships(doc["nodes"])
    return [n["id"] for n in doc["nodes"]]


def nudge_nodes(doc: dict, ids, dx: float, dy: float) -> None:
    wanted = set(ids)
    for node in doc["nodes"]:
        if node["id"] in wanted and not node.get("locked", False):
            x = clean_number(node["frame"]["x"] + dx, -100000, 100000)
            y = clean_number(node["frame"]["y"] + dy, -100000, 100000)
            parent = get_node(doc, node_parent_id(node) or "")
            if parent is not None:
                # v1.7.0：方向键微调后按旋转外接框收回正文顶部/左右视口。
                node["frame"]["x"], node["frame"]["y"] = x, y
                clamp_embedded_frame(node, parent)
            else:
                node["frame"]["x"], node["frame"]["y"] = x, y


def duplicate_nodes(doc: dict, ids, offset: float = 16) -> list:
    wanted = set(expand_group_ids(doc, ids))
    selected = [node["id"] for node in doc["nodes"] if node["id"] in wanted]
    members = set(subtree_ids(doc, selected))
    id_map = {node["id"]: C.new_id("n") for node in doc["nodes"] if node["id"] in members}
    group_counts = {}
    for node in doc["nodes"]:
        if node["id"] in members and node.get("groupId"):
            group_counts[node["groupId"]] = group_counts.get(node["groupId"], 0) + 1
    group_ids = {old: C.new_id("g") for old, count in group_counts.items() if count >= 2}
    copies = []
    selected_copies = []
    for node in list(doc["nodes"]):
        if node["id"] not in members:
            continue
        new_node = copy.deepcopy(node)
        new_node["id"] = id_map[node["id"]]
        new_node["name"] = (node["name"] + " 副本")[:80]
        if node.get("groupId") in group_ids:
            new_node["groupId"] = group_ids[node["groupId"]]
        else:
            new_node.pop("groupId", None)
        if node_parent_id(node) in id_map:
            # 长页副本里的子模块：跟随新长页，保留在页面内的相对位置。
            new_node["parentId"] = id_map[node_parent_id(node)]
        else:
            new_node["frame"]["x"] = clean_number(new_node["frame"]["x"] + offset, -100000, 100000)
            new_node["frame"]["y"] = clean_number(new_node["frame"]["y"] + offset, -100000, 100000)
        copies.append(new_node)
        if node["id"] in wanted:
            selected_copies.append(new_node["id"])
    doc["nodes"].extend(copies)
    return selected_copies


def copy_payload(doc: dict, ids) -> dict | None:
    nodes = selected_nodes(doc, expand_group_ids(doc, ids))
    if not nodes:
        return None
    roots = [n for n in nodes if not node_parent_id(n)]
    bounds = selection_bounds(doc, [n["id"] for n in roots]) if roots else selection_bounds(doc, ids)
    if not bounds:
        return None
    saved = []
    for node_id in subtree_ids(doc, [n["id"] for n in nodes]):
        node = get_node(doc, node_id)
        if node is None:
            continue
        item = copy.deepcopy(node)
        if not node_parent_id(node):
            # 顶层节点保存为相对所选组合左上角的坐标；子模块继续用相对于父长页的页面坐标。
            item["frame"]["x"] = clean_number(node["frame"]["x"] - bounds["x"])
            item["frame"]["y"] = clean_number(node["frame"]["y"] - bounds["y"])
        saved.append(item)
    return {"origin": [bounds["x"], bounds["y"]], "nodes": saved}


def paste_payload(doc: dict, payload: dict, cascade: int = 0) -> list:
    if not payload or not payload.get("nodes"):
        return []
    saved_nodes = payload["nodes"]
    delta = 18 * (cascade + 1)
    id_map = {saved["id"]: C.new_id("n") for saved in saved_nodes}
    group_counts = {}
    for saved in saved_nodes:
        if saved.get("groupId"):
            group_counts[saved["groupId"]] = group_counts.get(saved["groupId"], 0) + 1
    group_ids = {old: C.new_id("g") for old, count in group_counts.items() if count >= 2}
    new_ids = []
    for saved in saved_nodes:
        item = copy.deepcopy(saved)
        old_id = item["id"]
        item["id"] = id_map[old_id]
        if saved.get("groupId") in group_ids:
            item["groupId"] = group_ids[saved["groupId"]]
        else:
            item.pop("groupId", None)
        parent_id = node_parent_id(item)
        if parent_id in id_map:
            # 复制出的子模块挂到新的父长页副本下，保持页面内坐标。
            item["parentId"] = id_map[parent_id]
        elif parent_id and get_node(doc, parent_id) is not None:
            # 只复制了长页里的若干子模块：仍放回原长页，稍微错开。
            item["frame"]["x"] = clean_number(item["frame"]["x"] + delta, -100000, 100000)
            item["frame"]["y"] = clean_number(item["frame"]["y"] + delta, -100000, 100000)
        else:
            item.pop("parentId", None)
            item["frame"]["x"] = clean_number(item["frame"]["x"] + payload.get("origin", [0, 0])[0] + delta, -100000, 100000)
            item["frame"]["y"] = clean_number(item["frame"]["y"] + payload.get("origin", [0, 0])[1] + delta, -100000, 100000)
        doc["nodes"].append(item)
        new_ids.append(item["id"])
    return new_ids


def reorder_nodes(doc: dict, ids, direction: int) -> bool:
    """direction：+1 上移一层，-1 下移一层。nodes 末尾是最顶层。"""
    if direction not in (-1, 1):
        return False
    wanted = set(ids)
    nodes = doc["nodes"]
    changed = False
    indices = [i for i, n in enumerate(nodes) if n["id"] in wanted]
    if direction > 0:
        indices.reverse()
    for i in indices:
        j = i + direction
        if 0 <= j < len(nodes) and nodes[j]["id"] not in wanted:
            nodes[i], nodes[j] = nodes[j], nodes[i]
            changed = True
    return changed


def set_constraints(doc: dict, ids, axis: str, value: str) -> bool:
    if axis == "h" and value not in ("left", "center", "right", "stretch"):
        return False
    if axis == "v" and value not in ("top", "middle", "bottom", "stretch"):
        return False
    changed = False
    wanted = set(ids)
    for node in doc["nodes"]:
        if node["id"] in wanted and node["constraints"].get(axis) != value:
            node["constraints"][axis] = value
            changed = True
    return changed


def align_nodes(doc: dict, ids, mode: str, to_canvas: bool = False) -> bool:
    """对齐。to_canvas=True 且只选一个时，同时把对应约束更新成同一方向。"""
    nodes = selected_nodes(doc, ids)
    movable = [n for n in nodes if not n.get("locked", False)]
    if not movable:
        return False
    if to_canvas:
        ref = {"x": 0, "y": 0, "width": doc["screen"]["width"], "height": doc["screen"]["height"]}
    else:
        bounds = selection_bounds(doc, ids)
        if not bounds:
            return False
        ref = bounds
    single_to_canvas = to_canvas and len(nodes) == 1
    for node in movable:
        f = node["frame"]
        if mode == "left":
            f["x"] = ref["x"]
            if single_to_canvas:
                node["constraints"]["h"] = "left"
        elif mode == "hcenter":
            f["x"] = clean_number(ref["x"] + (ref["width"] - f["width"]) / 2)
            if single_to_canvas:
                node["constraints"]["h"] = "center"
        elif mode == "right":
            f["x"] = clean_number(ref["x"] + ref["width"] - f["width"])
            if single_to_canvas:
                node["constraints"]["h"] = "right"
        elif mode == "top":
            f["y"] = ref["y"]
            if single_to_canvas:
                node["constraints"]["v"] = "top"
        elif mode == "vcenter":
            f["y"] = clean_number(ref["y"] + (ref["height"] - f["height"]) / 2)
            if single_to_canvas:
                node["constraints"]["v"] = "middle"
        elif mode == "bottom":
            f["y"] = clean_number(ref["y"] + ref["height"] - f["height"])
            if single_to_canvas:
                node["constraints"]["v"] = "bottom"
        else:
            return False
    return True


def distribute_nodes(doc: dict, ids, axis: str) -> bool:
    """水平 / 垂直等间距分布（需至少 3 个未锁定模块）。"""
    nodes = [n for n in selected_nodes(doc, ids) if not n.get("locked", False)]
    if len(nodes) < 3 or axis not in ("h", "v"):
        return False
    pos_key, size_key = ("x", "width") if axis == "h" else ("y", "height")
    nodes.sort(key=lambda n: (n["frame"][pos_key], n["frame"][pos_key] + n["frame"][size_key] / 2))
    start = nodes[0]["frame"][pos_key]
    end = max(n["frame"][pos_key] + n["frame"][size_key] for n in nodes)
    total = sum(n["frame"][size_key] for n in nodes)
    gap = (end - start - total) / (len(nodes) - 1)
    cursor = start
    for node in nodes:
        node["frame"][pos_key] = clean_number(cursor)
        cursor += node["frame"][size_key] + gap
    return True


def instantiate_nodes(template_nodes, doc: dict, cascade_step: int = 0, center_constraints: bool = True) -> list:
    """把模板里的相对坐标节点实例化到画布中央，返回新节点列表（未加入 doc）。"""
    if not template_nodes:
        return []
    source = copy.deepcopy(template_nodes)
    source_group_counts = {}
    for item in source:
        if item.get("groupId"):
            source_group_counts[item["groupId"]] = source_group_counts.get(item["groupId"], 0) + 1
    group_ids = {old: C.new_id("g") for old, count in source_group_counts.items() if count >= 2}
    roots = [n for n in source if not node_parent_id(n)] or source
    min_x = min(n["frame"]["x"] for n in roots)
    min_y = min(n["frame"]["y"] for n in roots)
    bw = max(n["frame"]["x"] + n["frame"]["width"] for n in roots) - min_x
    bh = max(n["frame"]["y"] + n["frame"]["height"] for n in roots) - min_y
    sw, sh = doc["screen"]["width"], doc["screen"]["height"]
    offset = (cascade_step % 7) * 14
    bx = (sw - bw) / 2 + offset
    by = (sh - bh) / 2 + offset
    if bw + 16 <= sw:
        bx = max(8, min(bx, sw - bw - 8))
    else:
        bx = 8
    if bh + 16 <= sh:
        by = max(8, min(by, sh - bh - 8))
    else:
        by = 8
    out = []
    id_map = {}
    for item in source:
        node = normalise_node(item, set(n["id"] for n in out))
        # 模板内的节点（或组合）统一生成新 id，避免重复；内嵌子模块稍后重映射到新父长页。
        old_id = item.get("id") if isinstance(item.get("id"), str) else node["id"]
        id_map[old_id] = C.new_id("n")
        node["id"] = id_map[old_id]
        if node.get("groupId") in group_ids:
            node["groupId"] = group_ids[node["groupId"]]
        else:
            node.pop("groupId", None)
        if not node_parent_id(node):
            node["frame"]["x"] = clean_number(bx + node["frame"]["x"] - min_x, -100000, 100000)
            node["frame"]["y"] = clean_number(by + node["frame"]["y"] - min_y, -100000, 100000)
        if center_constraints and not node_parent_id(node):
            node["constraints"] = {"h": "center", "v": "middle"}
        out.append(node)
    by_new_id = {n["id"]: n for n in out}
    for node in out:
        parent_id = node_parent_id(node)
        if parent_id is not None:
            new_parent = id_map.get(parent_id)
            if new_parent and by_new_id.get(new_parent, {}).get("type") == "scroll":
                node["parentId"] = new_parent
            else:
                node.pop("parentId", None)
    return out


def relative_nodes(doc: dict, ids) -> tuple[list, dict] | tuple[None, None]:
    """把选中的节点转成相对组合模板（左上角归零，取消画布约束）；内嵌关系随父长页保留。"""
    payload = copy_payload(doc, ids)
    if not payload:
        return None, None
    nodes = []
    id_map = {}
    group_counts = {}
    for item in payload["nodes"]:
        if item.get("groupId"):
            group_counts[item["groupId"]] = group_counts.get(item["groupId"], 0) + 1
    group_ids = {old: C.new_id("g") for old, count in group_counts.items() if count >= 2}
    for item in payload["nodes"]:
        old_id = item["id"]
        item["id"] = C.new_id("n")
        id_map[old_id] = item["id"]
        item["constraints"] = {"h": "left", "v": "top"}
        if item.get("groupId") in group_ids:
            item["groupId"] = group_ids[item["groupId"]]
        else:
            item.pop("groupId", None)
        nodes.append(item)
    for item in nodes:
        parent_id = node_parent_id(item)
        if parent_id is not None:
            if parent_id in id_map:
                item["parentId"] = id_map[parent_id]
            else:
                item.pop("parentId", None)
    roots = [n for n in nodes if not node_parent_id(n)]
    bounds = {"width": max(n["frame"]["x"] + n["frame"]["width"] for n in roots),
              "height": max(n["frame"]["y"] + n["frame"]["height"] for n in roots)}
    return nodes, bounds


def _scale_style(node: dict, scale: float) -> None:
    style = node["style"]
    for key in ("borderWidth", "radius", "padding"):
        if key in style:
            val = style[key] * scale
            if key == "borderWidth" and style.get(key, 0) > 0:
                val = max(1, val)
            style[key] = clean_number(round(val, 2))
    props = node["props"]
    for key in ("titleSize", "subtitleSize", "fontSize", "labelSize"):
        if key in props:
            props[key] = clean_number(max(6, round(props[key] * scale, 2)))


def rebase_for_screen(doc: dict, width: int, height: int, name: str | None = None) -> dict:
    """把画布改为 width×height。

    · 宽高比相同 → 整个布局等比缩放（换分辨率不会跑位）。
    · 宽高比不同 → 按每个模块的 constraints 归位 / 拉伸。
    """
    width, height = int(width), int(height)
    old_w, old_h = doc["screen"]["width"], doc["screen"]["height"]
    if width == old_w and height == old_h and not name:
        return copy.deepcopy(doc)
    out = copy.deepcopy(doc)
    dw, dh = width - old_w, height - old_h
    same_ratio = abs((old_w / old_h) - (width / height)) < 0.012
    if same_ratio:
        sx, sy = width / old_w, height / old_h
        for node in out["nodes"]:
            f = node["frame"]
            f["x"] = clean_number(f["x"] * sx, -100000, 100000)
            f["y"] = clean_number(f["y"] * sy, -100000, 100000)
            f["width"] = clean_number(max(MIN_SIZE, f["width"] * sx), MIN_SIZE, 20000)
            f["height"] = clean_number(max(MIN_SIZE, f["height"] * sy), MIN_SIZE, 20000)
            if abs(sx - sy) < 0.02:
                _scale_style(node, (sx + sy) / 2)
        out["screen"]["grid"] = max(1, int(round(out["screen"]["grid"] * (sx + sy) / 2)))
    else:
        for node in out["nodes"]:
            if node_parent_id(node):
                # 内嵌页面内容跟随父长页排版；不按画布响应约束单独移动或拉伸。
                continue
            f = node["frame"]
            h, v = node["constraints"].get("h"), node["constraints"].get("v")
            if h == "center":
                f["x"] = clean_number(f["x"] + dw / 2, -100000, 100000)
            elif h == "right":
                f["x"] = clean_number(f["x"] + dw, -100000, 100000)
            elif h == "stretch":
                f["width"] = clean_number(max(MIN_SIZE, f["width"] + dw), MIN_SIZE, 20000)
            if v == "middle":
                f["y"] = clean_number(f["y"] + dh / 2, -100000, 100000)
            elif v == "bottom":
                f["y"] = clean_number(f["y"] + dh, -100000, 100000)
            elif v == "stretch":
                f["height"] = clean_number(max(MIN_SIZE, f["height"] + dh), MIN_SIZE, 20000)
    out["screen"]["width"] = width
    out["screen"]["height"] = height
    out["screen"]["name"] = name or f"{C.ratio_label(width, height)} · 自定义画布"
    return out


# ---------------------------------------------------------------------------
# 给 AI 的交接说明
# ---------------------------------------------------------------------------

_CONSTRAINT_ZH = {
    "h": {"left": "靠左（保持左边距）", "center": "居中（保持中心）", "right": "靠右（保持右边距）", "stretch": "拉伸（随画布变宽）"},
    "v": {"top": "靠上（保持上边距）", "middle": "居中（保持中心）", "bottom": "靠下（保持下边距）", "stretch": "拉伸（随画布变高）"},
}


def _describe_content(node: dict) -> str:
    node_type = node["type"]
    p = node["props"]
    if node_type == "panel":
        bits = [f'标题："{p["title"]}"']
        if p.get("subtitle"):
            bits.append(f'副标题："{p["subtitle"]}"')
        bits.append(f'标题区{"显示" if p.get("showHeader") else "隐藏"}，{"居中" if p.get("align") == "center" else "靠左"}')
        if p.get("icon"):
            bits.append(f'图标字符：{p["icon"]}')
        return "；".join(bits) + "。"
    if node_type == "button":
        bits = [f'按钮文字："{p["label"]}"']
        if p.get("icon"):
            bits.append(f'图标字符：{p["icon"]}')
        if p.get("hotkey"):
            bits.append(f'按键提示（键帽标注，不是实际热键实现）：{p["hotkey"]}')
        if p.get("action"):
            bits.append(f'动作语义：{p["action"]}')
        if p.get("tooltip"):
            bits.append(f'提示："{p["tooltip"]}"')
        bits.append("文字居中" if p.get("align") == "center" else "文字靠左")
        return "；".join(bits) + "。"
    if node_type == "label":
        return (f'文字："{p["text"]}"；字号 {p["fontSize"]}；粗细 {p["fontWeight"]}；'
                f'水平 {p["align"]}，垂直 {p["valign"]}。')
    if node_type == "slot":
        asset = pixel_art.asset_name(p.get("assetId", "")) or "无像素图标"
        bits = [f'物品：{asset}（assetId={p.get("assetId") or "空"}）']
        if p.get("count") is not None:
            bits.append(f'数量角标：{p["count"]}')
        if p.get("glyph"):
            bits.append(f'字符备用：{p["glyph"]}')
        grid = C.normalise_slot_grid(p.get("slotGrid"))
        if grid:
            bits.append(f'拉伸为同尺寸物品格阵：{grid["rows"]}行×{grid["cols"]}列共{grid["rows"] * grid["cols"]}格，'
                        f'间距{grid["gap"]}px，单格固定尺寸={grid["cellWidth"]}×{grid["cellHeight"]}px（{"固定" if grid["fixedSize"] else "随外框拉伸"}）；'
                        "每格重复相同槽位样式/图标/角标，由一个节点绘制；需要各自独立内容时在软件内拆成独立格子")
        return "；".join(bits) + "。"
    if node_type == "image":
        src = "已嵌入本地图片（base64）" if p.get("src") else "尚未选择图片"
        shape = dict(C.SHAPE_CHOICES).get(p.get("shape", "rect"), "矩形")
        return f'alt="{p.get("alt", "")}"；显示方式={p.get("fit")}；裁剪形状={shape}；{src}。'
    if node_type in ("progress", "slider"):
        bits = [f'{"滑块" if node_type == "slider" else "进度"} {p["value"]}{p.get("suffix", "%")}']
        if p.get("label"):
            bits.append(f'标签："{p["label"]}"')
        bits.append(f'显示标签={"是" if p.get("showLabel") else "否"}，显示数值={"是" if p.get("showValue") else "否"}')
        return "；".join(bits) + "。"
    if node_type == "shape":
        shape = dict(C.SHAPE_CHOICES).get(p.get("shape", "rect"), "矩形")
        return f'形状：{shape}，矢量色块。'
    if node_type == "scroll":
        lines = str(p.get("content", "") or "").splitlines()
        opacity = ""
        if p.get("contentOpacity", 100) != 100:
            opacity += f'；内容透明度 {p.get("contentOpacity", 100)}%'
        if p.get("backgroundOpacity", 100) != 100:
            opacity += f'；背景透明度 {p.get("backgroundOpacity", 100)}%（ PNG/SVG 同样生效）'
        return (f'可滚轮浏览的长页：标题："{p.get("title", "")}"；副标题："{p.get("subtitle", "")}"；'
                f'正文 {len(lines)} 个段落，每行一条并自动换行；当前纵向滚动 {p.get("scrollY", 0)} px{opacity}；'
                f'右侧滚动条{"显示" if p.get("showScrollbar") else "隐藏"}，宽 {p.get("scrollbarWidth", 8)} px，'
                f'滑块高度{"自动按内容比例" if not float(p.get("scrollbarThumbHeight", 0) or 0) else str(p.get("scrollbarThumbHeight")) + " px" }。')
    return ""


def _describe_style(node: dict) -> str:
    s = node["style"]
    bits = []
    if "fill" in s:
        fill = s["fill"]
        if s.get("fill2"):
            fill += f' → {s["fill2"]}（{s.get("gradientAngle", 180)}° 渐变）'
        bits.append(f"填充 {fill}")
    if "track" in s:
        bits.append(f'轨道 {s["track"]}')
    if s.get("borderWidth", 0) > 0:
        bits.append(f'边框 {s["border"]} / {s["borderWidth"]}px')
    if s.get("corner") == "square":
        bits.append("直角（四边方正）")
    elif s.get("radius"):
        bits.append(("切角 " if s.get("corner") == "cut" else "圆角 ") + str(s["radius"]) + "px")
    if s.get("bevel"):
        mode = s.get("bevelStyle", "soft")
        bits.append({ "raised": "凸起边线（原版硬边高光）", "recessed": "凹入边线（原版槽位）" }.get(mode, "凸起边线"))
    if s.get("shadow"):
        bits.append("投影")
    if s.get("opacity", 100) != 100:
        bits.append(f'不透明度 {s["opacity"]}%')
    if s.get("padding"):
        bits.append(f'内边距 {s["padding"]}px')
    p = node["props"]
    if "textColor" in p:
        bits.append(f'文字 {p["textColor"]} / {p.get("fontSize", 15)}px / {p.get("fontWeight", 600)}')
    if "titleColor" in p:
        bits.append(f'标题 {p["titleColor"]} / {p.get("titleSize", 20)}px / {p.get("fontWeight", 700)}；副标题 {p.get("subtitleColor")}')
    if "color" in p:
        bits.append(f'文字 {p["color"]} / {p.get("fontSize", 16)}px / {p.get("fontWeight", 500)}；行高 {p.get("lineHeight", 1.4)}')
    if "labelColor" in p:
        bits.append(f'标签 {p["labelColor"]} / {p.get("labelSize", 12)}px')
    return "，".join(bits) + "。" if bits else "默认。"


def build_ai_brief(doc: dict, *, include_json: bool = True, pretty_json: str | None = None) -> str:
    """生成 Markdown 交接文档（默认带完整 JSON）。

    对话框预览可用 include_json=False 只取轻量摘要；pretty_json 可传入已序列化好的
    同一份 JSON，避免说明页与 JSON 页各自重复序列化大工程里内嵌的图片。
    """
    meta, screen = doc["meta"], doc["screen"]
    w, h = screen["width"], screen["height"]
    nodes = doc["nodes"]
    bg = screen["background"]
    if bg["type"] == "gradient":
        bg_text = f'渐变 {bg["from"]} → {bg["to"]}，{bg["angle"]}°'
    elif bg["type"] == "solid":
        bg_text = f'纯色 {bg["from"]}'
    else:
        bg_text = "透明底色（没有背景图片/模块的地方导出 PNG 时保留透明通道）"
    if bg.get("image"):
        fit_labels = dict(C.BG_IMAGE_FIT_CHOICES)
        fit_label = fit_labels.get(bg.get("imageFit", "cover"), fit_labels["cover"])
        bg_text += f'；另叠加自定义背景图片（不透明度 {bg.get("imageOpacity", 100)}%，显示方式：{fit_label}；图片已内嵌 dataURL，位于所有节点后方）'
    json_hint = ("下面的 JSON 可以被程序直接读取或重新导入。" if include_json
                 else "下面先说明用途、画布、节点和约定；完整 JSON 见「布局 JSON」页，或用复制/导出获取。")
    lines = [
        f'# UI 布局交接说明 · {meta["name"]}',
        "",
        f"> 由「布置工坊」导出 · `cuihom.ui-layout` 格式 v1。{json_hint}",
        "",
        "## 1. 用途与目标",
        f'- 工程名称：{meta["name"]}',
        f'- 用途：{meta.get("useCase") or "（未填写）"}',
        f'- 简介：{meta.get("description") or "（未填写）"}',
        f'- 作者：{meta.get("author") or "（未填写）"}',
        "",
        "## 2. 屏幕画布",
        f'- 画布：{screen["name"]}，{w} × {h}（{C.ratio_label(w, h)}），单位是设计像素。',
        "- 坐标系：原点 (0,0) 在左上角，x 向右增大，y 向下增大；frame 的 x/y 是模块左上角坐标。",
        f"- 背景：{bg_text}。网格 {screen['grid']}px（仅编辑器参考，不参与导出）。",
        "- 响应规则：换比例时，constraints.h ∈ left/center/right/stretch 决定水平保持左边距、居中、保持右边距或随画布拉伸；constraints.v ∈ top/middle/bottom/stretch 同理。相同比例换分辨率时整个布局等比缩放。",
        "",
        "## 3. 模块清单（按视觉阅读顺序：从上到下、从左到右）",
    ]
    indexed = list(enumerate(nodes))
    ordered = sorted(indexed, key=lambda pair: (round(pair[1]["frame"]["y"] / 24), pair[1]["frame"]["x"]))
    visible = [(i, n) for i, n in ordered if n.get("visible", True)]
    if not visible:
        lines.append("")
        lines.append("（画布为空白，还没有模块。）")
    for seq, (layer_index, node) in enumerate(visible, start=1):
        f = node["frame"]
        p = node["props"]
        label = C.TYPE_META[node["type"]]["label"]
        lines += ["", f'### {seq}. {node["name"]} · {label} (`{node["id"]}`)',
                  f'- 位置与尺寸：x={f["x"]}，y={f["y"]}，width={f["width"]}，height={f["height"]}，rotation={node.get("rotation", 0)}°；在 nodes 数组中第 {layer_index + 1} 层（由底到顶，数字越大越靠上）。',
                  f'- 对齐约束：水平={_CONSTRAINT_ZH["h"][node["constraints"]["h"]]}；垂直={_CONSTRAINT_ZH["v"][node["constraints"]["v"]]}；锁定宽高比={"是" if node.get("lockAspect") else "否"}。',
                  f'- 内容：{_describe_content(node)}',
                  f'- 样式要点：{_describe_style(node)}']
        if node.get("groupId"):
            lines.append(f'- 所属组合：`{node["groupId"]}`（同组节点是一个整体；不是父子节点，坐标仍各自独立）。')
        if node.get("locked"):
            lines.append("- 状态：已锁定（编辑器中不可拖动）。")
        if node.get("note"):
            lines.append(f'- 设计 / 交互说明：{node["note"]}')
    if len(visible) != len(nodes):
        lines += ["", f'> 另有 {len(nodes) - len(visible)} 个隐藏模块只在 JSON 中保留，导出图片不显示。']
    counts = {}
    for node in nodes:
        counts[node["type"]] = counts.get(node["type"], 0) + 1
    summary = "、".join(f'{C.TYPE_META[t]["label"]} {counts[t]} 个' for t in C.TYPE_ORDER if t in counts) or "暂无模块"
    lines += ["", "## 4. 统计与修改约定",
              f"- 共 {len(nodes)} 个模块：{summary}。",
              "- 要改文字、颜色、尺寸：优先修改对应节点的 props / style / frame；要新增模块：往 nodes 末尾加一个符合字段约定的节点。",
              "- 修改后请保持 format、version、节点 id 唯一；颜色用 #RRGGBB 或 #RRGGBBAA；fontFamily 取 sans / serif / mono。",
              "- 若你的环境能运行 Python，可以调用 `app.model.normalise_document(doc)` 校验，再用 `app.painting.DocumentRenderer.render_to_image` 导出预览图。"]
    if any(node.get("groupId") for node in nodes):
        lines.append("- 组合：相同 groupId 的节点属于同一组合（例如一个按钮的背景、图标、文字），删除、复制、移动或整体理解时应一起处理；它不是父子层级，不改变坐标或绘制顺序，取消组合只需删除这些节点的 groupId。")
    if include_json:
        if pretty_json is None:
            pretty_json = json.dumps(doc, ensure_ascii=False, indent=2)
        lines += ["", "## 5. 完整布局 JSON", "", "```json", pretty_json, "```", ""]
    else:
        lines += ["", "> 这里是交接说明摘要。完整布局 JSON 在「布局 JSON」页；「复制 AI 说明」与「导出 .md」仍包含说明和完整 JSON。", ""]
    return "\n".join(lines)


def _compact_clip(value, limit: int) -> str:
    """精简交接用：把长文字压成可读前缀；只影响这份副本，不改工程。"""
    text = str(value)
    limit = max(8, int(limit))
    return text if len(text) <= limit else text[:max(1, limit - 1)] + "…"


def _compact_value(value, max_text: int):
    """递归裁剪过长字符串，避免把大段正文或 base64 再塞进精简交接。"""
    if isinstance(value, str):
        return _compact_clip(value, max_text)
    if isinstance(value, list):
        return [_compact_value(item, max_text) for item in value]
    if isinstance(value, dict):
        return {key: _compact_value(item, max_text) for key, item in value.items()}
    return value


def _compact_scope(doc: dict, selected_ids) -> tuple[list[dict], str]:
    """返回交接范围。selected_ids=None 表示全工程；否则包含整组、选中项及其内嵌子节点。"""
    nodes = doc["nodes"]
    if selected_ids is None:
        return list(nodes), f"整个工程（{len(nodes)} 个节点）"
    requested = list(selected_ids)
    valid = {node["id"] for node in nodes}
    wanted = {item for item in requested if item in valid}
    if not wanted:
        raise ValueError("没有有效的选中节点，不能生成仅选中区域的精简交接。")
    # 组合不能只交接一半；选中任一成员时整组带上。长页内嵌子节点也随父节点一起交接。
    changed = True
    while changed:
        changed = False
        group_ids = {node.get("groupId") for node in nodes
                     if node["id"] in wanted and node.get("groupId")}
        for node in nodes:
            if node["id"] in wanted:
                continue
            if node.get("parentId") in wanted or (node.get("groupId") and node.get("groupId") in group_ids):
                wanted.add(node["id"])
                changed = True
    chosen = [node for node in nodes if node["id"] in wanted]
    return chosen, f"仅选中区域（含内嵌子节点）+ 自动带上完整组合：请求 {len([x for x in requested if x in valid])} 个，实列 {len(chosen)}/{len(nodes)} 个节点"


def build_ai_compact(doc: dict, *, selected_ids=None, max_note: int = 120,
                     max_text: int = 180, max_meta: int = 360) -> str:
    """给 AI 的省 token 精简交接。

    两条路径互补，且都不会修改传入的 doc：
    - 传入 selected_ids：只交接所选节点及其内嵌子节点，给出精简的 JSON Lines
      差异字段（含 props/style），可直接做局部修改。
    - 不传选区：给全工程概览 + 节点索引（id、类型、名称、位置、短备注），不展开
      属性/样式，先让 AI 定位；要改哪个节点，就选中它再生成一次。
    """
    meta, screen = doc["meta"], doc["screen"]
    nodes, scope = _compact_scope(doc, selected_ids)
    detailed = selected_ids is not None
    has_groups = any(node.get("groupId") for node in nodes)
    counts = {}
    for node in nodes:
        counts[node["type"]] = counts.get(node["type"], 0) + 1
    summary = "、".join(f'{C.TYPE_META[t]["label"]} {counts[t]}' for t in C.TYPE_ORDER if t in counts) or "无节点"
    bg = screen["background"]
    if bg["type"] == "gradient":
        bg_text = f'渐变 {bg["from"]}→{bg["to"]} {bg["angle"]}°'
    elif bg["type"] == "solid":
        bg_text = f'纯色 {bg["from"]}'
    else:
        bg_text = "透明"
    if bg.get("image"):
        bg_text += "；另有内嵌背景图（dataURL 已省略）"
    lines = [
        "# 布置工坊 · 精简 AI 交接（省 token）",
        "",
        "> **首要规则：只复刻界面样式，不还原参考图的内容。** 非 UI 素材用色块/骨架占位，不要重画插画/头像/缩略图。",
        ("> 本稿只列所选节点编辑所需信息：**未出现的字段=默认值，未列出的节点不要改**；完整内容再按 id 定点读取原工程。" if detailed else
         "> 本稿是全工程定位索引：**不含样式/属性**。先按 id/名称确定目标，再在画布选中目标生成精简交接；不要默认把整份 JSON 送入模型。"),
        "",
        "## 1. 工程与范围",
        f'- 工程：{meta["name"]}',
        f'- 用途：{_compact_clip(meta.get("useCase") or "（未填写）", max_meta)}',
        f'- 说明：{_compact_clip(meta.get("description") or "（未填写）", max_meta)}',
        f'- 画布：{screen["width"]} × {screen["height"]}，背景 {bg_text}。',
        f'- 交接范围：{scope}。',
        f'- 本稿节点：{len(nodes)} 个（{summary}）。',
        "",
        ("## 2. 所选节点（精简 JSON Lines；只含选区及内嵌子节点）" if detailed else
         "## 2. 全工程节点索引（仅供定位：不含 props/style，改哪个就先选中它再生成精简交接）"),
        ("```jsonl" if detailed else "```text"),
    ]
    for node in nodes:
        ntype = node["type"]
        f = node["frame"]
        frame_list = [f["x"], f["y"], f["width"], f["height"]]
        if not detailed:
            def flat(value) -> str:
                return str(value).replace("\r", " ").replace("\n", " ").replace("|", "／")
            index = f'{flat(node["id"])} | {ntype} | {flat(_compact_clip(node["name"], 80))} | {flat(",".join(str(v) for v in frame_list))}'
            if node.get("rotation", 0):
                index += f' | 旋转{node["rotation"]}°'
            if node.get("groupId"):
                index += f' | 组:{node["groupId"]}'
            if node.get("note"):
                index += f' | {flat(_compact_clip(node["note"], min(48, max_note)))}'
            lines.append(index)
            continue
        item = {"id": node["id"], "type": ntype, "name": node["name"],
                "frame": frame_list}
        rotation = node.get("rotation", 0)
        if rotation:
            item["rotation"] = rotation
        if not node.get("visible", True):
            item["visible"] = False
        if node.get("locked"):
            item["locked"] = True
        if node.get("lockAspect"):
            item["lockAspect"] = True
        if node.get("parentId"):
            item["parentId"] = node["parentId"]
        if node.get("groupId"):
            item["groupId"] = node["groupId"]
        if node.get("constraints") != C.create_node(ntype)["constraints"]:
            item["constraints"] = node.get("constraints")
        style_diff = {key: value for key, value in node["style"].items()
                      if C.DEFAULT_STYLE[ntype].get(key) != value}
        if style_diff:
            item["style"] = style_diff
        props_diff = {}
        for key, value in node["props"].items():
            if C.DEFAULT_PROPS[ntype].get(key) == value:
                continue
            if key == "src" and value:
                props_diff[key] = f"<内嵌图片 dataURL，共 {len(value)} 字符，已省略>"
            else:
                props_diff[key] = _compact_value(value, max_text)
        if props_diff:
            item["props"] = props_diff
        if node.get("note"):
            item["note"] = _compact_clip(node["note"], max_note)
        lines.append(json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
    lines += ["```", "", "## 3. 修改约定"]
    if detailed:
        lines += [
            "- 用 `id` 定位；`frame` 简写为 `[x,y,w,h]`，对应原工程 `frame.x/y/width/height`；`style`/`props` 只列与默认值不同的字段。",
            "- 改文字→`props.text` 或 `props.label`；改色→`style.fill/fill2`；移动/缩放→`frame`。保持 id 唯一，颜色用 `#RRGGBB`/`#RRGGBBAA`，字体只取 sans/serif/mono。",
            f"- 备注最多 {max_note} 字、长文本最多 {max_text} 字、meta 最多 {max_meta} 字；这是给 AI 的摘要，不是可重新导入的完整 JSON。",
        ]
    else:
        lines += [
            f"- 这份全工程稿只用于定位（索引的坐标是 `[x,y,w,h]`，备注最多 {min(48, max_note)} 字）；**先按 id/名称确定目标，再在画布选中目标生成精简交接**，不要把整份完整 JSON 直接送入模型。",
            "- 只有改文字/颜色/尺寸等具体字段时，才需要选中节点后的差异字段；需要其它未选节点或完整备注，再按 id 定点读取原工程。",
        ]
    if has_groups:
        lines.append("- 相同 `groupId` / 索引中的「组:…」表示同一组合（可由多个模块拼成一个按钮等）；复制、移动、删除或让 AI 理解时应整组处理。组合只是平级逻辑关系，不改变坐标、绘制顺序或父子归属。")
    lines.append("")
    return "\n".join(lines)
