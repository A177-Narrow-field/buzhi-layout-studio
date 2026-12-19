# -*- coding: utf-8 -*-
"""16×16 像素物品图标（纯数据）。画布上用 QPainter 一格一格画，不依赖图片文件。

每件物品：名字 + 调色板（字符 → 颜色）+ 16 行、每行最多 16 个字符的像素表。
'.' 是透明；不足 16 列的行会自动补点。想加新图标，照这个格式往 ASSETS 里塞一条即可。
"""
from __future__ import annotations

from functools import lru_cache

GRID = 16


def _make(name, palette, rows):
    clean = []
    for i, row in enumerate(rows):
        if len(row) > GRID:
            raise ValueError(f"像素图标 {name} 第 {i + 1} 行超过 16 列：{len(row)}")
        clean.append(row.ljust(GRID, "."))
    while len(clean) < GRID:
        clean.append("." * GRID)
    if len(clean) > GRID:
        raise ValueError(f"像素图标 {name} 超过 16 行")
    return {"name": name, "palette": palette, "rows": tuple(clean)}


ASSETS = {
    "sword": _make("星钢剑", {
        "O": "#17212f", "H": "#f6feff", "W": "#bce8ef", "S": "#6ab8cc",
        "G": "#f3c266", "g": "#b77a36", "B": "#805233",
    }, [
        "       OO       ",
        "      OHWO      ",
        "      OHWO      ",
        "      OHWO      ",
        "      OWSO      ",
        "      OWSO      ",
        "      OWSO      ",
        "      OWSO      ",
        "      OWSO      ",
        "      OWSO      ",
        "   OGGGGGGGGO   ",
        "   OOgGGGGggO   ",
        "      OBBO      ",
        "      OBBO      ",
        "      OBBO      ",
        "     OBBBBO     ",
    ]),
    "pickaxe": _make("矿工镐", {
        "O": "#18232f", "A": "#d2e4ec", "B": "#94afc0", "C": "#5f7b91",
        "D": "#b0733e", "E": "#6e4528",
    }, [
        "....OOO..OOO....",
        "..OOAAAOOAAAOO..",
        ".OAABBAAAABBAAO.",
        ".OABBBBBBBBBBAO.",
        "..OABBBBBBBBAO..",
        "...OOBBBBBBOO...",
        ".....OODDOO.....",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......ODEO......",
        "......OOOO......",
    ]),
    "apple": _make("红苹果", {
        "S": "#8a5733", "G": "#83dc98", "g": "#42aa6c", "R": "#e65b67",
        "L": "#ffad9d", "D": "#9f2d45",
    }, [
        ".......SS.......",
        ".......SS...GG..",
        ".......SS..Ggg..",
        "....RRSSRRRGGg..",
        "..RRLLLLRRRRRR..",
        "..RRLLRRRRRRRR..",
        "..RRRRRRRRRRRR..",
        "..RRRRRRRRRDRR..",
        "..DRRRRRRRRDRR..",
        "..DRRRRRRRDDRR..",
        "...DRRRRRRDRR...",
        "...DDRRRRRRD....",
        "....DDRRRDD.....",
        "......DDDD......",
    ]),
    "potion": _make("绯红药水", {
        "O": "#192434", "C": "#d6a068", "c": "#8e5d38", "G": "#c2ecff",
        "g": "#5db4d7", "P": "#ef6aa6", "p": "#a83f7f", "L": "#ffd3e8",
    }, [
        "......cccc......",
        "......cCCc......",
        "......cCCc......",
        "......OGgO......",
        "......OGgO......",
        ".....OOGgOO.....",
        "....OGGggggO....",
        "...OGGggggggO...",
        "..OGGggggggggO..",
        "..OGgLPPPPPPPgO.",
        "..OGLLPPPPPPPpO.",
        "..OGLPPPPPPPppO.",
        "..OGPPPPPPPPppO.",
        "..OGPPPPPPPpppO.",
        "..OGppppppppppO.",
        "...OOgggggggOO..",
    ]),
    "torch": _make("暖光火把", {
        "O": "#1b2531", "W": "#aa6d3c", "w": "#6e4528", "F": "#ffd36a",
        "H": "#fff3c0", "Y": "#ff9f43", "R": "#ee5e4e",
    }, [
        ".......FF.......",
        "......FHHF......",
        ".....FHHYYF.....",
        ".....FHYYYF.....",
        ".....FYYRYF.....",
        "......YYRY......",
        ".....OYYYYO.....",
        "......OWWO......",
        "......OWwO......",
        "......OWwO......",
        "......OWwO......",
        "......OWwO......",
        "......OWwO......",
        "......OWwO......",
        "......OWwO......",
        "......OOOO......",
    ]),
    "gem": _make("潮汐宝石", {
        "O": "#17253a", "W": "#f1feff", "L": "#b8f7ff", "C": "#5dd9f2",
        "B": "#2a9bce", "D": "#1a5b99",
    }, [
        "......OOOO......",
        "....OOLLCCOO....",
        "...OLLLCCCBBO...",
        "..OLLCCCCBBBBO..",
        "..OCCCCBBBBBBO..",
        "..OCCBBBBBBBBO..",
        "...OCBBBBBBBO...",
        "....OCBBBBBO....",
        ".....OCBBBO.....",
        "......OCBO......",
        ".......OO.......",
    ]),
    "book": _make("旅者手记", {
        "O": "#1c1c2b", "B": "#3d5dad", "b": "#263d7e", "G": "#f1c15d",
        "P": "#f4ecd8", "p": "#c8bda8", "R": "#d9535e",
    }, [
        "...OOOOOOOOOO...",
        "..OBBBBBBBBBBO..",
        "..OBBGGGGGGBBO..",
        "..OBBGbbbbGBBO..",
        "..OBBGbbbbGBBO..",
        "..OBBGGGGGGBBO..",
        "..OBBBBBBBBBBO..",
        "..OBBBBBBBBBBO..",
        "..OPPPPPPPPPPO..",
        "..OPpppppppppO..",
        "...OOOOOOOOOO...",
    ]),
    "key": _make("遗迹钥匙", {
        "O": "#2c2433", "G": "#f3c869", "g": "#bd8c3f", "H": "#fff0b3",
    }, [
        ".....OOOOOO.....",
        "....OGGGGGGO....",
        "...OGGHHGGGGO...",
        "...OGHGGGGGGO...",
        "...OGHGGGGGGO...",
        "...OGGHHGGGGO...",
        "....OGGGGGGO....",
        ".....OOGGOO.....",
        ".......GgO......",
        "......OGgO......",
        "......OGgO......",
        "......OGgOGO....",
        "......OGgO......",
        "......OGgOGO....",
        "......OGgO......",
        "......OOOO......",
    ]),
    "bread": _make("麦香面包", {
        "O": "#3a271d", "B": "#e1a354", "L": "#ffd48a", "D": "#b77638",
        "S": "#f3c170",
    }, [
        "......OOOO......",
        "....OOLLLLOO....",
        "...OLLSSSSLLO...",
        "..OLSSBBBBSSLO..",
        "..OLSBBDDBBBSO..",
        ".OLSSBBDDDDBBSO.",
        ".OLSSBBDDDDBBSO.",
        ".OLSSBBDDDDBBSO.",
        ".OLSSBBDDDDBBSO.",
        "..OOSSSBBBSSOO..",
        "...OOOSSSSOOO...",
        ".....OOOOOO.....",
    ]),
    "chest": _make("橡木宝箱", {
        "O": "#271b21", "L": "#b97c48", "W": "#8f5b36", "w": "#69422a",
        "D": "#44291f", "G": "#f4ca68", "g": "#b9853b",
    }, [
        ".OOOOOOOOOOOOOO.",
        ".OLLLLLLLLLLLLO.",
        ".OLLLLLLLLLLLLO.",
        ".OWWWWWWWWWWWWO.",
        ".OOOOOOOOOOOOOO.",
        ".OWWWWGggGWWWWO.",
        ".OWWWWGggGWWWWO.",
        ".OWWWWGGGGWWWWO.",
        ".OWwwWWWWWWwwWO.",
        ".OwwwWWWWWWwwwO.",
        ".OwwwwwwwwwwwwO.",
        "..OOOOOOOOOOOO..",
    ]),
    "ingot": _make("星银锭", {
        "O": "#172330", "L": "#eff9ff", "M": "#b5d0df", "S": "#789db6",
        "D": "#456781",
    }, [
        "................",
        ".....OOOOOO.....",
        "....OLLLLLLO....",
        "...OLMMMMMMMO...",
        "..OLMMSSSSSSMO..",
        ".OLMMSSSSSSSSMO.",
        ".OLMSSSSDDDDSSO.",
        ".OLSSSSDDDDSSSO.",
        "..OOSSSSSSSSOO..",
        "....OOOOOOOO....",
    ]),
    "armor": _make("巡林胸甲", {
        "O": "#192636", "L": "#d4e4ec", "M": "#9bb5c6", "S": "#648096",
        "D": "#405a72", "G": "#f1c15f",
    }, [
        "..OOOO....OOOO..",
        ".OLLLLO..OLLLLO.",
        ".OLLMMO..OMMMMO.",
        ".OLLMMMOOMMMMMO.",
        "..OLLMMMMMMMMO..",
        "..OLMMMMGGMMMO..",
        "..OMMMSSGGSSSO..",
        "..OMMSSSSSSSDO..",
        "..OMMSSSSSSSMO..",
        "..OMMSSSSSSSMO..",
        "..OSSSSSSSSSSO..",
        "..OOSSSSSSSSOO..",
        "...OOOOOOOOOO...",
    ]),
}

