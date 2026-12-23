# -*- coding: utf-8 -*-
"""模块库：基础模块、Minecraft 我的世界控件、按钮快捷样式与组合模块。"""
from __future__ import annotations

import copy

from .catalog import SHAPE_LABEL, create_node


def _green_button(label, icon="", action="", fill="#26384e", fill2="#1a283b", border="#4a617d", text="#f1f6f3", size=15, weight=600, radius=0):
    return create_node("button", {
        "name": label, "frame": {"width": 220, "height": 48},
        "style": {"fill": fill, "fill2": fill2, "border": border, "radius": radius, "corner": "square", "borderWidth": 1},
        "props": {"label": label, "icon": icon, "action": action, "textColor": text, "fontSize": size, "fontWeight": weight},
    })


def _btn(label, x, y, w, h, action="", primary=False, danger=False, ghost=False, icon=""):
    style = {"radius": 0, "corner": "square", "borderWidth": 1, "gradientAngle": 180, "shadow": False}
    props = {"label": label, "icon": icon, "action": action or label, "fontSize": 14, "fontWeight": 600}
    if primary:
        style.update({"fill": "#74e2bd", "fill2": "#43c6a4", "border": "#a4f3dd", "shadow": True})
        props.update({"textColor": "#06261d", "fontWeight": 700})
    elif danger:
        style.update({"fill": "#4a2430", "fill2": "#361a25", "border": "#9e4c5e"})
        props.update({"textColor": "#ffd9dd"})
    elif ghost:
        style.update({"fill": "#00000000", "fill2": "", "border": "#3c4e60"})
        props.update({"textColor": "#c5d5d7"})
    else:
        style.update({"fill": "#223349", "fill2": "#192739", "border": "#405773"})
        props.update({"textColor": "#edf4f1"})
    return create_node("button", {
        "name": label, "frame": {"x": x, "y": y, "width": w, "height": h},
        "style": style, "props": props,
    })


# ---------------------------------------------------------------------------
# 基础模块
# ---------------------------------------------------------------------------

def _base_panel():
    return [create_node("panel", {
        "name": "面板", "props": {"title": "面板标题", "subtitle": "在这里写一句简短的说明"},
    })]


def _base_button():
    node = create_node("button", {"name": "按钮", "props": {"label": "按钮", "icon": "→", "action": "action"}})
    return [node]


def _base_label():
    return [create_node("label", {
        "name": "文本", "frame": {"width": 320, "height": 36},
        "props": {"text": "在这里输入文字", "fontSize": 18, "fontWeight": 600},
    })]


def _base_slot():
    return [create_node("slot", {"name": "物品格 · 宝石", "props": {"assetId": "gem"}})]


def _base_image():
    return [create_node("image", {"name": "图片", "frame": {"width": 220, "height": 140}, "props": {"alt": "图片说明"}})]


def _base_progress():
    return [create_node("progress", {"name": "进度条", "props": {"label": "进度", "value": 64}})]


def _base_shape():
    node = create_node("shape", {
        "name": SHAPE_LABEL, "frame": {"width": 120, "height": 120},
        "style": {"radius": 60, "fill": "#74e2bd", "fill2": "#2c9f98"},
        "props": {"shape": "ellipse"},
    })
    return [node]


def _base_slider():
    return [create_node("slider", {
        "name": "滑块", "frame": {"width": 280, "height": 54},
        "props": {"label": "滑块", "value": 50, "showLabel": True, "showValue": True},
    })]


def _mc_slider():
    return [create_node("slider", {
        "name": "原版滑块", "frame": {"width": 200, "height": 44},
        "style": {"track": "#c6c6c6", "fill": "#a8a8a8", "fill2": "", "gradientAngle": 90, "border": "#000000",
                  "borderWidth": 1, "radius": 0, "corner": "square", "bevel": False, "bevelStyle": "soft",
                  "knob": "#c6c6c6", "shadow": False, "opacity": 100},
        "props": {"label": "音量", "value": 60, "showLabel": True, "showValue": True, "labelSize": 12,
                  "labelColor": "#f2f2f2", "fontFamily": "mono", "fontWeight": 600, "suffix": "%"},
        "note": "我的世界风格滑块：细长平面灰条与方形滑块柄，四边只有1px黑边，不画高光或阴影，上方标注音量。",
    })]


