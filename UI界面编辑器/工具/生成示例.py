# -*- coding: utf-8 -*-
"""生成六份内置示例（示例/*.cui.json）、索引与文档用预览图。

运行：python 工具/生成示例.py
示例本身是普通 JSON，也可以完全手动编写；这个脚本只是方便统一重生成与校对。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import catalog as C
from app import model as M
from app import modules as MOD
from app import painting

STAMP = "2026-12-17T22:30:00+08:00"


def N(t, name, x, y, w, h, *, style=None, props=None, ah="left", av="top", note="",
      locked=False, lock_aspect=None, visible=True):
    overrides = {
        "name": name,
        "frame": {"x": x, "y": y, "width": w, "height": h},
        "constraints": {"h": ah, "v": av},
        "visible": visible, "locked": locked, "note": note,
        "style": style or {}, "props": props or {},
    }
    if lock_aspect is not None:
        overrides["lockAspect"] = lock_aspect
    return C.create_node(t, overrides)


def make_doc(name, description, use_case, width, height, bg, grid, nodes, *, screen_name=None):
    doc = {
        "format": C.FORMAT, "version": C.FORMAT_VERSION,
        "meta": {"name": name, "description": description, "useCase": use_case, "author": "布置工坊 · 示例",
                 "language": "zh-CN", "createdAt": STAMP, "updatedAt": STAMP},
        "screen": {"name": screen_name or f"{C.ratio_label(width, height)} · 示例画布",
                   "width": width, "height": height, "background": bg, "grid": grid},
        "nodes": nodes,
    }
    doc = M.normalise_document(doc)
    return doc


def bg(kind="gradient", frm="#0d1722", to="#17283a", angle=145, image="", image_opacity=100, image_fit="cover"):
    return {"type": kind, "from": frm, "to": to, "angle": angle, "image": image, "imageOpacity": image_opacity, "imageFit": image_fit}


# ===========================================================================
# 01 · 星港远征 —— 深色氛围主菜单
# ===========================================================================
def example_starport():
    nodes = []
    # ----- 背景装饰（锁定，避免误拖；位于图层底部）
    nodes += [
        N("shape", "大气光环 · 外圈", 620, 98, 300, 300,
          style={"fill": "#00000000", "fill2": "", "border": "#70d7c54a", "borderWidth": 1.5, "shadow": False},
          props={"shape": "ellipse"}, ah="right", av="top", locked=True,
          note="纯装饰的细光环；与行星同心，放在内容最底层。"),
        N("shape", "星港 · 行星", 644, 122, 252, 252,
          style={"fill": "#299a9a", "fill2": "#0c2e43", "gradientAngle": 140, "border": "#6ed0c7", "borderWidth": 1,
                 "shadow": True, "opacity": 100},
          props={"shape": "ellipse"}, ah="right", av="top", locked=True,
          note="右侧视觉主体：低饱和青绿到深蓝的星球。"),
        N("shape", "行星 · 高光", 690, 164, 72, 72,
          style={"fill": "#a6f2de", "fill2": "#3fb5ae", "gradientAngle": 135, "borderWidth": 0,
                 "shadow": False, "opacity": 22},
          props={"shape": "ellipse"}, ah="right", av="top", locked=True, note="行星左上高光，低不透明度。"),
        N("shape", "行星 · 轨道", 606, 206, 408, 112,
          style={"fill": "#00000000", "fill2": "", "border": "#89d9cf42", "borderWidth": 1.3, "shadow": False},
          props={"shape": "ellipse"}, ah="right", av="top", locked=True, note="横向椭圆轨道，营造深空空间感。"),
    ]
    stars = [(636, 62, 3), (716, 88, 2), (803, 46, 4), (902, 70, 3), (930, 156, 2),
             (616, 176, 2), (892, 286, 4), (914, 350, 2), (559, 290, 3), (797, 408, 3), (897, 456, 2)]
    for i, (x, y, s) in enumerate(stars, 1):
        nodes.append(N("shape", f"星点 {i:02d}", x, y, s, s,
                       style={"fill": "#dffbf4", "fill2": "", "borderWidth": 0, "shadow": False, "opacity": 55 + (i * 7) % 40},
                       props={"shape": "ellipse"}, ah="right", av="top", locked=True))
    nodes.append(N("label", "右上角 · 区域编号", 640, 30, 244, 18,
                   props={"text": "SECTOR 07  /  OUTER RIM", "fontSize": 10.5, "fontFamily": "mono",
                          "fontWeight": 600, "letterSpacing": 1.2, "color": "#8bb9b8", "align": "right"},
                   ah="right", av="top"))

    # ----- 左侧标题区
    nodes += [
        N("shape", "标题装饰条", 74, 88, 34, 3,
          style={"fill": "#f1c77a", "fill2": "", "radius": 1.5, "borderWidth": 0, "shadow": False},
          props={"shape": "rect"}, locked=True),
        N("label", "类型标签", 120, 78, 330, 20,
          props={"text": "ASTRAL FRONTIER  /  星港计划", "fontSize": 10.5, "fontFamily": "mono",
                 "fontWeight": 600, "letterSpacing": 1.1, "color": "#82cfc0"}),
        N("label", "主标题 · 星港远征", 70, 118, 540, 96,
          props={"text": "星港远征", "fontSize": 70, "fontWeight": 800, "color": "#f7f0dc",
                 "letterSpacing": 3, "lineHeight": 1.1},
          note="主标题：整个画面的第一视觉焦点；暖象牙白在深青底上对比充足。"),
        N("label", "副标题 · 宣传语", 74, 214, 490, 32,
          props={"text": "在潮汐之间，重写你的航线。", "fontSize": 17, "fontWeight": 400,
                 "color": "#bedbd4", "letterSpacing": 1.2}),
        N("shape", "标题区分隔线", 74, 263, 438, 1,
          style={"fill": "#77d9c236", "fill2": "", "radius": 0, "corner": "square", "borderWidth": 0, "shadow": False},
          props={"shape": "rect"}, locked=True),
        N("label", "简介", 74, 280, 432, 46,
          props={"text": "一款以潮汐星图为核心的单人太空探索游戏。\n每一次启航，都会把旧的航路留在身后。",
                 "fontSize": 12.5, "fontWeight": 400, "color": "#8eb3b7", "lineHeight": 1.65}),
    ]

    # ----- 主菜单按钮
    nodes += [
        N("button", "主按钮 · 开始远征", 74, 338, 238, 50,
          style={"fill": "#7be6c2", "fill2": "#3cc6a5", "gradientAngle": 180, "border": "#b5f8e1",
                 "borderWidth": 1, "radius": 12, "shadow": True},
          props={"label": "开始远征", "icon": "▶", "action": "new_expedition", "align": "center",
                 "textColor": "#05261d", "fontSize": 16, "fontWeight": 700, "letterSpacing": 2,
                 "tooltip": "创建新的远征存档"},
          note="主操作：新游戏。使用整套界面最亮的星砂绿，让用户第一眼就能找到。"),
        N("button", "次按钮 · 继续旅程", 74, 397, 238, 44,
          style={"fill": "#102b34", "fill2": "#0c212a", "gradientAngle": 180, "border": "#2b5660",
                 "borderWidth": 1, "radius": 11, "shadow": False},
          props={"label": "继续旅程", "icon": "›", "action": "continue_expedition", "align": "center",
                 "textColor": "#d6ebe6", "fontSize": 14, "fontWeight": 600, "letterSpacing": 0.8},
          note="次操作：读取最近存档继续。深色低对比，不与主按钮抢注意力。"),
        N("button", "次按钮 · 设置", 74, 448, 238, 44,
          style={"fill": "#102b34", "fill2": "#0c212a", "gradientAngle": 180, "border": "#2b5660",
                 "borderWidth": 1, "radius": 11, "shadow": False},
          props={"label": "设置", "icon": "≡", "action": "open_settings", "align": "center",
                 "textColor": "#d6ebe6", "fontSize": 14, "fontWeight": 600, "letterSpacing": 0.8},
          note="打开设置：音量、画质、按键与辅助功能。"),
        N("label", "底部 · 版本信息", 74, 507, 240, 18,
          props={"text": "v0.1.0  ·  SOLO EXPEDITION", "fontSize": 10, "fontFamily": "mono",
                 "fontWeight": 500, "color": "#668d92", "letterSpacing": 0.7},
          av="bottom"),
        N("label", "底部 · 按键提示", 622, 507, 264, 18,
          props={"text": "W / S 选择    ENTER 确认", "fontSize": 10, "fontFamily": "mono",
                 "fontWeight": 500, "color": "#7da2a5", "letterSpacing": 0.5, "align": "right"},
          ah="right", av="bottom"),
    ]

    # ----- 右下角浮动的航线信息卡
    nodes += [
        N("panel", "航线情报卡", 654, 318, 232, 146,
          style={"fill": "#0c202a", "fill2": "#0a1921", "gradientAngle": 160, "border": "#2f5960",
                 "borderWidth": 1, "radius": 15, "shadow": True, "padding": 17},
          props={"title": "今日航线", "subtitle": "TIDE ROUTE  ·  07", "icon": "◆", "titleSize": 15,
                 "subtitleSize": 9, "titleColor": "#f5edda", "subtitleColor": "#74cfbd",
                 "fontWeight": 700, "showHeader": True, "divider": False},
          ah="right", av="bottom", note="右下角浮动信息卡：放在行星球体下方，展示当天航线。"),
        N("label", "航线特性", 672, 373, 198, 20,
          props={"text": "低重力  ·  双倍矿石", "fontSize": 12, "fontWeight": 500, "color": "#d6ebe4"},
          ah="right", av="bottom"),
        N("progress", "航线稳定度", 672, 401, 198, 32,
          style={"track": "#0b242d", "fill": "#f4ca7a", "fill2": "#d9954c", "gradientAngle": 90,
                 "borderWidth": 0, "radius": 5, "opacity": 100},
          props={"label": "航线稳定度", "value": 74, "labelSize": 10, "labelColor": "#99bcba"},
          ah="right", av="bottom", note="数值示例：稳定度 74%，金色进度条与主按钮的绿色区分开。"),
    ]

    return make_doc(
        "星港远征 · 主菜单", "深青色深空氛围的桌面游戏主菜单：左侧标题与三级按钮，右侧星球与浮动航线卡。",
        "16:9 桌面端游戏主菜单 / 启动首页；用于参考视觉层级、主次按钮与深色配色。",
        960, 540, bg("gradient", "#07151c", "#12333d", 140), 8, nodes,
        screen_name="16:9 · 星港主菜单")


# ===========================================================================
# 02 · 旅者行囊 —— 暗色 RPG 像素风背包界面（不是原版浅灰；原版灰见 05）
# ===========================================================================
def example_inventory():
    nodes = []
    all_center = {"ah": "center", "av": "middle"}
    # 主面板使用切角、金属描边、渐变暗色底，模拟 Minecraft 模组 GUI 的厚实感。
    nodes.append(N("panel", "背包主面板", 24, 16, 592, 328,
                   style={"fill": "#222b35", "fill2": "#111820", "gradientAngle": 150, "border": "#c9a35f",
                          "borderWidth": 2, "radius": 14, "corner": "cut", "shadow": True, "padding": 20,
                          "opacity": 100},
                   props={"title": "旅者行囊", "subtitle": "TRAVELER'S PACK  ·  27 格", "icon": "◆", "titleSize": 23,
                          "subtitleSize": 9.5, "titleColor": "#f4dcaa", "subtitleColor": "#9fb5aa",
                          "fontWeight": 800, "fontFamily": "sans", "divider": True, "dividerColor": "#b08a5055",
                          "showHeader": True},
                   note="主容器：切角矩形 + 2px 黄铜描边，建立“冒险者背包”的材质感。", **all_center))
    # 左侧装备 / 状态小面板
    nodes.append(N("panel", "装备与状态栏", 44, 100, 146, 228,
                   style={"fill": "#131b24", "fill2": "#0f151c", "gradientAngle": 180, "border": "#394957",
                          "borderWidth": 1, "radius": 10, "shadow": False, "padding": 10},
                   props={"title": "旅者装备", "subtitle": "", "icon": "◆", "titleSize": 13.5, "titleColor": "#e7d4a7",
                          "fontWeight": 700, "showHeader": True, "divider": False},
                   note="左侧状态栏：上半部分是 3 个装备格，下半部分用三条迷你进度条概括状态。", **all_center))
    for i, (asset, label) in enumerate([("armor", "胸甲"), ("sword", "星钢剑"), ("gem", "潮汐宝石")]):
        nodes.append(N("slot", f"装备格 · {label}", 57 + i * 42, 134, 36, 36,
                       style={"fill": "#0b121a", "border": "#ab8c55", "borderWidth": 2, "radius": 4,
                              "bevel": True, "opacity": 100},
                       props={"assetId": asset}, note=f"装备栏：已装备 {label}。", **all_center))
    for i, (label, value, c1, c2) in enumerate([("生命", 86, "#ef6c78", "#ad374e"),
                                                ("护甲", 64, "#79d7ee", "#3c8fbf"),
                                                ("经验", 42, "#f1c56c", "#cc8f48")]):
        nodes.append(N("progress", f"状态 · {label}", 57, 180 + i * 27, 120, 25,
                       style={"track": "#080f16", "fill": c1, "fill2": c2, "gradientAngle": 90,
                              "borderWidth": 0, "radius": 4, "opacity": 100},
                       props={"label": label, "value": value, "labelSize": 10, "labelColor": "#dfcda6",
                              "showLabel": True, "showValue": True, "suffix": "%"},
                       note=f"{label}：当前 {value}%（RPG 风格的状态条示例）。", **all_center))
    nodes.append(N("label", "负重信息", 57, 276, 120, 18,
                   props={"text": "负重  12 / 30  ·  轻装", "fontSize": 10.5, "fontWeight": 500, "color": "#9cb2ab"},
                   note="补充信息：当前负重 12/30，状态为轻装。", **all_center))

    assets_main = {
        (0, 0): ("sword", None), (0, 1): ("pickaxe", None), (0, 2): ("apple", 12), (0, 3): ("potion", 3),
        (0, 4): ("torch", 32), (0, 5): ("gem", 4), (0, 6): ("book", None), (0, 7): ("key", None), (0, 8): ("bread", 8),
        (1, 0): ("chest", None), (1, 1): ("ingot", 16), (1, 2): ("apple", 5), (1, 3): ("torch", 12),
        (1, 4): ("gem", 2), (1, 5): ("potion", 1), (1, 8): ("bread", 3),
    }
    hotbar = ["sword", "pickaxe", "apple", "potion", "torch", "gem", "book", "key", "bread"]
    hot_counts = [None, None, 12, 3, 32, 4, None, None, 8]
    special_border = {"gem": "#3c9cb8", "potion": "#a95982", "sword": "#c2a066", "key": "#c9a85a"}

    for row in range(3):
        for col in range(9):
            x = 218 + col * 40
            y = 106 + row * 40
            asset_count = assets_main.get((row, col))
            if asset_count:
                asset, count = asset_count
                border = special_border.get(asset, "#4e5c68")
                item_name = painting.pixel_art.asset_name(asset)
                nodes.append(N("slot", f"背包 {row + 1}-{col + 1} · {item_name}", x, y, 36, 36,
                               style={"fill": "#0c141d", "border": border, "borderWidth": 1.5, "radius": 3,
                                      "bevel": True, "opacity": 100},
                               props={"assetId": asset, "count": count},
                               note=f"背包第 {row + 1} 行第 {col + 1} 列：{item_name}" + (f" × {count}" if count else "") + "。",
                               **all_center))
            else:
                nodes.append(N("slot", f"背包 {row + 1}-{col + 1} · 空", x, y, 36, 36,
                               style={"fill": "#0b121a", "border": "#3c4a57", "borderWidth": 1.5, "radius": 3,
                                      "bevel": True, "opacity": 100},
                               props={}, **all_center))
    nodes.append(N("label", "快捷栏标签", 218, 232, 150, 15,
                   props={"text": "快捷栏  /  HOTBAR", "fontSize": 10, "fontWeight": 600, "fontFamily": "mono",
                          "letterSpacing": 0.5, "color": "#a89d84"},
                   **all_center))
    nodes.append(N("label", "面板底部提示", 360, 232, 214, 15,
                   props={"text": "左键取出 · 右键拆分 · SHIFT 快速移动", "fontSize": 10, "fontWeight": 400,
                          "color": "#879a93", "align": "right"},
                   **all_center))
    for col in range(9):
        asset = hotbar[col]
        item_name = painting.pixel_art.asset_name(asset)
        selected = col == 0
        nodes.append(N("slot", f"快捷栏 {col + 1} · {item_name}", 218 + col * 40, 250, 36, 36,
                       style={"fill": "#1b2936" if selected else "#0c141d",
                              "border": "#f2c879" if selected else special_border.get(asset, "#4e5c68"),
                              "borderWidth": 2 if selected else 1.5, "radius": 3, "bevel": True, "opacity": 100},
                       props={"assetId": asset, "count": hot_counts[col]},
                       note="当前选中的快捷栏格：金色描边 + 稍亮的底色。" if selected else f"快捷栏第 {col + 1} 格：{item_name}。",
                       **all_center))
    nodes.append(N("label", "装备栏备注", 44, 334, 160, 12,
                   props={"text": "RPG 装备 / 背包示意", "fontSize": 9, "fontFamily": "mono", "fontWeight": 500,
                          "color": "#b19b7655"}, visible=False,
                   **all_center))
    # 上面这个“隐藏备注”故意保留在 JSON 里，演示 hidden 不出现在图片、但 AI 仍能读到。
    return make_doc(
        "旅者行囊 · 背包界面", "暗色 RPG / 地牢像素风的背包 GUI：切角黄铜描边、3×9 物品格、装备状态栏与九格快捷栏（风格化设计，不是 Minecraft 原版外观）。",
        "暗色像素 RPG 背包与物品栏布局参考；640×360 也可作为 Minecraft GUI 3 尺寸下的风格化重绘稿。真正原版浅灰凸凹外观见示例 05。",
        640, 360, bg("gradient", "#081411", "#13261f", 145), 4, nodes,
        screen_name="16:9 · Minecraft GUI 3（640×360）")


# ===========================================================================
# 03 · 静屿 —— 浅色双栏偏好设置
# ===========================================================================
def example_jingyu():
    nodes = []
    # 背景柔和光斑
    nodes += [
        N("shape", "背景 · 暖色光斑", 690, -80, 360, 360,
          style={"fill": "#efc783", "fill2": "", "borderWidth": 0, "shadow": False, "opacity": 25},
          props={"shape": "ellipse"}, ah="right", av="top", locked=True),
        N("shape", "背景 · 青绿光斑", -90, 372, 290, 290,
          style={"fill": "#8ac7b4", "fill2": "", "borderWidth": 0, "shadow": False, "opacity": 20},
          props={"shape": "ellipse"}, ah="left", av="bottom", locked=True),
    ]
    # 深绿侧边栏
    nodes.append(N("panel", "侧边导航底板", 24, 24, 214, 492,
                   style={"fill": "#203731", "fill2": "#152a25", "gradientAngle": 160, "border": "#34564d",
                          "borderWidth": 1, "radius": 20, "shadow": True, "padding": 22, "opacity": 100},
                   props={"showHeader": False, "title": ""}, ah="left", av="stretch",
                   note="深松绿色侧边栏，形成浅色主内容区的视觉锚点。"))
    nodes += [
        N("label", "品牌名 · 静屿", 49, 48, 156, 46,
          props={"text": "静屿", "fontSize": 34, "fontFamily": "serif", "fontWeight": 700,
                 "color": "#f5edd9", "letterSpacing": 2}, note="产品名：宋体 / 衬线字体带出安静、纸感的品牌气质。"),
        N("label", "品牌副标", 51, 98, 156, 16,
          props={"text": "JINGYU NOTES", "fontSize": 9.5, "fontFamily": "mono", "fontWeight": 600,
                 "color": "#8ec9b5", "letterSpacing": 1.2}),
        N("shape", "品牌装饰线", 51, 126, 28, 3,
          style={"fill": "#e9ba6d", "fill2": "", "radius": 1.5, "borderWidth": 0, "shadow": False},
          props={"shape": "rect"}, locked=True),
        N("label", "导航分组标题", 51, 152, 148, 16,
          props={"text": "工作区", "fontSize": 10.5, "fontWeight": 500, "color": "#7ea595", "letterSpacing": 0.8}),
    ]
    nav = [("笔记", "›", False, "open_notes"), ("外观与偏好", "◆", True, "open_preferences"),
           ("同步与存储", "◇", False, "open_sync"), ("快捷键", "≡", False, "open_shortcuts"),
           ("关于静屿", "○", False, "open_about")]
    for i, (label, icon, active, action) in enumerate(nav):
        style = ({"fill": "#e0f1e1", "fill2": "#c3e4d2", "gradientAngle": 180, "border": "#effbf0",
                  "borderWidth": 1, "radius": 10, "shadow": True, "opacity": 100} if active else
                 {"fill": "#1b3530", "fill2": "#192f2b", "gradientAngle": 180, "border": "#2d4d45",
                  "borderWidth": 1, "radius": 10, "shadow": False, "opacity": 100})
        nodes.append(N("button", f"导航项 · {label}", 48, 174 + i * 48, 166, 42,
                       style=style,
                       props={"label": label, "icon": icon, "action": action, "align": "left",
                              "textColor": "#153c31" if active else "#cbded3",
                              "fontSize": 13, "fontWeight": 700 if active else 500, "letterSpacing": 0.4},
                       note="当前所在页面，用浅米绿高亮。" if active else f"侧边栏导航：{label}。"))
    nodes.append(N("label", "侧边栏 · 心情短句", 51, 458, 160, 46,
                   props={"text": "把想记住的，\n留在安静的地方。", "fontSize": 11.5, "fontWeight": 400,
                          "color": "#82a99b", "lineHeight": 1.7}, av="bottom",
                   note="侧边栏底部的情感文案；随画布高度贴在左下角。"))

    # 主内容头部
    nodes += [
        N("label", "页面主标题", 268, 43, 430, 48,
          props={"text": "偏好设置", "fontSize": 34, "fontFamily": "serif", "fontWeight": 700,
                 "color": "#263a33", "letterSpacing": 1}, note="页面主标题，与侧边栏品牌字同用衬线字体。"),
        N("label", "页面说明", 270, 97, 540, 24,
          props={"text": "把界面调成你喜欢的样子，然后继续安静地记录。", "fontSize": 13, "fontWeight": 400,
                 "color": "#708078"}),
        N("button", "完成按钮", 832, 52, 104, 40,
          style={"fill": "#2d8f77", "fill2": "#207a66", "gradientAngle": 180, "border": "#70c2a9",
                 "borderWidth": 1, "radius": 10, "shadow": True, "opacity": 100},
          props={"label": "完成", "icon": "✓", "action": "save_preferences", "align": "center",
                 "textColor": "#f4faf5", "fontSize": 13.5, "fontWeight": 700, "letterSpacing": 1},
          ah="right", av="top", note="保存偏好的唯一主按钮，固定在主内容右上角。"),
    ]

    card_style = {"fill": "#fffcf5", "fill2": "#fbf6eb", "gradientAngle": 180, "border": "#ded5c4",
                  "borderWidth": 1, "radius": 16, "shadow": True, "padding": 20, "opacity": 100}

    # 外观卡片（可随画布变宽拉伸）
    nodes += [
        N("panel", "卡片 · 外观", 268, 142, 668, 156, style=card_style,
          props={"title": "外观", "subtitle": "", "titleSize": 16.5, "titleColor": "#273b34",
                 "fontWeight": 700, "showHeader": True, "divider": False}, ah="stretch", av="top",
          note="第一张设置卡：选择纸色主题。"),
        N("label", "外观 · 主题标签", 292, 188, 130, 18,
          props={"text": "纸色主题", "fontSize": 11.5, "fontWeight": 500, "color": "#7b887f"}),
    ]
    theme_buttons = [
        ("暖纸 · 当前", 292, 146, "#f2e3c7", "#eed4a3", "#cfa660", "#523b1d", 700, True, "theme_paper"),
        ("夜墨", 450, 124, "#24343e", "#16252e", "#405b68", "#e0ebe6", 500, False, "theme_ink"),
        ("松石", 586, 124, "#d8eee6", "#bfe4d7", "#72b9aa", "#1c5045", 500, False, "theme_jade"),
    ]
    for label, x, w, f1, f2, border, text_color, weight, active, action in theme_buttons:
        nodes.append(N("button", f"主题 · {label}", x, 209, w, 44,
                       style={"fill": f1, "fill2": f2, "gradientAngle": 180, "border": border,
                              "borderWidth": 1.6 if active else 1, "radius": 10, "shadow": active,
                              "opacity": 100},
                       props={"label": label, "icon": "✓" if active else "", "action": action,
                              "align": "center", "textColor": text_color, "fontSize": 12.5, "fontWeight": weight},
                       note="当前选中的暖纸主题。" if active else f"可选主题：{label}。"))
    nodes.append(N("label", "外观 · 说明", 292, 266, 560, 18,
                   props={"text": "跟随心情换纸色，布局和笔记都会保留。", "fontSize": 11.5, "fontWeight": 400,
                          "color": "#8a938a"}))

    # 编辑器偏好卡片
    nodes += [
        N("panel", "卡片 · 编辑器与习惯", 268, 314, 668, 202, style=card_style,
          props={"title": "编辑器与习惯", "subtitle": "", "titleSize": 16.5, "titleColor": "#273b34",
                 "fontWeight": 700, "showHeader": True, "divider": False}, ah="stretch", av="top",
          note="第二张设置卡：网格、吸附与安全边距。"),
    ]

    pill_inactive = {"fill": "#f5efe2", "fill2": "", "border": "#d8cfbf", "borderWidth": 1,
                     "radius": 8, "shadow": False, "opacity": 100}
    pill_active = {"fill": "#2e8d76", "fill2": "#247762", "gradientAngle": 180, "border": "#6abda5",
                   "borderWidth": 1, "radius": 8, "shadow": False, "opacity": 100}
    # 行 1：网格
    nodes += [
        N("label", "网格 · 名称", 292, 366, 230, 18,
          props={"text": "网格尺寸", "fontSize": 13, "fontWeight": 600, "color": "#33483f"}),
        N("label", "网格 · 说明", 292, 385, 230, 16,
          props={"text": "画布参考线之间的距离", "fontSize": 10.5, "fontWeight": 400, "color": "#8a958d"}),
    ]
    for label, x, w, active in [("6", 632, 62, False), ("8 · 当前", 704, 94, True), ("12", 808, 62, False), ("16", 880, 36, False)]:
        if label == "6":
            w = 58; x = 642
        elif label == "12":
            w = 62; x = 800
        elif label == "16":
            w = 44; x = 872
        nodes.append(N("button", f"网格选项 · {label}", x, 367, w, 32,
                       style=dict(pill_active if active else pill_inactive),
                       props={"label": label, "action": "grid_" + label.split(" ")[0], "align": "center",
                              "textColor": "#ffffff" if active else "#58695f", "fontSize": 12,
                              "fontWeight": 700 if active else 500}, ah="right", av="top"))
    nodes.append(N("shape", "设置分隔线 1", 292, 408, 620, 1,
                   style={"fill": "#e5ddd0", "fill2": "", "radius": 0, "corner": "square", "borderWidth": 0, "shadow": False},
                   props={"shape": "rect"}, ah="stretch", av="top", locked=True))
    # 行 2：吸附
    nodes += [
        N("label", "吸附 · 名称", 292, 418, 230, 18,
          props={"text": "自动吸附", "fontSize": 13, "fontWeight": 600, "color": "#33483f"}),
        N("label", "吸附 · 说明", 292, 437, 260, 16,
          props={"text": "拖动时贴合相邻边缘；按 Ctrl 可临时关闭", "fontSize": 10.5, "fontWeight": 400, "color": "#8a958d"}),
        N("button", "吸附 · 开关", 808, 419, 108, 32,
          style={"fill": "#dff0e4", "fill2": "", "border": "#8bc5a7", "borderWidth": 1,
                 "radius": 8, "shadow": False, "opacity": 100},
          props={"label": "已开启", "icon": "✓", "action": "toggle_snap", "align": "center",
                 "textColor": "#24664d", "fontSize": 12, "fontWeight": 700}, ah="right", av="top"),
    ]
    # 行 3：安全边距
    nodes += [
        N("label", "安全边距 · 名称", 292, 459, 230, 18,
          props={"text": "安全边距", "fontSize": 13, "fontWeight": 600, "color": "#33483f"}),
        N("label", "安全边距 · 说明", 292, 478, 280, 16,
          props={"text": "重要内容离屏幕边缘至少保留 24 px", "fontSize": 10.5, "fontWeight": 400, "color": "#8a958d"}),
    ]
    for label, x, w, active in [("16", 698, 60, False), ("24 · 当前", 766, 94, True), ("32", 868, 48, False)]:
        if label == "16":
            x, w = 706, 52
        elif label == "32":
            x, w = 868, 44
        nodes.append(N("button", f"安全边距选项 · {label}", x, 460, w, 32,
                       style=dict(pill_active if active else pill_inactive),
                       props={"label": label, "action": "margin_" + label.split(" ")[0], "align": "center",
                              "textColor": "#ffffff" if active else "#58695f", "fontSize": 12,
                              "fontWeight": 700 if active else 500}, ah="right", av="top"))

    return make_doc(
        "静屿 · 偏好设置", "浅暖纸色的记事应用偏好设置：深松绿侧栏 + 两张圆角设置卡，演示浅色主题与双栏布局。",
        "桌面应用设置页 / 浅色主题参考；适合作为“侧栏 + 设置分组”类界面的排版样板。",
        960, 540, bg("gradient", "#f4f0e7", "#e8e1d4", 140), 8, nodes,
        screen_name="16:9 · 偏好设置（960×540）")


# ===========================================================================
# 04 · 边界之外 —— 透明 HUD 覆盖层
# ===========================================================================
def example_hud():
    nodes = []
    hud_panel_style = {"fill": "#0b1620", "fill2": "#10232f", "gradientAngle": 150, "border": "#d7b26a",
                       "borderWidth": 1.5, "radius": 10, "corner": "cut", "bevel": True, "shadow": True,
                       "padding": 16, "opacity": 96}
    nodes.append(N("panel", "任务追踪面板", 16, 16, 270, 104,
                   style=hud_panel_style,
                   props={"title": "失落的信标", "subtitle": "支线任务 · 潮汐森林", "icon": "◆", "titleSize": 17,
                          "subtitleSize": 10.5, "titleColor": "#f4e4bd", "subtitleColor": "#8fc9bd",
                          "fontWeight": 700, "showHeader": True, "divider": False},
                   note="左上角任务追踪：切角深色卡片 + 金色描边 + 96% 不透明度，在游戏画面上也能看清。"))
    nodes.append(N("progress", "信号同步进度", 32, 75, 238, 28,
                   style={"track": "#09131b", "fill": "#e9bf77", "fill2": "#db994f", "gradientAngle": 90,
                          "borderWidth": 0, "radius": 5, "opacity": 100},
                   props={"label": "信号同步", "value": 66, "labelSize": 10.5, "labelColor": "#c4dad3"},
                   note="HUD 的进度条：显示信号同步 66%，只保留标签、细条和数值。"))
    nodes += [
        N("panel", "信标计数底板", 374, 18, 90, 32,
          style={"fill": "#102a30", "fill2": "#0c2027", "gradientAngle": 180, "border": "#5e9798",
                 "borderWidth": 1, "radius": 8, "corner": "cut", "shadow": True, "padding": 0, "opacity": 96},
          props={"showHeader": False, "title": ""}, ah="right", av="top"),
        N("label", "信标计数", 374, 25, 90, 18,
          props={"text": "信标  2 / 3", "fontSize": 11.5, "fontWeight": 600, "color": "#d8f0e8",
                 "align": "center"}, ah="right", av="top", note="右上角收集计数：已找到 2 个信标，共 3 个。"),
    ]
    nodes += [
        N("panel", "按键提示底板", 16, 240, 184, 22,
          style={"fill": "#0b1620", "fill2": "", "border": "#3e5560", "borderWidth": 1, "radius": 5,
                 "corner": "cut", "shadow": False, "padding": 0, "opacity": 90},
          props={"showHeader": False, "title": ""}, av="bottom"),
        N("label", "按键提示", 24, 244, 168, 15,
          props={"text": "TAB  打开任务日志 · 追踪中", "fontSize": 9.5, "fontWeight": 500,
                 "color": "#abc2bd"}, av="bottom", note="左下角操作提示：TAB 打开任务日志，当前正在追踪。"),
        N("panel", "最近信标底板", 332, 236, 132, 24,
          style={"fill": "#0b1620", "fill2": "", "border": "#3e5560", "borderWidth": 1, "radius": 6,
                 "corner": "cut", "shadow": False, "padding": 0, "opacity": 90},
          props={"showHeader": False, "title": ""}, ah="right", av="bottom"),
        N("label", "最近信标距离", 340, 240, 116, 16,
          props={"text": "◆  最近信标  128 m", "fontSize": 9.5, "fontWeight": 500, "color": "#e2cc98",
                 "align": "center"}, ah="right", av="bottom"),
        N("progress", "底部 · 行动能量条", 168, 222, 144, 8,
          style={"track": "#0b1620", "fill": "#72e2be", "fill2": "#33b39f", "gradientAngle": 90,
                 "border": "#3a5762", "borderWidth": 1, "radius": 4, "opacity": 95},
          props={"value": 46, "showLabel": False, "showValue": False, "suffix": "%"}, ah="center", av="bottom",
          note="屏幕底部中央的轻量状态条，示例值 46%，无文字标签。"),
    ]
    return make_doc(
        "边界之外 · 任务 HUD", "透明背景的游戏 HUD 覆盖层：左上任务追踪、右上收集计数、底部按键提示与能量条。",
        "Minecraft / 游戏 HUD 叠加层参考；480×270 对应 1080p 下 GUI 缩放 4，导出 PNG 时保留透明通道。",
        480, 270, bg("transparent", "#0b1620", "#10232f", 145), 4, nodes,
        screen_name="16:9 · Minecraft GUI 4（480×270 透明）")


# ===========================================================================
# 05 · 原版灰 —— Minecraft 经典浅灰凸凹控件 / 背包工作台参考
# ===========================================================================
def example_vanilla_mc():
    nodes = []
    ink = "#303030"
    note_tag = "布局参考，不是 Minecraft 官方贴图；图标为布置工坊原创 16×16 像素小画。"

    def lab(name, x, y, w, h, text, *, size=11, weight=500, color=ink, align="left",
            valign="middle", line_height=1.25, note=""):
        node = N("label", name, x, y, w, h,
                 props={"text": text, "fontSize": size, "fontWeight": weight, "color": color,
                        "fontFamily": "mono", "align": align, "valign": valign, "lineHeight": line_height,
                        "letterSpacing": 0, "italic": False}, ah="center", av="middle", note=note)
        nodes.append(node)

    def slot(name, x, y, asset="", count=None, note="", glyph=""):
        nodes.append(N("slot", name, x, y, 18, 18,
                       style={"fill": "#8b8b8b", "border": "#00000000", "borderWidth": 0,
                              "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "recessed",
                              "opacity": 100},
                       props={"assetId": asset, "glyph": glyph, "count": count, "glyphColor": "#d6e2ec"},
                       ah="center", av="middle", note=note, lock_aspect=True))

    # 底板在数组最前面 = 最底层；所有节点 center/middle，换 16:9 分辨率整体等比缩放。
    nodes.append(N("panel", "原版灰主面板", 222, 41, 196, 286,
                   style={"fill": "#c6c6c6", "fill2": "", "gradientAngle": 180, "border": "#000000",
                          "borderWidth": 1, "radius": 0, "corner": "square", "bevel": True,
                          "bevelStyle": "raised", "shadow": False, "opacity": 100, "padding": 14},
                   props={"showHeader": False, "title": "", "subtitle": ""}, ah="center", av="middle",
                   note="原版灰容器底板：实色 #C6C6C6、圆角0、1px 深色外框、原版「凸起」硬边高光（2px 亮上左/暗下右）。" + note_tag))

    lab("界面标题 · 原版工作台", 239, 56, 102, 20, "原版工作台", size=15, weight=700,
        note="浅灰容器顶部标题。真实 Minecraft 常使用自带位图字体；这里用等宽系统字体硬边近似。")
    nodes.append(N("button", "原版按钮 · 完成", 346, 56, 62, 18,
                   style={"fill": "#c6c6c6", "fill2": "", "gradientAngle": 180, "border": "#000000",
                          "borderWidth": 1, "radius": 0, "corner": "square", "bevel": True,
                          "bevelStyle": "raised", "shadow": False, "opacity": 100},
                   props={"label": "完成", "icon": "", "action": "confirm", "tooltip": "仅设计标注：完成/确认操作",
                          "align": "center", "textColor": ink, "fontSize": 11, "fontFamily": "mono",
                          "fontWeight": 600, "letterSpacing": 0}, ah="center", av="middle",
                   note="原版灰凸起按钮 62×18；不是可执行控件，action/tooltip 仅作交互标注。"))

    lab("区块标题 · 合成", 239, 91, 130, 16, "合成预览 · 3×3", size=11, weight=700,
        note="原版界面常用深灰文字 #303030/#404040，字重偏粗、无额外彩色装饰。")

    recipe = [("ingot", None), ("ingot", None), ("ingot", None),
              ("ingot", None), ("", None), ("ingot", None),
              ("", None), ("", None), ("", None)]
    for i, (asset, count) in enumerate(recipe):
        row, col = divmod(i, 3)
        label = "金属锭" if asset == "ingot" else "空"
        slot(f"合成格 {row + 1}-{col + 1} · {label}", 239 + col * 18, 115 + row * 18, asset, count,
             note="3×3 合成格示意原料：" + ("金属锭" if asset == "ingot" else "留空") + "。相邻格间距 18px，凹槽无缝拼接。")
    lab("合成箭头", 297, 133, 24, 18, "→", size=18, weight=700, align="center",
        note="合成方向示意；文字箭头为系统字体，不是官方像素箭头贴图。")
    slot("合成结果 · 铁胸甲", 328, 133, "armor", None,
         note="合成输出格：凹槽内几乎填满的 16×16 原创像素胸甲。示例配方只作布局示意，不代表游戏真实配方。")
    lab("合成说明", 352, 122, 56, 40, "五枚锭\n合成胸甲", size=10.5, weight=500, line_height=1.4,
        note="右侧合成提示说明文字，可改成实际配方或删除。")

    lab("区块标题 · 背包", 239, 180, 162, 16, "背包 · 3×9 储物格", size=11, weight=700,
        note="背包标题。27 个储物格按经典 9 列×3 行排列，每格 18×18。")
    items = [
        ("sword", None, "星钢剑"), ("pickaxe", None, "矿工镐"), ("apple", 12, "红苹果"),
        ("potion", 3, "绯红药水"), ("torch", 32, "火把"), ("gem", 4, "潮汐宝石"),
        ("book", None, "旅者手记"), ("key", None, "遗迹钥匙"), ("bread", 8, "麦香面包"),
        ("chest", None, "木箱"), ("ingot", 16, "金属锭"), ("apple", 5, "红苹果"),
        ("torch", 12, "火把"), ("gem", 2, "潮汐宝石"), ("potion", None, "药水"),
        ("", None, ""), ("", None, ""), ("bread", 3, "麦香面包"),
        ("", None, ""), ("armor", None, "铁胸甲"), ("", None, ""), ("", None, ""),
        ("potion", None, "药水"), ("", None, ""), ("", None, ""), ("", None, ""), ("apple", None, "红苹果"),
    ]
    for i, (asset, count, label) in enumerate(items):
        row, col = divmod(i, 9)
        slot(f"背包 {row + 1}-{col + 1} · {label or '空'}", 239 + col * 18, 200 + row * 18, asset, count,
             note=(f"背包第 {row + 1} 行第 {col + 1} 格" + (f"，示例物品：{label}" if label else "，空槽位") + "。"))

    lab("区块标题 · 快捷栏", 239, 260, 162, 14, "快捷栏 · 9 格", size=10, weight=600,
        note="快捷栏标题。快捷栏与上方背包之间留出间距，是常见物品界面分区。")
    hotbar = [
        ("sword", None, "星钢剑"), ("pickaxe", None, "矿工镐"), ("apple", 12, "红苹果"),
        ("potion", 3, "绯红药水"), ("torch", 32, "火把"), ("gem", 4, "潮汐宝石"),
        ("book", None, "旅者手记"), ("key", None, "遗迹钥匙"), ("bread", 8, "麦香面包"),
    ]
    for i, (asset, count, label) in enumerate(hotbar):
        slot(f"快捷栏 {i + 1} · {label}", 239 + i * 18, 279, asset, count,
             note="底部快捷栏第 %d 格，示例物品：%s。" % (i + 1, label))

    lab("页脚 · 参考说明", 239, 304, 162, 14, "布局参考 · 非游戏内实机", size=8.5, weight=500, color="#555555",
        note="明确标注这是设计参考。导出像素风 PNG 时该提示也保留，可在副本里删除。")

    return make_doc(
        "原版灰 · 工作台与背包", "Minecraft 原版风格浅灰容器：凸起/凹入硬边、18×18 物品格、3×3合成与27+9背包的布局参考。",
        "制作 Minecraft 风格背包/工作台 GUI 的参考稿；不是官方界面，不支持直接导入游戏。GUI 3 下使用 640×360 虚拟坐标，像素风导出可获得硬边文字与线条。",
        640, 360, bg("gradient", "#334838", "#233329", 145), 2, nodes,
        screen_name="16:9 · Minecraft GUI 3（640×360 原版灰参考）")


# ===========================================================================
# 06 · 浅灰模组 · 点数存取面板 —— 按用户提供的浅灰模组界面观感设计，无任何物品格
# ===========================================================================
def example_lightgray_points_panel():
    nodes = []
    paper, ink, rim = "#c6c6c6", "#3f3f3f", "#a0a0a0"
    tag = "按浅灰模组界面的观感原创重绘的布局参考；不是游戏实机截图，不含官方贴图或字体。"

    # 整张浅灰底板：实色 #C6C6C6、深灰外框、轻微经典亮暗边，作为整个无物品格面板的窗口。
    nodes.append(N("panel", "契魂台 · 浅灰外框底板", 2, 2, 636, 476,
                   style={"fill": paper, "fill2": "", "gradientAngle": 180, "border": "#555555",
                          "borderWidth": 2, "radius": 0, "corner": "square", "bevel": True,
                          "bevelStyle": "raised", "shadow": False, "opacity": 100, "padding": 14},
                   props={"showHeader": False, "title": "", "subtitle": ""}, ah="center", av="middle",
                   note="浅灰 #C6C6C6 实色大底板 + 深灰外框；这是浅灰模组/经典工具窗口感，不是暗色 RPG 面板。" + tag))

    def label(name, x, y, w, h, text, *, size=17, weight=500, color=ink, align="left", note=""):
        nodes.append(N("label", name, x, y, w, h,
                       props={"text": text, "fontSize": size, "fontWeight": weight, "color": color,
                              "fontFamily": "mono", "align": align, "valign": "middle", "lineHeight": 1.25,
                              "letterSpacing": 0, "italic": False}, ah="center", av="middle",
                       note=note + " 文字用本机等宽系统字体的硬边近似，不是 Minecraft 位图字体。"))

    label("标题 · 契魂台", 24, 17, 240, 36, "契魂台", size=23, weight=500,
          note="左侧大标题，深灰字压浅灰底；在画布最上方最先读到的模块。")
    label("顶部数值 · 经验", 208, 45, 250, 27, "经验：0 点", size=17, align="center",
          note="顶部偏中的经验点读数，示例把数字直接写在文字里；可用文本工具改。")

    # 黑色凹入长条：与参考外观同语言的黑底、暗上左/亮下右硬边（recessed）。
    nodes.append(N("panel", "经验槽 · 黑色凹入长条", 32, 68, 576, 34,
                   style={"fill": "#000000", "fill2": "", "border": "#00000000", "borderWidth": 0,
                          "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "recessed",
                          "shadow": False, "opacity": 100, "padding": 14},
                   props={"showHeader": False, "title": "", "subtitle": ""}, ah="center", av="middle",
                   note="示例中的黑底长条（当前为空/0），用黑色填充+原版「凹入」硬边模拟黑槽白下沿；不是可执行进度控件。要动态进度可用「进度条」模块另行搭建。" + tag))
    label("余额说明 · 可存入", 40, 114, 360, 28, "可存入：240 点", size=17,
          note="长条下方左对齐的余额说明，深灰字。")

    # 深色数值框：黑色填充 + 灰色 3px 外框 + 内侧完整的 2px 凹入亮暗边线。
    nodes.append(N("panel", "数值槽 · 当前页签", 40, 194, 224, 60,
                   style={"fill": "#000000", "fill2": "", "border": rim, "borderWidth": 3,
                          "radius": 0, "corner": "square", "bevel": True, "bevelStyle": "recessed", "shadow": False, "opacity": 100, "padding": 14},
                   props={"showHeader": False, "title": "", "subtitle": ""}, ah="center", av="middle",
                   note="黑底黑槽+灰框+内侧2px凹入高光的数值显示框；示例里显示数字 1，可放等级/页签/当前选中项。" + tag))
    label("页签数字 · 1", 56, 208, 80, 32, "1", size=23, weight=500, color="#f2f2f2",
          note="黑色数值槽里的浅色数字，字号约23px，与右侧状态文字垂直居中。")
    label("状态说明 · 未绑定重生点", 282, 205, 300, 38, "未绑定重生点", size=18,
          note="数值槽右侧的深灰状态文字，告诉玩家当前没有绑定重生点。")

    def stone_button(name, x, y, w, text, action, note):
        nodes.append(N("button", name, x, y, w, 56,
                       style={"fill": "#757575", "fill2": "#636363", "gradientAngle": 180, "border": "#000000",
                              "borderWidth": 2, "radius": 0, "corner": "square", "bevel": True,
                              "bevelStyle": "raised", "shadow": False, "opacity": 100},
                       props={"label": text, "icon": "", "action": action, "tooltip": "设计标注：" + text,
                              "align": "center", "textColor": "#f2f2f2", "fontSize": 17, "fontFamily": "mono",
                              "fontWeight": 600, "letterSpacing": 0.5}, ah="center", av="middle",
                       note=note + " 深灰渐变填充+黑色2px外框+硬边raised高光，近似参考里的灰色石质按钮；实际石纹噪声未复制，用纯色/渐变+solid硬边表达。action/tooltip只是交互标注，不执行。" + tag))

    stone_button("按钮 · 存点", 40, 274, 272, "存点", "deposit_points", "第一行左：把当前点数存入，主操作之一。")
    stone_button("按钮 · 取点", 328, 274, 272, "取点", "withdraw_points", "第一行右：取出可用点数，与存点等宽并有16px间距。")
    stone_button("按钮 · 绑定重生点", 40, 342, 352, "绑定重生点", "bind_respawn", "第二行：较宽的单按钮，形成与第一行的分组差异。")

    label("底部提示 · 重生消耗", 24, 427, 580, 30, "重生 10 点，不够扣身上 10%", size=17,
          note="面板最底部的消耗/规则提示，深灰字，说明余额不足时的扣点百分比。")

    return make_doc(
        "浅灰模组 · 契魂台点数面板（无物品格）",
        "按浅灰模组界面观感原创重绘的无物品格示例：灰底深灰字、黑底凹入经验长条、黑数值槽、深灰渐变石感按钮和底部提示；用于点数存取/功能面板参考。",
        "制作 Minecraft 模组式的浅灰或白底功能面板参考稿（点数存取、状态、设置、信息面板）；示例界面不含任何背包/物品格。不是 Mojang 原版界面，不含官方素材，不加载游戏也不生成模组代码。",
        640, 480, bg("solid", paper, paper, 180), 2, nodes,
        screen_name="4:3 · 640×480 浅灰模组功能面板参考")


def main():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    examples_dir = ROOT / "示例"
    docs = ROOT.parent / "UI界面编辑器规则或文档" / "示例预览"
    examples_dir.mkdir(parents=True, exist_ok=True)
    docs.mkdir(parents=True, exist_ok=True)

    # specs 的顺序就是示例库的展示顺序：星港保留第一，两份 Minecraft 风格参考前移到第 2、3 位（第3为浅灰模组无物品格）。
    specs = [
        ("01-星港远征-主菜单.cui.json", "星港远征 · 主菜单", "深青深空氛围的游戏主菜单", "星港远征", "16:9 主菜单 · 深色氛围 · 主次按钮", "新手指引 / 深色主题 / 游戏主菜单", example_starport),
        ("05-原版灰-工作台与背包.cui.json", "原版灰 · 工作台与背包", "Minecraft 原版灰凸凹控件 · 合成/背包布局参考", "原版灰", "Minecraft 原版 · 浅灰硬边 · 18px物品格", "Minecraft / 原版灰 / 工作台 / 背包 / 合成 / 像素风 / 我的世界", example_vanilla_mc),
        ("06-浅灰模组-契魂台点数面板.cui.json", "浅灰模组 · 契魂台点数面板（无物品格）", "浅灰/白底模组功能面板 · 黑凹条灰按钮 · 零物品格", "浅灰模组·无格", "浅灰模组 · 无物品格 · 黑色数值槽 · 深灰石感按钮", "Minecraft / 我的世界 / 模组 / 浅灰 / 白色 / 无物品格 / 无背包 / 点数 / 数值槽 / 按钮 / 我的世界风格", example_lightgray_points_panel),
        ("02-旅者行囊-背包界面.cui.json", "旅者行囊 · 背包界面", "暗色 RPG 像素风背包 GUI（风格化，不是原版）", "旅者行囊", "暗色 RPG · 像素切角 · 物品栏 3×9", "RPG / 暗色像素风 / 背包 / 风格化 / minecraft尺寸参考", example_inventory),
        ("03-静屿-偏好设置.cui.json", "静屿 · 偏好设置", "浅暖纸色的记事应用设置页", "静屿", "浅色双栏 · 宋体标题 · 设置卡片", "浅色主题 / 应用设置 / 侧边导航", example_jingyu),
        ("04-边界之外-任务HUD.cui.json", "边界之外 · 任务 HUD", "透明背景的游戏 HUD 覆盖层", "边界之外", "Minecraft · 透明 HUD · 480×270", "Minecraft / HUD / 透明 PNG", example_hud),
    ]
    index = []
    for filename, title, summary, tag, tags_text, keywords, builder in specs:
        doc = builder()
        path = examples_dir / filename
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        image = painting.DocumentRenderer.render_to_image(doc, 1.0)
        preview = docs / (Path(filename).stem.replace(".cui", "") + ".png")
        image.save(str(preview), "PNG")
        index.append({
            "file": filename, "title": title, "summary": summary, "shortTag": tag,
            "description": doc["meta"]["description"], "tags": tags_text.split(" · "),
            "width": doc["screen"]["width"], "height": doc["screen"]["height"],
            "nodeCount": len(doc["nodes"]), "keywords": keywords,
        })
        print(f"OK {filename}: {len(doc['nodes'])} 个模块, {doc['screen']['width']}×{doc['screen']['height']}, preview {preview.stat().st_size} bytes")
    (examples_dir / "index.json").write_text(json.dumps({"format": "cuihom.ui-examples", "version": 1, "examples": index}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("examples index written")


if __name__ == "__main__":
    main()