# 物品选择面板的展示顺序（12 个图标）
ASSET_ORDER = ["sword", "pickaxe", "apple", "potion", "torch", "gem",
               "book", "key", "bread", "chest", "ingot", "armor"]


def asset_name(asset_id: str) -> str:
    item = ASSETS.get(asset_id)
    return item["name"] if item else ""


def asset_pixels(asset_id: str):
    """产出 (列, 行, 颜色字符串)，只返回非透明像素。"""
    item = ASSETS.get(asset_id)
    if not item:
        return []
    palette = item["palette"]
    out = []
    for y, row in enumerate(item["rows"]):
        for x, ch in enumerate(row):
            if ch != "." and ch in palette:
                out.append((x, y, palette[ch]))
    return out


@lru_cache(maxsize=64)
def asset_svg(asset_id: str, size: int = 64) -> str:
    """生成图标预览用的 SVG 字符串（QIcon 通过 QSvgRenderer 渲染）。"""
    item = ASSETS.get(asset_id)
    if not item:
        return ""
    cell = size / GRID
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}" shape-rendering="crispEdges">']
    for x, y, color in asset_pixels(asset_id):
        parts.append(f'<rect x="{x * cell:.3f}" y="{y * cell:.3f}" width="{cell + .05:.3f}" height="{cell + .05:.3f}" fill="{color}"/>')
    parts.append("</svg>")
    return "".join(parts)