_SCROLL_LINES = [
    "旅者手册 · 第一章", "晨雾还没散去，营地外的石径泛着微光。整理好行囊，沿河岸向北出发。",
    "补给清单", "干粮、清水、火把与备用绳索都收进侧袋；把最常用的物品放在伸手可及的位置。",
    "地图与路标", "岔路口的旧木牌指向风车磨坊。穿过石桥之后，沿溪流右岸继续前行。",
    "装备养护", "潮湿的夜晚过后要擦净金属扣件，把皮绳晾干，再检查背包的每一道缝线。",
    "营地札记", "天色暗下来时先选背风的平地，支起帐篷，再把导火索和火种分开放稳。",
    "沿途见闻", "山坡上开满浅蓝色小花，远处的钟楼在暮色里敲了七下。",
    "下一步计划", "天亮后补充淡水，在正午前抵达磨坊。记得把这份清单交给留在营地的伙伴。",
]
_MC_SCROLL_LINES = [
    "圆石  × 64", "橡木木板  × 32", "火把  × 48", "铁锭  × 16", "金粒  × 24", "红石粉  × 12",
    "青金石  × 8", "玻璃瓶  × 6", "小麦种子  × 32", "皮革  × 10", "煤炭  × 20", "箭  × 64", "指南针  × 1",
    "空地图  × 2", "热汤  × 3", "备用镐  × 1", "备用火把  × 32",
]


def _base_scroll():
    return [create_node("scroll", {
        "name": "长页内容", "frame": {"width": 380, "height": 300},
        "props": {"title": "旅者手册", "subtitle": "滚轮上下浏览 · 右侧滚动条", "content": "\n".join(_SCROLL_LINES),
                  "scrollbarWidth": 8, "scrollbarThumbHeight": 0},
    })]


def _mc_scroll():
    return [create_node("scroll", {
        "name": "原版长页", "frame": {"width": 340, "height": 290},
        "style": {"fill": "#c6c6c6", "fill2": "", "gradientAngle": 180, "border": "#000000", "borderWidth": 1,
                  "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "raised", "shadow": False,
                  "opacity": 100, "padding": 0},
        "props": {"title": "行囊物品栏", "subtitle": "滚动查看全部条目", "content": "\n".join(_MC_SCROLL_LINES),
                  "titleColor": "#111111", "subtitleColor": "#3f3f3f", "textColor": "#202020", "dividerColor": "#707070",
                  "titleSize": 18, "subtitleSize": 12, "fontSize": 14, "fontWeight": 600, "lineHeight": 1.5,
                  "itemGap": 10, "contentPadding": 14, "divider": True,
                  "scrollbarWidth": 10, "scrollbarGap": 8, "scrollbarRadius": 0, "scrollbarThumbHeight": 0,
                  "scrollbarMinThumb": 28, "scrollbarTrack": "#3b3b3b", "scrollbarThumb": "#c6c6c6",
                  "scrollbarBorder": "#000000", "scrollbarBorderWidth": 1},
    })]


# ---------------------------------------------------------------------------
# 按钮快捷样式
# ---------------------------------------------------------------------------

def _style_primary():
    return [_green_button("开始旅程", "▶", "start", fill="#74e2bd", fill2="#3fc5a4", border="#a7f4de", text="#06251c", size=16, weight=700)]


def _style_secondary():
    return [_green_button("查看详情", "›", "details", fill="#223349", fill2="#182537", border="#405873", text="#edf3f0")]


def _style_ghost():
    return [_green_button("稍后再说", "", "later", fill="#00000000", fill2="", border="#3d4e61", text="#c6d6d8", weight=500)]


def _style_danger():
    return [_green_button("删除存档", "×", "delete_save", fill="#4b2531", fill2="#341923", border="#a35062", text="#ffdadd")]


STYLE_SWATCHES = {
    "style_primary": ("#74e2bd", "#3fc5a4"),
    "style_secondary": ("#2a3e57", "#182537"),
    "style_ghost": ("#18212c", "#3d4e61"),
    "style_danger": ("#5c2a39", "#341923"),
}


# ---------------------------------------------------------------------------
# Minecraft 原版控件（浅灰 + 硬边高光；只借经典外观，不含游戏官方贴图或字体）
# ---------------------------------------------------------------------------

MC_PANEL = "#c6c6c6"
MC_BUTTON = "#c6c6c6"
MC_SLOT = "#8b8b8b"
MC_INK = "#303030"


def _mc_panel():
    return [create_node("panel", {
        "name": "原版灰面板", "frame": {"width": 260, "height": 140},
        "style": {"fill": MC_PANEL, "fill2": "", "gradientAngle": 180, "border": "#000000", "borderWidth": 1,
                  "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "raised", "shadow": False,
                  "opacity": 100, "padding": 14},
        "props": {"title": "原版灰容器", "subtitle": "", "icon": "", "titleColor": MC_INK, "titleSize": 12,
                  "fontFamily": "mono", "fontWeight": 700, "divider": False},
        "note": "浅灰实色 #C6C6C6 + 2px 凸起亮暗边；经典 Minecraft 容器/弹窗底板。文字为系统字体近似，不是 Mojang 位图字体。",
    })]


def _mc_button():
    return [create_node("button", {
        "name": "原版按钮", "frame": {"width": 120, "height": 20},
        "style": {"fill": MC_BUTTON, "fill2": "", "gradientAngle": 180, "border": "#000000", "borderWidth": 1,
                  "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "raised", "shadow": False, "opacity": 100},
        "props": {"label": "按钮", "icon": "", "action": "action", "align": "center", "textColor": MC_INK,
                  "fontSize": 12, "fontFamily": "mono", "fontWeight": 600, "letterSpacing": 0},
        "note": "原版灰凸起按钮（20px 高）；悬停/禁用是交互状态，本工具只画设计外观。",
    })]


def _mc_slot():
    return [create_node("slot", {
        "name": "原版凹槽物品格", "frame": {"width": 18, "height": 18},
        "style": {"fill": MC_SLOT, "border": "#00000000", "borderWidth": 0, "radius": 0, "corner": "square",
                  "bevel": True, "bevelStyle": "recessed", "opacity": 100},
        "props": {"assetId": "", "glyph": "", "count": None, "glyphColor": "#d6e2ec"},
        "note": "18×18 原版凹槽：左上暗 #373737、右下亮 #FFFFFF、底色 #8B8B8B；16×16 像素图标可几乎填满。用作布局参考。",
    })]


# ---------------------------------------------------------------------------
# 浅灰模组控件（参考用户提供的灰底深字、黑数值槽、深灰石感按钮；不复制任何素材/纹理）
# ---------------------------------------------------------------------------

LITE_STONE = "#757575"


def _lite_stone_button():
    return [create_node("button", {
        "name": "深灰石感按钮", "frame": {"width": 160, "height": 56},
        "style": {"fill": LITE_STONE, "fill2": "#636363", "gradientAngle": 180, "border": "#000000", "borderWidth": 2,
                  "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "raised", "shadow": False, "opacity": 100},
        "props": {"label": "存点", "icon": "", "action": "action", "tooltip": "设计标注：按钮", "align": "center",
                  "textColor": "#f2f2f2", "fontSize": 17, "fontFamily": "mono", "fontWeight": 600, "letterSpacing": 0.5},
        "note": "深灰渐变、2px凸起高光与阴影、浅色大字；纯色渐变近似石质按钮，不是可执行控件。",
    })]


def _lite_value_slot():
    return [create_node("panel", {
        "name": "黑色数值槽", "frame": {"width": 224, "height": 60},
        "style": {"fill": "#000000", "fill2": "", "border": "#a0a0a0", "borderWidth": 3, "radius": 0, "corner": "square",
                  "bevel": True, "bevelStyle": "recessed", "shadow": False, "opacity": 100, "padding": 14},
        "props": {"title": "", "subtitle": "", "showHeader": False},
        "note": "黑底 + 灰3px外框 + 内侧2px凹入高光/阴影的数值/等级/页签显示槽，无物品格；数字请用「文本」叠放在上面。",
    })]


def _lite_inset_bar():
    return [create_node("progress", {
        "name": "黑色凹入进度条", "frame": {"width": 288, "height": 34},
        "style": {"track": "#000000", "fill": "#3b3b3b", "fill2": "", "gradientAngle": 90, "border": "#00000000",
                  "borderWidth": 0, "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "recessed",
                  "shadow": False, "opacity": 100},
        "props": {"value": 64, "label": "", "showLabel": False, "showValue": False, "suffix": ""},
        "note": "我的世界风格黑色凹入进度条：上左2px暗边、下右2px亮边，value 控制填充比例。",
    })]


# ---------------------------------------------------------------------------
# 组合模块（全部由普通节点组成，插入后可以逐个拖动、修改、删除）
# ---------------------------------------------------------------------------

def _module_hotbar():
    nodes = [create_node("panel", {
        "name": "快捷栏底板", "frame": {"x": -8, "y": -8, "width": 434, "height": 58},
        "style": {"fill": "#0b141e", "fill2": "", "border": "#33475c", "radius": 0, "borderWidth": 1, "shadow": True},
        "props": {"showHeader": False, "title": ""}, "note": "快捷栏的底板，仅为视觉服务，可锁定。",
    })]
    items = [
        ("sword", None, "星钢剑"), ("pickaxe", None, "矿工镐"), ("apple", 12, "红苹果"),
        ("potion", 3, "绯红药水"), ("torch", 32, "暖光火把"), ("gem", 4, "潮汐宝石"),
        ("book", None, "旅者手记"), ("key", None, "遗迹钥匙"), ("bread", 8, "麦香面包"),
    ]
    for i, (asset, count, item_name) in enumerate(items):
        style = {"fill": "#111a26"}
        if i == 0:
            style.update({"border": "#f1c66c", "borderWidth": 2, "fill": "#1a2837"})
        nodes.append(create_node("slot", {
            "name": f"快捷栏 {i + 1} · {item_name}",
            "frame": {"x": i * 47, "y": 0, "width": 42, "height": 42},
            "style": style,
            "props": {"assetId": asset, "count": count},
            "note": "快捷栏第 %d 格%s" % (i + 1, "（当前选中）" if i == 0 else ""),
        }))
    return nodes


def _module_menu():
    nodes = [create_node("panel", {
        "name": "菜单底板", "frame": {"x": 0, "y": 0, "width": 344, "height": 326},
        "style": {"fill": "#172535", "fill2": "#0d1724", "border": "#3b5268", "radius": 0, "borderWidth": 1, "shadow": True, "padding": 24},
        "props": {"title": "星港远征", "subtitle": "ASTRAL FRONTIER", "icon": "✦", "titleSize": 24, "subtitleSize": 11,
                  "titleColor": "#f4f0df", "subtitleColor": "#80d9c2", "divider": True, "dividerColor": "#334a5d", "fontWeight": 700},
        "note": "主菜单的标题卡。",
    })]
    rows = [("继续旅程", "continue_journey", True, "▶"), ("新的远征", "new_journey", False, "＋"),
            ("设置", "open_settings", False, "⚙"), ("退出游戏", "quit_game", False, "")]
    for i, (label, action, primary, icon) in enumerate(rows):
        nodes.append(_btn(label, 30, 100 + i * 52, 284, 44, action=action, primary=primary, icon=icon))
    return nodes


def _module_status():
    nodes = [create_node("panel", {
        "name": "状态卡底板", "frame": {"x": 0, "y": 0, "width": 300, "height": 218},
        "style": {"fill": "#182333", "fill2": "#101925", "border": "#3a4e63", "radius": 0, "shadow": True, "padding": 22},
        "props": {"title": "旅者状态", "subtitle": "LEVEL 12 · 潮汐行者", "icon": "◆", "titleSize": 18, "subtitleSize": 11,
                  "titleColor": "#f1f4ed", "subtitleColor": "#89cbbd", "fontWeight": 700},
    })]
    for i, (label, value, c1, c2) in enumerate([("生命", 86, "#ff7a87", "#d84667"), ("护甲", 64, "#78d8ff", "#3b9cd8"), ("经验", 42, "#f4c96d", "#d99a45")]):
        nodes.append(create_node("progress", {
            "name": f"{label}进度条", "frame": {"x": 24, "y": 91 + i * 39, "width": 252, "height": 27},
            "style": {"fill": c1, "fill2": c2, "track": "#0b121c", "borderWidth": 0, "radius": 0},
            "props": {"label": label, "value": value, "labelSize": 11, "labelColor": "#adcbcf"},
        }))
    return nodes


def _module_dialog():
    nodes = [
        create_node("panel", {
            "name": "确认弹窗底板", "frame": {"x": 0, "y": 0, "width": 448, "height": 240},
            "style": {"fill": "#1a2433", "fill2": "#111925", "border": "#4a5c72", "radius": 0, "shadow": True, "padding": 24},
            "props": {"title": "确认离开？", "subtitle": "当前进度会在营地自动保存", "icon": "!", "titleSize": 22, "subtitleSize": 11,
                      "titleColor": "#f4f0e3", "subtitleColor": "#92a6b6", "fontWeight": 700, "divider": True, "dividerColor": "#334456"},
            "note": "破坏性操作前的确认弹窗。",
        }),
        create_node("label", {
            "name": "确认说明", "frame": {"x": 26, "y": 102, "width": 396, "height": 52},
            "props": {"text": "确定要结束本次远征并返回主菜单吗？\n未带走的物资会留在营地。", "fontSize": 14, "color": "#b6c6cf", "lineHeight": 1.55},
        }),
        _btn("取消", 118, 172, 104, 42, action="cancel", ghost=True),
        _btn("确认离开", 232, 172, 132, 42, action="confirm_leave", danger=True),
    ]
    return nodes


# ---------------------------------------------------------------------------
# 模块目录（界面左侧按组显示；搜索会匹配 label / subtitle / keywords）
# ---------------------------------------------------------------------------

LIBRARY_GROUPS = [
    {
        "title": "基础模块", "subtitle": "从零搭一块布局",
        "items": [
            {"id": "base_panel", "kind": "single", "label": "面板", "subtitle": "底板 / 卡片 / 弹窗", "icon": "panel", "keywords": "panel 容器 卡片 背景 弹窗"},
            {"id": "base_button", "kind": "single", "label": "按钮", "subtitle": "可点击的控件", "icon": "button", "keywords": "button 操作 点击"},
            {"id": "base_label", "kind": "single", "label": "文本", "subtitle": "标题 / 正文 / 提示", "icon": "text", "keywords": "label 文字 标题 说明"},
            {"id": "base_slot", "kind": "single", "label": "物品格", "subtitle": "游戏槽位 / 像素图标", "icon": "slot", "keywords": "slot 物品 图标 背包 格子"},
            {"id": "base_image", "kind": "single", "label": "图片", "subtitle": "本地图片 / 多形状裁剪", "icon": "image", "keywords": "image 图片 立绘 插画 形状 裁剪 蒙版"},
            {"id": "base_progress", "kind": "single", "label": "进度条", "subtitle": "血量 / 经验 / 进度", "icon": "progress", "keywords": "progress 进度 血量 经验 条"},
            {"id": "base_slider", "kind": "single", "label": "滑块", "subtitle": "数值 / 音量 / 范围", "icon": "slider", "keywords": "slider 滑块 滑动 音量 范围 数值"},
            {"id": "base_scroll", "kind": "single", "label": "长页内容", "subtitle": "滚轮浏览 / 自适应滚动条", "icon": "panel", "keywords": "scroll 长页 长内容 滚动 滚轮 滚动条 列表 文本 内容页"},
            {"id": "base_shape", "kind": "single", "label": SHAPE_LABEL, "subtitle": "圆形 / 星形 / 箭头 / 心形", "icon": "shape", "keywords": "shape 形状 图形 装饰 圆 色块 三角 菱形 五边形 六边形 星形 心形 箭头"},
        ],
    },
    {
        "title": "Minecraft · 我的世界控件", "subtitle": "原版灰与浅灰模组 · 凸凹硬边 · 物品栏控件",
        "items": [
            {"id": "mc_panel", "kind": "single", "label": "原版面板", "subtitle": "浅灰 #C6C6C6 · 凸起高光", "icon": "panel", "keywords": "minecraft mc 原版 经典 浅灰 容器 弹窗 背包 面板 vanilla"},
            {"id": "mc_button", "kind": "single", "label": "原版按钮", "subtitle": "20px 高 · 凸起硬边", "icon": "button", "keywords": "minecraft mc 原版 经典 浅灰 按钮 button vanilla"},
            {"id": "mc_slot", "kind": "single", "label": "原版物品格", "subtitle": "18×18 · 凹槽硬边", "icon": "slot", "keywords": "minecraft mc 原版 经典 槽位 格子 物品栏 slot vanilla"},
            {"id": "lite_stone_button", "kind": "single", "label": "深灰石感按钮", "subtitle": "56px高 · 黑框 · 浅色大字", "icon": "button", "keywords": "minecraft 我的世界 模组 mod 浅灰 灰底 黑色 深灰 石质 按钮 button 保存 存点"},
            {"id": "lite_value_slot", "kind": "single", "label": "黑色数值槽", "subtitle": "黑底灰框 · 放等级/页签数字", "icon": "panel", "keywords": "minecraft 模组 mod 浅灰 黑色 数值槽 输入框 灰框 等级 页签 field"},
            {"id": "lite_inset_bar", "kind": "single", "label": "黑色凹入进度条", "subtitle": "我的世界 · 黑底 2px 凹入硬边", "icon": "progress", "keywords": "minecraft 我的世界 模组 mod 浅灰 黑色 凹入 长条 经验 bar 进度 进度条 slider field"},
            {"id": "mc_slider", "kind": "single", "label": "原版滑块", "subtitle": "我的世界 · 平面灰条 · 方形滑块", "icon": "slider", "keywords": "minecraft 我的世界 原版 滑块 slider 滑动 音量 范围 选项"},
            {"id": "mc_scroll", "kind": "single", "label": "原版长页", "subtitle": "我的世界 · 灰底列表 · 可滚动", "icon": "panel", "keywords": "minecraft 我的世界 原版 长页 长内容 滚动 滚轮 滚动条 列表 物品栏 scroll"},
        ],
    },
    {
        "title": "按钮快捷样式", "subtitle": "点一下就有好看的按钮",
        "items": [
            {"id": "style_primary", "kind": "style", "label": "主按钮", "subtitle": "星砂绿 · 强调下一步", "keywords": "primary 主 强调 绿色"},
            {"id": "style_secondary", "kind": "style", "label": "次按钮", "subtitle": "深蓝 · 普通操作", "keywords": "secondary 次 普通 蓝色"},
            {"id": "style_ghost", "kind": "style", "label": "幽灵按钮", "subtitle": "透明底 · 轻量选项", "keywords": "ghost 透明 轻 文字"},
            {"id": "style_danger", "kind": "style", "label": "危险按钮", "subtitle": "暗红 · 删除 / 退出", "keywords": "danger 危险 删除 红色"},
        ],
    },
    {
        "title": "组合模块", "subtitle": "插入后每个零件都能单独修改",
        "items": [
            {"id": "module_menu", "kind": "combo", "label": "标题菜单", "subtitle": "标题卡 + 4 个按钮 · 5 个零件", "icon": "menu", "keywords": "菜单 主菜单 按钮组 标题"},
            {"id": "module_hotbar", "kind": "combo", "label": "九格快捷栏", "subtitle": "9 个物品格 + 底板 · 10 个零件", "icon": "slot", "keywords": "minecraft 我的世界 快捷栏 背包 物品栏 hotbar"},
            {"id": "module_status", "kind": "combo", "label": "角色状态卡", "subtitle": "三条进度 · 4 个零件", "icon": "progress", "keywords": "状态 血量 生命 经验 角色 rpg"},
            {"id": "module_dialog", "kind": "combo", "label": "确认弹窗", "subtitle": "标题 + 说明 + 双按钮 · 4 个零件", "icon": "panel", "keywords": "确认 弹窗 对话框 离开 删除"},
        ],
    },
]

_BUILDERS = {
    "base_panel": _base_panel, "base_button": _base_button, "base_label": _base_label,
    "base_slot": _base_slot, "base_image": _base_image, "base_progress": _base_progress,
    "base_shape": _base_shape, "base_slider": _base_slider, "base_scroll": _base_scroll,
    "mc_panel": _mc_panel, "mc_button": _mc_button, "mc_slot": _mc_slot, "mc_slider": _mc_slider, "mc_scroll": _mc_scroll,
    "lite_stone_button": _lite_stone_button, "lite_value_slot": _lite_value_slot, "lite_inset_bar": _lite_inset_bar,
    "style_primary": _style_primary, "style_secondary": _style_secondary,
    "style_ghost": _style_ghost, "style_danger": _style_danger, "module_menu": _module_menu,
    "module_hotbar": _module_hotbar, "module_status": _module_status, "module_dialog": _module_dialog,
}

LIBRARY_ITEMS_BY_ID = {item["id"]: item for group in LIBRARY_GROUPS for item in group["items"]}


def build_item(item_id: str) -> list[dict]:
    """按模块 id 生成一组节点（相对坐标，未放入文档）。保留示例文案，供示例/开关开启时用。"""
    builder = _BUILDERS.get(item_id)
    if not builder:
        raise KeyError(f"未知的模块库条目：{item_id}")
    return copy.deepcopy(builder())


# v1.4.0：左侧「插入时带示例文字」默认关闭。清掉画出来会看到的占位文案/符号；
# v1.4.1：进度条连同上方的文字头（标签、数值/百分比）一起隐藏，只留纯进度条。
# 样式、尺寸、图标(物品像素)、进度填充数值、动作语义、备注、名称都不动；用户自存模板不走这里。
_VISIBLE_TEXT_FIELDS = {
    "panel": ("title", "subtitle", "icon"),
    "button": ("label", "icon", "hotkey"),
    "label": ("text",),
    "slot": ("glyph",),
    "slider": ("label",),
    # v1.6.6：长页也属于库项；默认关闭示例文字时标题/副标题/正文全部留空，
    # 只保留长页外观与滚动条，待用户自己输入或放入内嵌模块。
    "scroll": ("title", "subtitle", "content"),
}


def blank_library_text(nodes: list[dict]) -> list[dict]:
    """原地清空库项的示例可见文字；用于默认『空白控件』插入，返回同一列表。"""
    for node in nodes:
        props = node.get("props", {})
        for key in _VISIBLE_TEXT_FIELDS.get(node.get("type"), ()):
            if key in props:
                props[key] = ""
        if node.get("type") in ("progress", "slider"):
            # value 仍保留（决定填充比例）；showValue/showLabel 关掉后 PNG/SVG 都不画文字头，
            # suffix 也清空，日后手动打开数值显示时不会又冒出示例里的百分号。
            props["label"] = ""
            props["showLabel"] = False
            props["showValue"] = False
            props["suffix"] = ""
    return nodes
