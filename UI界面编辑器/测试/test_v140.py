# -*- coding: utf-8 -*-
"""v1.4.0：属性精简/完整、库卡片防截断、默认空白控件、可拉伸物品格阵、画布右键。
纯数据回归不需要窗口；真实控件/真实鼠标拖动走 GuiCase（完整旧回归由它另切完整模式）。
"""
from __future__ import annotations

import base64
import copy
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from qt_test_utils import get_app

from app import catalog as C
from app import library as LIB
from app import model as M
from app import modules as MOD
from app.painting import DocumentRenderer
from app.widgets import ToggleSwitch
from test_ui import GuiCase
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton


class SlotGridModelTests(unittest.TestCase):
    def _slot(self, asset="gem", width=44, height=44):
        return C.create_node("slot", {"name": "可拉伸物品格", "frame": {"x": 120, "y": 80, "width": width, "height": height},
                                      "props": {"assetId": asset, "glyph": "★", "count": 3}})

    def test_normalisation_clamps_bad_grid_and_legacy_slots_stay_unchanged(self):
        self.assertIsNone(C.normalise_slot_grid(None))
        self.assertIsNone(C.normalise_slot_grid([3, 9]))
        default = C.normalise_slot_grid({})
        self.assertEqual(default, C.SLOT_GRID_DEFAULT)
        self.assertEqual((default["rows"], default["cols"], default["fixedSize"]), (2, 2, True))
        self.assertEqual((default["gap"], default["cellWidth"], default["cellHeight"]), (4, 44, 44))
        # 行/列/间距/格子大小的钳制；常用单元格总数不超过600，超出时缩列。
        huge = C.normalise_slot_grid({"rows": 999, "cols": 999, "gap": 999, "cellWidth": 1, "cellHeight": 9999,
                                      "fixedSize": False})
        self.assertEqual((huge["rows"], huge["cols"], huge["gap"]), (40, 15, 24))
        self.assertEqual((huge["cellWidth"], huge["cellHeight"], huge["fixedSize"]), (8, 400, False))
        self.assertEqual(huge["rows"] * huge["cols"], 600)
        low = C.normalise_slot_grid({"rows": 0, "cols": -3, "gap": -5, "cellWidth": 0, "cellHeight": -1,
                                     "fixedSize": "yes"})
        self.assertEqual((low["rows"], low["cols"], low["gap"]), (1, 1, 0))
        self.assertEqual((low["cellWidth"], low["cellHeight"], low["fixedSize"]), (8, 8, True))
        self.assertIs(C.normalise_slot_grid({"fixedSize": 0})["fixedSize"], False)
        self.assertIs(C.normalise_slot_grid({"fixedSize": 1})["fixedSize"], True)
        weird = C.normalise_slot_grid({"rows": True, "cols": "x", "gap": float("inf"), "cellWidth": float("nan"),
                                       "fixedSize": "bad"})
        self.assertEqual((weird["rows"], weird["cols"], weird["gap"], weird["cellWidth"], weird["fixedSize"]),
                         (2, 2, 4, 44, True))

        doc = M.create_blank_document("普通物品格不变")
        doc["nodes"].append(self._slot())
        normal = M.normalise_document(doc)
        self.assertNotIn("slotGrid", normal["nodes"][0]["props"])
        self.assertEqual(M.normalise_document(normal), normal)

        doc["nodes"][0]["props"]["slotGrid"] = {"rows": 2, "cols": 4, "gap": 6, "fixedSize": False,
                                                 "cellWidth": 39.5, "cellHeight": 41.25}
        saved = M.normalise_document(doc)
        self.assertEqual(saved["nodes"][0]["props"]["slotGrid"],
                         {"rows": 2, "cols": 4, "gap": 6, "fixedSize": False, "cellWidth": 39.5, "cellHeight": 41.25})
        self.assertEqual(M.get_slot_grid(saved["nodes"][0]), saved["nodes"][0]["props"]["slotGrid"])
        self.assertIsNone(M.get_slot_grid(C.create_node("panel")))

    def test_enable_update_fixed_switch_stretch_reset_and_independent_copies(self):
        node = self._slot(width=36, height=30)
        before_style = copy.deepcopy(node["style"])
        self.assertFalse(M.enable_slot_grid(C.create_node("panel")))
        self.assertFalse(M.update_slot_grid(node, cols=4))
        self.assertTrue(M.enable_slot_grid(node))
        self.assertEqual(node["props"]["slotGrid"], {"rows": 2, "cols": 2, "gap": 4, "fixedSize": True,
                                                     "cellWidth": 36.0, "cellHeight": 30.0})
        self.assertEqual((node["frame"]["x"], node["frame"]["y"], node["frame"]["width"], node["frame"]["height"]),
                         (120, 80, 76, 64))  # 2*36+1*4，2*30+1*4
        snap = copy.deepcopy(node)
        self.assertFalse(M.enable_slot_grid(node))  # 已经启用的格阵不重复套娃
        self.assertEqual(node, snap)
        # 取副本修改不会污染文档节点。
        copy_grid = M.get_slot_grid(node)
        copy_grid["cols"] = 99
        self.assertEqual(node["props"]["slotGrid"]["cols"], 2)

        self.assertTrue(M.update_slot_grid(node, cols=11))
        self.assertEqual(node["frame"]["width"], 436)  # 11*36+10*4
        self.assertTrue(M.update_slot_grid(node, rows=3))  # 默认2行改成3行
        self.assertEqual(node["frame"]["height"], 98)  # 3*30+2*4
        self.assertTrue(M.update_slot_grid(node, gap=6))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (456, 102))  # 3*30+2*6
        # 关掉固定大小：行列/间距变，但外框不动；单格由外框均分。
        self.assertTrue(M.update_slot_grid(node, fixedSize=False))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (456, 102))
        self.assertTrue(M.update_slot_grid(node, cols=4))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (456, 102))
        grid = M.get_slot_grid(node)
        rect = C.slot_grid_rects(456, 102, grid)
        self.assertEqual(len(rect), 12)
        self.assertAlmostEqual(rect[0][2], 109.5)
        self.assertAlmostEqual(rect[0][3], 30.0)
        self.assertEqual(len(set((round(w, 4), round(h, 4)) for _, _, w, h in rect)), 1)
        # 重新固定：锁住当前实际显示尺寸109.5×30，而不是跳回历史36×30；外框仍为456×102。
        self.assertTrue(M.update_slot_grid(node, fixedSize=True))
        self.assertEqual((node["props"]["slotGrid"]["cellWidth"], node["props"]["slotGrid"]["cellHeight"]), (109.5, 30.0))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (456, 102))
        self.assertFalse(M.update_slot_grid(node, cols=4))  # 没有实际变化不算编辑
        self.assertTrue(M.update_slot_grid(node, cols=5))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (571.5, 102))
        self.assertEqual(node["style"], before_style)
        self.assertEqual(node["props"]["glyph"], "★")
        self.assertTrue(M.reset_slot_grid(node))
        self.assertNotIn("slotGrid", node["props"])
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (109.5, 30.0))
        self.assertEqual(node["props"]["glyph"], "★")
        self.assertFalse(M.reset_slot_grid(node))

    def test_fit_drag_target_snaps_to_whole_columns_rows_and_bounds(self):
        grid = dict(C.SLOT_GRID_DEFAULT)
        fit = C.fit_slot_grid_to_size(grid, 500, 250)
        self.assertEqual((fit["cols"], fit["rows"]), (11, 5))  # 最接近500/48=10.42列，250/48=5.21行
        self.assertEqual((fit["width"], fit["height"]), (524, 236))
        tiny = C.fit_slot_grid_to_size(grid, 1, 1)
        self.assertEqual((tiny["cols"], tiny["rows"], tiny["width"], tiny["height"]), (1, 1, 44, 44))
        wide = C.fit_slot_grid_to_size(grid, 100000, 1)
        self.assertEqual((wide["cols"], wide["rows"]), (40, 1))
        self.assertEqual((wide["width"], wide["height"]), (1916, 44))
        both = C.fit_slot_grid_to_size(grid, 100000, 100000)
        self.assertEqual((both["cols"], both["rows"], both["cols"] * both["rows"]), (15, 40, 600))
        self.assertEqual((both["width"], both["height"]), (716, 1916))

        node = self._slot()
        M.enable_slot_grid(node)
        self.assertTrue(M.stretch_slot_grid_to_frame(node, width=1000, height=300))
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (21, 6))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (1004, 284))
        # 只改宽：高目标沿用当前外框，行数保持能容纳当前格子高度的最近整行。
        self.assertTrue(M.stretch_slot_grid_to_frame(node, width=100))
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (2, 6))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (92, 284))
        self.assertEqual((node["frame"]["x"], node["frame"]["y"]), (120, 80))
        frozen = copy.deepcopy(node)
        M.update_slot_grid(node, fixedSize=False)
        self.assertFalse(M.stretch_slot_grid_to_frame(node, width=800, height=800))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (92, 284))
        self.assertIsNotNone(frozen["props"]["slotGrid"])

    def test_explode_makes_independent_slots_preserves_order_content_and_cap(self):
        grid_node = self._slot(asset="gem")
        grid_node["id"] = "grid_original"
        grid_node["name"] = "背包格阵"
        grid_node["style"]["fill"] = "#223344"
        M.enable_slot_grid(grid_node, rows=3, cols=9)  # 拆格通用性用27格；默认2×2另由启用/UI用例覆盖
        before, after = C.create_node("panel", {"name": "前面"}), C.create_node("panel", {"name": "后面"})
        doc = {"nodes": [before, grid_node, after]}
        ids = M.explode_slot_grid(doc, grid_node["id"])
        self.assertEqual(len(ids), 27)
        self.assertEqual(len(set(ids)), 27)
        self.assertEqual([n["id"] for n in doc["nodes"][:2]], [before["id"], ids[0]])
        self.assertEqual(doc["nodes"][28]["id"], after["id"])
        cells = C.slot_grid_rects(grid_node["frame"]["width"], grid_node["frame"]["height"], grid_node["props"]["slotGrid"])
        for i, (nid, (cx, cy, cw, ch)) in enumerate(zip(ids, cells)):
            piece = doc["nodes"][i + 1]
            self.assertEqual((piece["id"], piece["type"]), (nid, "slot"))
            self.assertNotIn("slotGrid", piece["props"])
            self.assertEqual((piece["props"]["assetId"], piece["props"]["glyph"], piece["props"]["count"]), ("gem", "★", 3))
            self.assertEqual((piece["style"]["fill"], piece["style"]["border"]), ("#223344", grid_node["style"]["border"]))
            self.assertEqual(piece["name"], f"背包格阵 · {i + 1:02d}")
            self.assertEqual((piece["frame"]["x"], piece["frame"]["y"]), (120 + cx, 80 + cy))
            self.assertEqual((piece["frame"]["width"], piece["frame"]["height"]), (cw, ch))
            piece["props"]["assetId"] = f"private_{i}"
            piece["frame"]["x"] += 1
        self.assertEqual(doc["nodes"][1]["props"]["assetId"], "private_0")
        self.assertEqual(doc["nodes"][2]["props"]["assetId"], "private_1")
        self.assertEqual(len(doc["nodes"][1:28]), 27)
        self.assertEqual(M.explode_slot_grid(doc, "不存在"), [])
        self.assertEqual(M.explode_slot_grid(doc, before["id"]), [])  # 非格阵节点不变

        another = self._slot()
        another["id"] = "almost_full"
        M.enable_slot_grid(another, rows=10, cols=20)  # 200格
        full = {"nodes": [{"id": f"f{i}"} for i in range(M.MAX_NODES - 1)] + [another]}
        self.assertEqual(len(full["nodes"]), M.MAX_NODES)
        snapshot = copy.deepcopy(full)
        self.assertEqual(M.explode_slot_grid(full, another["id"]), [])  # 199+200 > 1000：拒绝整个操作
        self.assertEqual(full, snapshot)

    def test_ai_brief_describes_one_node_many_cells_and_independent_explode_option(self):
        node = self._slot()
        M.enable_slot_grid(node)
        doc = M.create_blank_document("格阵说明")
        doc["nodes"].append(node)
        brief = M.build_ai_brief(M.normalise_document(doc))
        self.assertIn("拉伸为同尺寸物品格阵：2行×2列共4格", brief)
        self.assertIn("间距4px", brief)
        self.assertIn("单格固定尺寸=44.0×44.0px（固定）", brief)
        self.assertIn("每格重复相同槽位样式/图标/角标，由一个节点绘制", brief)
        self.assertIn("需要各自独立内容时在软件内拆成独立格子", brief)
        M.update_slot_grid(node, fixedSize=False, rows=2, cols=4)
        unfixed = M.build_ai_brief(doc)
        self.assertIn("2行×4列共8格", unfixed)
        self.assertIn("（随外框拉伸）", unfixed)


class SlotGridPaintingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def _doc(self, asset="gem", count=3, glyph=""):
        node = C.create_node("slot", {"frame": {"x": 24, "y": 20, "width": 44, "height": 44},
                                      "props": {"assetId": asset, "glyph": glyph, "count": count},
                                      "style": {"fill": "#182838", "border": "#74889a"}})
        M.enable_slot_grid(node, rows=3, cols=9)  # 这里测大格阵27格渲染；默认2×2另测
        doc = M.create_blank_document("格阵渲染")
        doc["nodes"].append(node)
        return doc, node

    def test_png_draws_all_27_cells_with_real_transparent_gaps_and_repeated_icons(self):
        doc, node = self._doc()
        img = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        plain_doc = copy.deepcopy(doc)
        plain_doc["nodes"][0]["props"].update({"assetId": "", "count": None})
        plain = DocumentRenderer.render_to_image(plain_doc, 1.0, background=False)
        frame, grid = node["frame"], node["props"]["slotGrid"]
        cells = C.slot_grid_rects(frame["width"], frame["height"], grid)
        self.assertEqual(len(cells), 27)
        icon_deltas = []
        for j, (cx, cy, cw, ch) in enumerate(cells):
            x0, y0 = round(frame["x"] + cx), round(frame["y"] + cy)
            # 每格中心是不透明的槽面，且叠有宝石；没画图标时中心不同。
            cx0, cy0 = x0 + round(cw / 2), y0 + round(ch / 2)
            self.assertEqual(img.pixelColor(cx0, cy0).alpha(), 255, j)
            self.assertEqual(plain.pixelColor(cx0, cy0).alpha(), 255, j)
            changed = 0
            for yy in range(y0 + 6, y0 + int(ch) - 6):
                for xx in range(x0 + 6, x0 + int(cw) - 6):
                    if img.pixel(xx, yy) != plain.pixel(xx, yy):
                        changed += 1
            icon_deltas.append(changed)
            self.assertGreater(changed, 200, f"第{j + 1}格没有重复画出宝石图标（仅{changed}像素变化）")
            # 相邻列的间距中心（不在任一格子内）应透出透明画布，不是实心大黑块。
            if j % grid["cols"] < grid["cols"] - 1:
                gx = x0 + int(cw) + grid["gap"] // 2
                self.assertEqual(img.pixelColor(gx, cy0).alpha(), 0, f"列间空隙{j}")
            if j // grid["cols"] < grid["rows"] - 1:
                gy = y0 + int(ch) + grid["gap"] // 2
                self.assertEqual(img.pixelColor(cx0, gy).alpha(), 0, f"行间空隙{j}")
        self.assertEqual(len(set(icon_deltas)), 1)  # 27格内图标像素变化量完全一致（不是只有第一格有图标）
        self.assertEqual(img.size(), plain.size())
        # 格阵只是同尺寸重复，不会撑出节点frame以外。
        self.assertEqual(img.pixelColor(round(frame["x"] + frame["width"] + 2), round(frame["y"] + 22)).alpha(), 0)

    def test_one_cell_grid_matches_legacy_slot_and_opacity_applies_to_every_cell(self):
        legacy = self._doc()[0]
        node = legacy["nodes"][0]
        M.update_slot_grid(node, rows=1, cols=1, fixedSize=False)
        node["frame"].update({"width": 44, "height": 44})
        old_style = copy.deepcopy(node)
        old_style["props"].pop("slotGrid")
        legacy_doc = copy.deepcopy(legacy)
        legacy_doc["nodes"] = [old_style]
        grid_img = DocumentRenderer.render_to_image(legacy, 1.0, background=False)
        old_img = DocumentRenderer.render_to_image(legacy_doc, 1.0, background=False)
        for y in range(44):
            for x in range(44):
                self.assertEqual(grid_img.pixel(x + 24, y + 20), old_img.pixel(x + 24, y + 20))
        # opacity=50 由通用节点层统一生效，每个格子一致半透明而不是只有第一格。
        faded = copy.deepcopy(self._doc()[0])
        faded["nodes"][0]["style"]["opacity"] = 50
        faint = DocumentRenderer.render_to_image(faded, 1.0, background=False)
        f0 = faded["nodes"][0]["frame"]
        for cx, cy, cw, ch in C.slot_grid_rects(f0["width"], f0["height"], faded["nodes"][0]["props"]["slotGrid"]):
            # 取格子上缘的槽面像素（避开中央图标本身自带的半透明高光），50%应为约127。
            alpha = faint.pixelColor(round(f0["x"] + cx + cw / 2), round(f0["y"] + cy + 5)).alpha()
            self.assertGreaterEqual(alpha, 123)
            self.assertLessEqual(alpha, 132)

    def test_unfixed_same_box_uniform_cells_and_svg_has_27_independent_repeated_groups(self):
        doc, node = self._doc(glyph="✦")
        M.update_slot_grid(node, rows=2, cols=4, gap=6, fixedSize=False)
        node["frame"].update({"width": 320, "height": 100})
        img = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        fx, fy, fw, fh = (node["frame"][k] for k in ("x", "y", "width", "height"))
        cells = C.slot_grid_rects(fw, fh, node["props"]["slotGrid"])
        self.assertEqual(len(cells), 8)
        self.assertAlmostEqual(cells[0][2], (320 - 3 * 6) / 4)
        self.assertAlmostEqual(cells[0][3], (100 - 6) / 2)
        for cx, cy, cw, ch in cells:
            self.assertEqual(img.pixelColor(round(fx + cx + cw / 2), round(fy + cy + ch / 2)).alpha(), 255)

        doc, node = self._doc()
        svg = DocumentRenderer.export_svg(doc)
        root = ET.fromstring(svg)
        groups = [e for e in root.iter() if e.tag.endswith("g") and "data-slot-cell" in e.attrib]
        self.assertEqual(len(groups), 27)
        self.assertEqual([g.attrib["data-slot-cell"] for g in groups], [str(i) for i in range(27)])
        signatures = []
        for g in groups:
            rects = sum(1 for e in g.iter() if e.tag.endswith("rect"))
            texts = sum(1 for e in g.iter() if e.tag.endswith("text"))
            paths = sum(1 for e in g.iter() if e.tag.endswith("path"))
            signatures.append((rects, texts, paths))
        self.assertEqual(len(set(signatures)), 1)
        self.assertGreater(signatures[0][0], 20)  # 宝石由像素方块重复在每格
        self.assertEqual(signatures[0][1], 1)      # 每格重复数量角标3
        self.assertGreaterEqual(signatures[0][2], 1)  # 每格独立槽面路径
        clip_ids = [e.attrib["id"] for e in root.iter() if e.tag.endswith("clipPath")]
        self.assertEqual(len(clip_ids), len(set(clip_ids)))
        self.assertEqual(len(clip_ids), 27)
        # QtSvg 真加载一遍，确保每格局部坐标没有错位/黑块。
        from PySide6.QtGui import QPainter
        from PySide6.QtSvg import QSvgRenderer
        renderer = QSvgRenderer()
        self.assertTrue(renderer.load(bytearray(svg.encode("utf-8"))))
        rendered = QImage(960, 540, QImage.Format.Format_ARGB32)
        rendered.fill(0)
        painter = QPainter(rendered)
        renderer.render(painter)
        painter.end()
        for cx, cy, cw, ch in C.slot_grid_rects(doc["nodes"][0]["frame"]["width"], doc["nodes"][0]["frame"]["height"],
                                               doc["nodes"][0]["props"]["slotGrid"]):
            px, py = round(24 + cx + cw / 2), round(20 + cy + ch / 2)
            self.assertGreater(rendered.pixelColor(px, py).alpha(), 250, f"SVG格中心 ({px},{py})")
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                self.assertEqual(rendered.pixelColor(px + dx, py + dy).alpha(), 255)


class BlankProgressV141Tests(unittest.TestCase):
    """v1.4.1：关闭“插入时带示例文字”后，进度条不是只清标签，而是整块文字头都不显示。"""

    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def test_blank_library_progress_hides_label_number_and_percent_but_keeps_fill_value(self):
        sample = MOD.build_item("base_progress")[0]
        self.assertEqual((sample["props"]["label"], sample["props"]["showLabel"], sample["props"]["showValue"],
                          sample["props"]["suffix"], sample["props"]["value"]), ("进度", True, True, "%", 64))
        blank = copy.deepcopy(sample)
        MOD.blank_library_text([blank])
        self.assertEqual(blank["props"]["label"], "")
        self.assertIs(blank["props"]["showLabel"], False)
        self.assertIs(blank["props"]["showValue"], False)
        self.assertEqual(blank["props"]["suffix"], "")
        self.assertEqual(blank["props"]["value"], 64)  # 填充到64%不变，只隐藏数字文字头
        self.assertEqual(blank["style"], sample["style"])
        # 开关开启所用的原始示例没有被函数污染：仍显示标签、64和百分号。
        self.assertEqual((sample["props"]["label"], sample["props"]["showValue"], sample["props"]["suffix"]), ("进度", True, "%"))

        def svg_for(node):
            doc = M.create_blank_document("进度条文字开关")
            doc["nodes"].append(node)
            return DocumentRenderer.export_svg(M.normalise_document(doc))

        def texts(svg):
            root = ET.fromstring(svg)
            return [e.text for e in root.iter() if e.tag.endswith("text")]

        normal_texts = texts(svg_for(copy.deepcopy(sample)))
        self.assertIn("进度", normal_texts)
        self.assertIn("64%", normal_texts)
        blank_svg = svg_for(blank)
        self.assertEqual(texts(blank_svg), [])  # PNG/SVG共用的显示标志：标签与数值/百分号整个文字头都不存在
        self.assertNotIn("64%", blank_svg)
        self.assertNotIn("<text", blank_svg)

        # PNG：原示例顶部22px文字头里有像素；空白进度条整条都是轨道/填充，填充比例仍是64%而非清空成0%。
        def image_for(node):
            doc = M.create_blank_document("进度条文字开关")
            doc["nodes"].append(node)
            return DocumentRenderer.render_to_image(M.normalise_document(doc), 1.0, background=False)

        normal = image_for(copy.deepcopy(sample))
        blank_img = image_for(copy.deepcopy(blank))
        diffs = sum(normal.pixel(x, y) != blank_img.pixel(x, y) for y in range(22) for x in range(240))
        self.assertGreater(diffs, 200)
        # 无文字头时进度填充从y=0开始；左端是亮青渐变（不是空轨道），右侧32%仍是深色轨道。
        left = blank_img.pixelColor(20, 10)
        right = blank_img.pixelColor(225, 10)
        self.assertGreater(left.green(), 120)
        self.assertLess(max(right.red(), right.green(), right.blue()), 60)
        self.assertEqual(blank_img.pixelColor(20, 10).alpha(), 255)


class InspectorModesV140Tests(GuiCase):
    def test_default_is_simple_and_switching_mode_is_view_only_then_full_sticks_to_new_selection(self):
        from app.main_window import MainWindow
        self.assertEqual(self.default_inspector_mode, "simple")
        self.assertEqual(self.win.inspector.mode, "full")
        self.assertEqual(self.win.inspector.mode_control.isChecked(), True)
        self.assertTrue(self.win.inspector.mode_bar.isVisible())
        # v1.4.1：属性显示是一个二态开关（开=完整，关=精简），不是两个分段选项按钮。
        self.assertIsInstance(self.win.inspector.mode_control, ToggleSwitch)
        self.assertEqual(self.win.inspector.mode_control.objectName(), "inspectorModeSwitch")
        self.assertEqual(self.win.inspector.mode_value_label.text(), "完整")
        self.assertFalse(any(b.text() in ("精简", "完整") for b in self.win.inspector.mode_bar.findChildren(QPushButton)))
        self.win.inspector.mode_control.click()
        self.pump(4)
        self.assertEqual(self.win.inspector.mode, "simple")
        self.assertEqual(self.win.inspector.mode_control.isChecked(), False)
        self.assertEqual(self.win.inspector.mode_value_label.text(), "精简")
        self.replace_with_blank("精简切换不改数据")
        self.win.add_library_item("base_button")
        button = self.win.store.selected_nodes()[0]
        self.assertEqual(button["props"]["label"], "")  # 默认空白
        self.win.store.finish_edit()
        before = copy.deepcopy(self.win.store.doc)
        history, dirty, selection = len(self.win.store.past), self.win.store.dirty, list(self.win.store.selection)
        settings_before = copy.deepcopy(self.win.settings) if isinstance(getattr(self.win, "settings", None), dict) else None
        simple_paths = [b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"]
        self.assertIn("props.label", simple_paths)
        self.assertIn("props.fontSize", simple_paths)
        self.assertIn("props.textColor", simple_paths)
        self.assertIn("style.fill", simple_paths)
        self.assertIn("frame.width", simple_paths)
        self.assertTrue(any(p.startswith("frame.") for p in simple_paths))
        self.assertFalse(any(p.startswith("constraints.") for p in simple_paths))
        self.assertFalse(any(p.startswith("style.shadow") or p in ("props.action", "props.icon", "props.hotkey", "style.border")
                             for p in simple_paths))

        self.win.inspector.mode_control.click()
        self.pump(4)
        self.assertEqual(self.win.inspector.mode, "full")
        self.assertEqual(self.win.inspector.mode_value_label.text(), "完整")
        full_paths = [b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"]
        for path in ("props.label", "props.action", "props.icon", "props.hotkey", "style.shadow", "style.border",
                     "constraints.h", "constraints.v"):
            self.assertIn(path, full_paths)
        self.assertGreater(len(full_paths), len(simple_paths) + 4)
        # 切显示不写工程、不添历史、不改选择/脏状态/全局设置。
        self.assertEqual(self.win.store.doc, before)
        self.assertEqual((len(self.win.store.past), self.win.store.dirty, self.win.store.selection),
                         (history, dirty, selection))
        if settings_before is not None:
            self.assertEqual(self.win.settings, settings_before)
        # 新建一条选择仍保持用户刚选的完整模式。
        self.win.add_library_item("base_label")
        self.win.store.set_selection([button["id"]])
        self.pump(3)
        self.assertEqual(self.win.inspector.mode, "full")
        self.assertIn("props.action", [b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"])
        # 另一个新窗口（等同重新打开软件）默认还是精简，不偷偷沿用上窗口的显示模式。
        with tempfile.TemporaryDirectory(prefix="buzhi_test_fresh_") as td:
            from app.storage import Storage
            other = MainWindow(Storage(str(Path(td) / "用户数据")))
            try:
                other.show()
                self.pump(4)
                self.assertEqual(other.inspector.mode, "simple")
                self.assertEqual(other.inspector.mode_control.isChecked(), False)
                self.assertEqual(other.inspector.mode_value_label.text(), "精简")
                self.assertTrue(other.inspector.mode_bar.isVisible())
            finally:
                other.close()
                self.pump(2)

    def test_each_simple_type_hides_advanced_bindings_that_full_brings_back(self):
        self.win.inspector.set_mode("simple")
        self.pump(3)
        self.replace_with_blank("逐类型精简/完整")
        cases = [("base_panel", "style.shadow", "props.divider"),
                 ("base_button", "props.action", "style.shadow"),
                 # v1.9.0：独立文本的精简已直接给出字体、字重、字号、行高、对齐；字距/斜体/垂直对齐仍属完整项。
                 ("base_label", "props.italic", "props.valign"),
                 ("base_slot", "style.border", "style.radius"),
                 ("base_image", "style.shadow", "props.alt"),
                 ("base_progress", "style.track", "props.showValue"),
                 ("base_shape", "style.shadow", "style.borderWidth")]
        seen = {}
        for item_id, hidden_a, hidden_b in cases:
            with self.subTest(item=item_id):
                self.win.add_library_item(item_id)
                self.win.store.finish_edit()
                self.pump(3)
                self.assertEqual(self.win.inspector.mode, "simple")
                simple = {b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"}
                self.assertTrue(simple, item_id)
                self.assertFalse(any(p.startswith("constraints.") for p in simple), item_id)
                self.assertNotIn(hidden_a, simple, item_id)
                self.assertNotIn(hidden_b, simple, item_id)
                for frame_path in ("frame.x", "frame.y", "frame.width", "frame.height"):
                    self.assertIn(frame_path, simple, f"{item_id} 精简几何 {frame_path}")
                self.win.inspector.mode_control.click()
                self.pump(3)
                full = {b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"}
                self.assertIn(hidden_a, full, item_id)
                self.assertIn(hidden_b, full, item_id)
                self.assertIn("constraints.h", full, item_id)
                self.assertGreater(len(full), len(simple), item_id)
                seen[item_id] = (len(simple), len(full))
                self.win.inspector.mode_control.click()
                self.pump(3)
                self.win.store.set_selection([])
                self.pump(2)
        self.assertEqual(len(seen), len(cases))

    def test_multi_select_simple_keeps_useful_alignment_and_actions_without_advanced_constraint_form(self):
        self.win.inspector.set_mode("simple")
        self.pump(3)
        self.replace_with_blank("多选精简")
        self.win.add_library_item("base_button")
        first = self.win.store.selection[0]
        self.win.add_library_item("base_panel")
        second = self.win.store.selection[0]
        self.win.store.set_selection([first, second])
        self.pump(4)
        self.assertEqual(self.win.inspector.mode, "simple")
        texts = [b.text() for b in self.win.inspector.content.findChildren(QPushButton) if b.isVisible()]
        for want in ("复制所选", "删除所选", "存为模板"):
            self.assertIn(want, texts)
        # 对齐是八个图标按钮（文字为空但 AccessibleName/提示可读）；精简里仍保留全部常用对齐能力。
        accessible = [b.accessibleName() for b in self.win.inspector.content.findChildren(QPushButton) if b.isVisible()]
        for want in ("靠左", "水平居中", "靠右", "靠上", "垂直居中", "靠下"):
            self.assertIn(want, accessible)
        self.assertFalse(any(b["path"].startswith("constraints.") for b in self.win.inspector.bindings))
        label_texts = [l.text() for l in self.win.inspector.content.findChildren(QLabel)]
        self.assertNotIn("统一响应约束", label_texts)
        self.assertNotIn("已选模块", label_texts)
        self.win.inspector.set_mode("full")
        self.pump(4)
        # 多选的响应约束是专门的统一编辑区（直接连多选设置器，不走单节点绑定数组）。
        label_texts = [l.text() for l in self.win.inspector.content.findChildren(QLabel) if l.isVisible()]
        self.assertIn("统一响应约束", label_texts)
        self.assertIn("已选模块", label_texts)
        self.assertIn("换比例时：靠左 / 靠右保持边距，居中保持中心，拉伸随画布变宽或变高。", label_texts)


class SlotGridInspectorTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.win.inspector.set_mode("simple")
        self.pump(3)
        self.replace_with_blank("格阵精简设置")

    def _enable(self):
        self.win.add_library_item("base_slot")
        self.win.store.finish_edit()
        self.pump(4)
        node = self.win.store.selected_nodes()[0]
        history = len(self.win.store.past)
        button = next(b for b in self.win.inspector.content.findChildren(QPushButton)
                      if b.isVisible() and b.text() == "拉伸成 2×2 物品格阵列")
        button.click()
        self.pump(5)
        return node["id"], history

    def _node(self, node_id):
        return self.win.store.node(node_id)

    def _bound(self, path):
        return next(b["widget"] for b in self.win.inspector.bindings if b["path"] == path)

    def _status(self):
        return next((l.text() for l in self.win.inspector.content.findChildren(QLabel)
                     if l.objectName() == "slotGridStatus" and l.isVisible()), None)

    def test_real_button_enables_grid_with_one_node_undo_and_simple_controls(self):
        self.replace_with_blank("格阵启用")
        self.win.add_library_item("base_slot")
        self.win.store.finish_edit()
        self.pump(4)
        node = self.win.store.selected_nodes()[0]
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (44, 44))
        self.assertNotIn("slotGrid", node["props"])
        history, nodes_before = len(self.win.store.past), len(self.win.store.doc["nodes"])
        self.assertEqual(self._status(), None)
        self.assertTrue(any(b.text() == "拉伸成 2×2 物品格阵列" for b in self.win.inspector.content.findChildren(QPushButton) if b.isVisible()))
        next(b for b in self.win.inspector.content.findChildren(QPushButton)
             if b.isVisible() and b.text() == "拉伸成 2×2 物品格阵列").click()
        self.pump(5)
        node = self._node(node["id"])
        self.assertEqual(node["props"]["slotGrid"], {"rows": 2, "cols": 2, "gap": 4, "fixedSize": True,
                                                     "cellWidth": 44.0, "cellHeight": 44.0})
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (92, 92))  # 2*44+1*4
        self.assertEqual(len(self.win.store.doc["nodes"]), nodes_before)  # 仍然一个节点
        self.assertEqual(len(self.win.store.past), history + 1)
        self.assertEqual(self.win.store.undo_label, "拉伸物品格阵")
        self.assertEqual(self.win.store.selection, [node["id"]])
        self.assertEqual(self._status(), "2 行 × 2 列 · 共 4 格 · 每格 44 × 44 px")
        self.assertEqual(self.win.inspector.mode, "simple")
        paths = [b["path"] for b in self.win.inspector.bindings]
        for path in ("props.slotGrid.cols", "props.slotGrid.rows", "props.slotGrid.gap", "props.slotGrid.fixedSize"):
            self.assertIn(path, paths)
        self.assertTrue(self._bound("props.slotGrid.fixedSize").isChecked())
        visible_texts = [b.text() for b in self.win.inspector.content.findChildren(QPushButton) if b.isVisible()]
        self.assertIn("＋1列", visible_texts)
        self.assertIn("＋1行", visible_texts)
        self.assertIn("还原单格", visible_texts)
        self.assertFalse(any("拆成独立格子" in text for text in visible_texts))  # 高级拆格入口只在完整模式

    def test_real_inputs_fixed_toggle_locks_actual_cells_and_geometry_fields_snap(self):
        node_id, history = self._enable()
        # 直接编辑列/行/间距：固定大小时外框立即自动扩/缩。
        cols, rows, gap = (self._bound("props.slotGrid." + k) for k in ("cols", "rows", "gap"))
        cols.spin.setValue(11)
        self.pump(3)
        self.assertEqual(self._node(node_id)["frame"]["width"], 524)
        rows.spin.setValue(2)
        self.pump(3)
        self.assertEqual(self._node(node_id)["frame"]["height"], 92)
        gap.spin.setValue(6)
        self.pump(3)
        node = self._node(node_id)
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (544, 94))  # 2*44+6
        self.assertEqual(self._status(), "2 行 × 11 列 · 共 22 格 · 每格 44 × 44 px")
        # “固定物品格大小”真实开关：关后外框不变，改列数只改每格宽度。
        self._bound("props.slotGrid.fixedSize").click()
        self.pump(4)
        self.assertFalse(self._node(node_id)["props"]["slotGrid"]["fixedSize"])
        self.assertEqual((self._node(node_id)["frame"]["width"], self._node(node_id)["frame"]["height"]), (544, 94))
        cols = self._bound("props.slotGrid.cols")
        cols.spin.setValue(4)
        self.pump(3)
        node = self._node(node_id)
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (544, 94))
        rect = C.slot_grid_rects(544, 94, node["props"]["slotGrid"])[0]
        self.assertAlmostEqual(rect[2], (544 - 18) / 4)
        self.assertEqual(rect[3], 44)
        self.assertEqual(self._status(), "2 行 × 4 列 · 共 8 格 · 每格 131.5 × 44 px")
        # 再次固定：锁住当前131.5×44；之后改行只纵向长高。
        self._bound("props.slotGrid.fixedSize").click()
        self.pump(4)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["cellWidth"], node["props"]["slotGrid"]["cellHeight"]), (131.5, 44.0))
        self.assertEqual((self._node(node_id)["frame"]["width"], self._node(node_id)["frame"]["height"]), (544, 94))
        self._bound("props.slotGrid.rows").spin.setValue(3)
        self.pump(3)
        node = self._node(node_id)
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (544, 144))
        self.assertEqual((node["props"]["slotGrid"]["cellWidth"], node["props"]["slotGrid"]["cellHeight"]), (131.5, 44.0))

        # 精简几何 W/H 同样尊重固定格子大小：输入目标吸附到最近整列/整行，并同步格阵行列。
        # 宽600最接近4列的外框544（距56），而不是5列681.5（距81.5）。
        self._bound("frame.width").spin.setValue(600)
        self.pump(4)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (4, 3))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (4 * 131.5 + 3 * 6, 144))
        # 高250最接近5行：5*44+4*6=244；宽方向沿用当前4列。
        self._bound("frame.height").spin.setValue(250)
        self.pump(4)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (4, 5))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (544, 5 * 44 + 4 * 6))
        self.assertEqual(self._status(), "5 行 × 4 列 · 共 20 格 · 每格 131.5 × 44 px")
        self.win.store.finish_edit()
        self.pump(2)

    def test_plus_buttons_reset_real_undo_redo_restores_conditional_controls_and_explode_from_full(self):
        node_id, history = self._enable()
        button = lambda text: next(b for b in self.win.inspector.content.findChildren(QPushButton)
                                   if b.isVisible() and b.text() == text)
        button("＋1列").click()
        self.pump(4)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (3, 2))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (140, 92))  # 3*44+2*4，2*44+1*4
        button("＋1行").click()
        self.pump(4)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["cols"], node["props"]["slotGrid"]["rows"]), (3, 3))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (140, 140))
        self.assertEqual(self._status(), "3 行 × 3 列 · 共 9 格 · 每格 44 × 44 px")

        button("还原单格").click()
        self.pump(5)
        node = self._node(node_id)
        self.assertNotIn("slotGrid", node["props"])
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (44, 44))
        self.assertIsNone(self._status())
        self.assertTrue(any(b.isVisible() and b.text() == "拉伸成 2×2 物品格阵列"
                            for b in self.win.inspector.content.findChildren(QPushButton)))
        # 真实撤销按钮：还原前的格阵状态回来，格阵条件控件/状态也重新出现。
        self.win.undo_button.click()
        self.pump(5)
        node = self._node(node_id)
        self.assertEqual((node["props"]["slotGrid"]["rows"], node["props"]["slotGrid"]["cols"]), (3, 3))
        self.assertEqual((node["frame"]["width"], node["frame"]["height"]), (140, 140))
        self.assertEqual(self._status(), "3 行 × 3 列 · 共 9 格 · 每格 44 × 44 px")
        # 再重做：回到单格，高级条件面板再次收起。
        self.win.redo_button.click()
        self.pump(5)
        self.assertNotIn("slotGrid", self._node(node_id)["props"])
        self.assertIsNone(self._status())
        self.win.undo_button.click()  # 带回3×3格阵，准备从完整模式拆成独立格子
        self.pump(5)

        self.assertFalse(any("拆成独立格子" in b.text() for b in self.win.inspector.content.findChildren(QPushButton) if b.isVisible()))
        self.win.inspector.mode_control.click()
        self.pump(5)
        explode = button("拆成独立格子（每格可单独改）")
        self.win.toast.clear()
        explode.click()
        self.pump(6)
        nodes = self.win.store.doc["nodes"]
        self.assertEqual(len(nodes), 9)
        self.assertTrue(all(n["type"] == "slot" and "slotGrid" not in n["props"] for n in nodes))
        self.assertEqual(len(set(n["id"] for n in nodes)), 9)
        self.assertEqual(len(self.win.store.selection), 9)
        self.assertEqual(self.win.store.undo_label, "拆成独立物品格")
        self.assertIn("已拆成 9 个", self.win.toast.text())
        self.assertEqual(self.win.inspector.mode, "full")
        # 每个格子现在可独立改内容/位置；一次撤销还原成一个9格阵节点。
        first = nodes[0]
        self.win.store.set_selection([first["id"]])
        self.pump(3)
        self.win.inspector.mode_control.click()
        self.pump(4)
        self._bound("props.glyph").setText("独")
        self._bound("props.glyph").setCursorPosition(1)
        self._bound("props.glyph").textEdited.emit("独")
        self.win.store.finish_edit()
        self.pump(3)
        self.assertEqual(self._node(first["id"])["props"]["glyph"], "独")
        # 撤销的是这次文字编辑，再撤销才是整次拆分。
        self.win.undo_button.click()
        self.pump(4)
        self.assertIn(first["id"], [n["id"] for n in self.win.store.doc["nodes"]])
        self.win.undo_button.click()
        self.pump(6)
        restored = self.win.store.doc["nodes"]
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0]["props"]["slotGrid"]["rows"], 3)
        self.assertEqual(restored[0]["props"]["slotGrid"]["cols"], 3)
        self.assertEqual((restored[0]["frame"]["width"], restored[0]["frame"]["height"]), (140, 140))
        self.win.redo_button.click()
        self.pump(6)
        self.assertEqual(len(self.win.store.doc["nodes"]), 9)
        self.assertTrue(all("slotGrid" not in n["props"] for n in self.win.store.doc["nodes"]))


class CanvasContextAndDragV140Tests(GuiCase):
    def setUp(self):
        super().setUp()
        self.win.inspector.set_mode("simple")
        self.pump(3)
        self.replace_with_blank("右键与拖拽")
        self.cv = self.win.canvas
        self.cv.set_snap_enabled(False)
        self.cv.fit_to_view()
        self.pump(4)

    def _add_button(self, name, x, y):
        node = C.create_node("button", {"name": name, "frame": {"x": x, "y": y, "width": 140, "height": 42},
                                        "props": {"label": name}})
        self.win.store.mutate(lambda doc: doc["nodes"].append(node), "添加菜单样本", selection=[node["id"]], reason="structure")
        self.pump(2)
        return node["id"]

    def _local(self, node_id, fx=0.5, fy=0.5):
        f = self.win.store.node(node_id)["frame"]
        return self.cv.doc_to_widget(QPointF(f["x"] + f["width"] * fx, f["y"] + f["height"] * fy))

    def _menu(self, node_id, fx=0.5, fy=0.5):
        menu = self.cv._make_context_menu(self._local(node_id, fx, fy))
        self.assertTrue(menu.isVisible() is False)
        return menu

    @staticmethod
    def _find(menu, prefix):
        return next(a for a in menu.actions() if a.text().startswith(prefix))

    def test_right_click_selection_duplicate_copy_cut_paste_delete_reorder_hide_lock_and_undo(self):
        a = self._add_button("甲", 220, 160)
        b = self._add_button("乙", 220, 240)
        self.assertEqual([n["id"] for n in self.win.store.doc["nodes"]], [a, b])
        self.win.store.set_selection([a])
        menu = self._menu(a)
        texts = [x.text() for x in menu.actions() if x.text()]
        for prefix in ("复制一份", "复制", "剪切", "删除", "置于顶层", "上移一层", "下移一层", "置于底层", "存为复用模板", "适应窗口"):
            self.assertTrue(any(t.startswith(prefix) for t in texts), prefix)
        self.assertIn("隐藏所选", texts)
        self.assertIn("锁定所选", texts)
        self._find(menu, "复制一份").trigger()
        self.pump(4)
        self.assertEqual(len(self.win.store.doc["nodes"]), 3)
        duplicate = self.win.store.selected_nodes()[0]
        self.assertNotEqual(duplicate["id"], a)
        self.assertEqual((duplicate["frame"]["x"], duplicate["frame"]["y"], duplicate["frame"]["width"]), (236, 176, 140))
        self._find(self._menu(duplicate["id"]), "删除").trigger()
        self.pump(4)
        self.assertEqual([n["id"] for n in self.win.store.doc["nodes"]], [a, b])
        # 剪切后粘贴：放回一份，内部剪贴板可恢复。
        self.win.store.set_selection([a])
        self._find(self._menu(a), "剪切").trigger()
        self.pump(4)
        self.assertEqual([n["id"] for n in self.win.store.doc["nodes"]], [b])
        blank_menu = self.cv._make_context_menu(QPointF(6, 6))
        self.assertEqual(self.cv._hit_node(QPointF(6, 6)), None)
        self.assertTrue(self._find(blank_menu, "粘贴").isEnabled())
        self._find(blank_menu, "粘贴").trigger()
        self.pump(4)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        pasted = self.win.store.selected_nodes()[0]
        self.assertEqual(pasted["props"]["label"], "甲")
        self.win.store.finish_edit(); self.pump(2)

        # 层级：置于底层、下移一层、置于顶层、上移一层都走一次真实撤销步骤。
        self.win.store.set_selection([b])
        self._find(self._menu(b), "置于底层").trigger()
        self.pump(3)
        order = lambda: [n["id"] for n in self.win.store.doc["nodes"]]
        self.assertEqual(order()[0], b)
        self.win.store.set_selection([b])
        self._find(self._menu(b), "上移一层").trigger()
        self.pump(3)
        self.assertNotEqual(order()[0], b)
        top = order()[-1]
        self.win.store.set_selection([top])
        self._find(self._menu(top), "下移一层").trigger()
        self.pump(3)
        self.assertNotEqual(order()[-1], top)
        self.win.store.set_selection([top])
        self._find(self._menu(top), "置于顶层").trigger()
        self.pump(3)
        self.assertEqual(order()[-1], top)

        # 隐藏：右键能藏；多选里包含已隐藏 + 命中可见项时，右键变成“显示所选”并能全部显示。
        # 剪切后粘贴得到的是新id，因此从当前文档顺序重新取可见节点。
        a_visible = order()[0]
        self.win.store.set_selection([a_visible])
        self._find(self._menu(a_visible), "隐藏所选").trigger()
        self.pump(4)
        self.assertFalse(self.win.store.node(a_visible)["visible"])
        self.assertEqual(self.win.store.selection, [a_visible])
        visible_other = next((n["id"] for n in self.win.store.doc["nodes"] if n["visible"]), None)
        self.win.store.set_selection([a_visible, visible_other])
        self.pump(3)
        show_menu = self._menu(visible_other)
        self.assertIn("显示所选", [x.text() for x in show_menu.actions()])
        self._find(show_menu, "显示所选").trigger()
        self.pump(4)
        self.assertTrue(self.win.store.node(a_visible)["visible"])

        # 锁定/解锁：选中仍可在画布右键（锁定只会使左键拖动/微调失效）。
        self.win.store.set_selection([a_visible])
        self._find(self._menu(a_visible), "锁定所选").trigger()
        self.pump(4)
        self.assertTrue(self.win.store.node(a_visible)["locked"])
        unlock = self._menu(a_visible)
        self.assertIn("解锁所选", [x.text() for x in unlock.actions()])
        self._find(unlock, "解锁所选").trigger()
        self.pump(4)
        self.assertFalse(self.win.store.node(a_visible)["locked"])
        # 右键删除也可撤销（前面已有历史步骤，验证撤销后节点回来）。
        before_count = len(self.win.store.doc["nodes"])
        self.win.store.set_selection([a_visible])
        self._find(self._menu(a_visible), "删除").trigger()
        self.pump(4)
        self.assertEqual(len(self.win.store.doc["nodes"]), before_count - 1)
        self.win.store.undo(); self.pump(4)
        self.assertEqual(len(self.win.store.doc["nodes"]), before_count)

    def test_right_click_external_signals_image_background_template_not_opened_in_this_test(self):
        node_id = self._add_button("可存模板", 260, 180)
        image = QImage(16, 16, QImage.Format.Format_ARGB32)
        image.fill(QColor("#3c9d86"))
        png = self.tmp / "右键背景.png"
        self.assertTrue(image.save(str(png), "PNG"))
        source = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode("ascii")
        img_node = C.create_node("image", {"name": "我的图片", "frame": {"x": 480, "y": 190, "width": 100, "height": 80},
                                           "props": {"src": source, "name": "右键背景.png"}})
        self.win.store.mutate(lambda doc: doc["nodes"].append(img_node), "添加自己的图片", reason="structure")
        self.pump(2)
        seen = []
        self.cv.contextCommandRequested.disconnect()
        self.cv.contextCommandRequested.connect(seen.append)
        try:
            self._find(self._menu(node_id), "存为复用模板").trigger()
            self.assertEqual(seen[-1], "save_template")
            self.win.store.set_selection([img_node["id"]])
            bg_menu = self._menu(img_node["id"])
            self.assertIn("设为画布背景…", [x.text() for x in bg_menu.actions()])
            self._find(bg_menu, "设为画布背景").trigger()
            self.assertEqual(seen[-1], "background_from_node")
        finally:
            self.cv.contextCommandRequested.connect(self.win._on_inspector_command)
        # 信号确实接到主窗口的同一个处理器：图片移入画布背景、撤掉前景节点、可撤销。
        self.win.store.set_selection([img_node["id"]])
        self._find(self._menu(img_node["id"]), "设为画布背景").trigger()
        self.pump(5)
        self.assertTrue(self.win.store.doc["screen"]["background"]["image"].startswith("data:image/png;base64,"))
        self.assertNotIn(img_node["id"], [n["id"] for n in self.win.store.doc["nodes"]])
        self.assertEqual(self.win.store.undo_label, "将图片设为画布背景")
        self.win.store.undo(); self.pump(3)
        self.assertIn(img_node["id"], [n["id"] for n in self.win.store.doc["nodes"]])
        # 普通按钮没有“设为背景”私有项。
        self.assertNotIn("设为画布背景…", [x.text() for x in self._menu(node_id).actions()])

    def test_right_click_slot_grid_submenu_enable_step_presets_fixed_reset_undo_explode(self):
        node = C.create_node("slot", {"name": "菜单格阵", "frame": {"x": 240, "y": 190, "width": 44, "height": 44},
                                      "props": {"assetId": "gem", "count": 3}})
        self.win.store.mutate(lambda doc: doc["nodes"].append(node), "添加菜单物品格", selection=[node["id"]], reason="structure")
        self.pump(3)
        nid = node["id"]
        menu = self._menu(nid)
        sub = self._find(menu, "物品格阵列").menu()
        self.assertEqual([a.text() for a in sub.actions()], ["拉伸成 2×2 物品格阵列"])
        self._find(sub, "拉伸成").trigger()
        self.pump(5)
        n = self.win.store.node(nid)
        self.assertEqual((n["props"]["slotGrid"]["rows"], n["props"]["slotGrid"]["cols"]), (2, 2))
        self.assertEqual((n["frame"]["width"], n["frame"]["height"]), (92, 92))
        self.assertEqual(self.win.store.undo_label, "拉伸物品格阵")
        self.pump(3)
        # 启用是通过画布右键做的；Inspector 的条件控件/状态也要同步换成格阵版。
        self.assertEqual(self.win.inspector.mode, "simple")
        self.assertTrue(any(b["path"] == "props.slotGrid.cols" for b in self.win.inspector.bindings))
        self.assertEqual(self._status_from_canvas(), "2 行 × 2 列 · 共 4 格 · 每格 44 × 44 px")

        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self.assertIn("固定物品格大小", [a.text() for a in sub.actions()])
        self.assertTrue(self._find(sub, "固定物品格大小").isChecked())
        self._find(sub, "增加一列").trigger(); self.pump(3)
        self.assertEqual(self.win.store.node(nid)["props"]["slotGrid"]["cols"], 3)
        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "增加一行").trigger(); self.pump(3)
        n = self.win.store.node(nid)
        self.assertEqual((n["props"]["slotGrid"]["rows"], n["frame"]["height"]), (3, 140))
        self.assertEqual(n["frame"]["width"], 140)
        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "固定物品格大小").trigger(); self.pump(5)
        self.pump(3)
        self.assertFalse(self.win.store.node(nid)["props"]["slotGrid"]["fixedSize"])
        self.assertTrue(any(b["path"] == "props.slotGrid.fixedSize" for b in self.win.inspector.bindings))
        self.assertFalse(self._bound_from_canvas("props.slotGrid.fixedSize").isChecked())
        self.assertEqual((self.win.store.node(nid)["frame"]["width"], self.win.store.node(nid)["frame"]["height"]), (140, 140))
        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self.assertFalse(self._find(sub, "固定物品格大小").isChecked())
        self._find(sub, "固定物品格大小").trigger(); self.pump(5)
        self.pump(3)
        n = self.win.store.node(nid)
        self.assertTrue(n["props"]["slotGrid"]["fixedSize"])
        self.assertEqual((n["props"]["slotGrid"]["cellWidth"], n["props"]["slotGrid"]["cellHeight"]), (44.0, 44.0))  # 锁当前实际显示尺寸
        self.assertTrue(self._bound_from_canvas("props.slotGrid.fixedSize").isChecked())

        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "设为 1×9 快捷栏格阵").trigger(); self.pump(5)
        n = self.win.store.node(nid)
        self.assertEqual((n["props"]["slotGrid"]["rows"], n["props"]["slotGrid"]["cols"]), (1, 9))
        self.assertEqual((n["frame"]["width"], n["frame"]["height"]), (428, 44))
        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "设为 3×9 背包格阵").trigger(); self.pump(5)
        n = self.win.store.node(nid)
        self.assertEqual((n["frame"]["width"], n["frame"]["height"]), (428, 140))

        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "拆成独立格子").trigger()
        self.pump(6)
        self.assertEqual(len(self.win.store.doc["nodes"]), 27)
        self.assertTrue(all(n["type"] == "slot" and "slotGrid" not in n["props"] for n in self.win.store.doc["nodes"]))
        self.assertEqual(len(self.win.store.selection), 27)
        self.assertEqual(self.win.store.undo_label, "拆成独立物品格")
        self.assertIn("已拆成 27 个", self.win.toast.text())
        self.win.undo_button.click(); self.pump(6)
        self.assertEqual(len(self.win.store.doc["nodes"]), 1)
        restored = self.win.store.node(nid)
        self.assertIsNotNone(restored)
        self.assertEqual((restored["props"]["slotGrid"]["cols"], restored["props"]["slotGrid"]["rows"]), (9, 3))
        self.assertEqual((restored["frame"]["width"], restored["frame"]["height"]), (428, 140))
        # 还原单格入口：保留当前单格尺寸与内容，Inspector 条件区一起收起；一次撤销能回来。
        self.win.store.set_selection([nid]); self.pump(3)
        sub = self._find(self._menu(nid), "物品格阵列").menu()
        self._find(sub, "还原为单个物品格").trigger(); self.pump(6)
        n = self.win.store.node(nid)
        self.assertNotIn("slotGrid", n["props"])
        self.assertEqual((n["frame"]["width"], n["frame"]["height"]), (44, 44))
        self.assertEqual((n["props"]["assetId"], n["props"]["count"]), ("gem", 3))
        self.assertFalse(any(b["path"].startswith("props.slotGrid.") for b in self.win.inspector.bindings))
        self.assertIsNone(self._status_from_canvas())
        self.win.undo_button.click(); self.pump(6)
        self.assertIsNotNone(self.win.store.node(nid)["props"].get("slotGrid"))
        self.assertTrue(any(b["path"] == "props.slotGrid.cols" for b in self.win.inspector.bindings))

    def _status_from_canvas(self):
        return next((l.text() for l in self.win.inspector.content.findChildren(QLabel)
                     if l.objectName() == "slotGridStatus" and l.isVisible()), None)

    def _bound_from_canvas(self, path):
        return next(b["widget"] for b in self.win.inspector.bindings if b["path"] == path)

    def test_real_corner_drag_live_snaps_fixed_grid_whole_columns_and_rows_undo_once(self):
        node = C.create_node("slot", {"name": "拖动手柄格阵", "frame": {"x": 250, "y": 190, "width": 44, "height": 44},
                                      "props": {"assetId": "gem"}})
        M.enable_slot_grid(node, rows=3, cols=9)  # 拖拽吸附用大格阵；默认2×2另测
        self.win.store.mutate(lambda doc: doc["nodes"].append(node), "添加拖拽格阵", selection=[node["id"]], reason="structure")
        self.pump(4)
        self.cv.set_snap_enabled(False)
        self.cv.fit_to_view()
        self.pump(3)
        self.cv.setFocus()
        nid = node["id"]
        self.win.inspector.set_mode("simple"); self.pump(3)
        history = len(self.win.store.past)
        zoom = self.cv.zoom
        p = self.cv._handle_centers(self.win.store.node(nid))["se"].toPoint()
        # 向右约96文档px＝多2列（428→524），向下约48文档px＝多1行（140→188）。
        delta = QPoint(round(96 * zoom), round(48 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(1)
        self.assertEqual(self.cv.drag["mode"], "resize")
        for k in range(1, 6):
            QTest.mouseMove(self.cv, p + QPoint(round(delta.x() * k / 5), round(delta.y() * k / 5)))
            self.pump(1)
            live = self.win.store.node(nid)
            live_grid = live["props"]["slotGrid"]
            self.assertEqual(live_grid["cellWidth"], 44.0)
            self.assertEqual(live_grid["cellHeight"], 44.0)
            # 每个中间态也都是整齐整列整行，外框吻合格子尺寸。
            self.assertEqual(live["frame"]["width"], live_grid["cols"] * 44 + (live_grid["cols"] - 1) * 4)
            self.assertEqual(live["frame"]["height"], live_grid["rows"] * 44 + (live_grid["rows"] - 1) * 4)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + delta)
        self.pump(4)
        self.assertIsNone(self.cv.drag)
        n = self.win.store.node(nid)
        self.assertEqual((n["props"]["slotGrid"]["cols"], n["props"]["slotGrid"]["rows"]), (11, 4))
        self.assertEqual((n["frame"]["x"], n["frame"]["y"], n["frame"]["width"], n["frame"]["height"]), (250, 190, 524, 188))
        self.assertEqual((n["props"]["slotGrid"]["cellWidth"], n["props"]["slotGrid"]["cellHeight"]), (44.0, 44.0))
        self.assertEqual(len(self.win.store.past), history + 1)
        # 真实 Inspector 当前节点同步显示：状态、行/列输入框都要跟着画布拖拽更新。
        self.assertEqual(next(b["widget"].value() for b in self.win.inspector.bindings if b["path"] == "props.slotGrid.cols"), 11)
        self.assertEqual(next(b["widget"].value() for b in self.win.inspector.bindings if b["path"] == "props.slotGrid.rows"), 4)
        self.assertEqual(self._status_from_canvas(), "4 行 × 11 列 · 共 44 格 · 每格 44 × 44 px")
        self.win.undo_button.click(); self.pump(5)
        restored = self.win.store.node(nid)
        self.assertEqual((restored["props"]["slotGrid"]["cols"], restored["props"]["slotGrid"]["rows"]), (9, 3))
        self.assertEqual((restored["frame"]["width"], restored["frame"]["height"]), (428, 140))

    def test_real_drag_unfixed_grid_keeps_frame_changes_and_scales_cells(self):
        node = C.create_node("slot", {"name": "不固定拖拽格阵", "frame": {"x": 250, "y": 190, "width": 44, "height": 44},
                                      "props": {"assetId": "gem"}})
        M.enable_slot_grid(node, rows=3, cols=9)  # 与上面固定拖拽同一3×9初始外框
        M.update_slot_grid(node, fixedSize=False)
        node["lockAspect"] = False  # 旧slot默认锁宽高比；完整模式可关。关闭后才能自由拉伸外框看格子随框均分。
        self.win.store.mutate(lambda doc: doc["nodes"].append(node), "添加不固定格阵", selection=[node["id"]], reason="structure")
        self.pump(4)
        self.cv.set_snap_enabled(False)
        self.cv.fit_to_view()
        self.pump(3)
        nid = node["id"]
        zoom = self.cv.zoom
        p = self.cv._handle_centers(self.win.store.node(nid))["se"].toPoint()
        delta = QPoint(round(48 * zoom), round(24 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(1)
        for k in range(1, 5):
            QTest.mouseMove(self.cv, p + QPoint(round(delta.x() * k / 4), round(delta.y() * k / 4)))
            self.pump(1)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + delta)
        self.pump(4)
        n = self.win.store.node(nid)
        self.assertAlmostEqual(n["frame"]["width"], 476, delta=2)
        self.assertAlmostEqual(n["frame"]["height"], 164, delta=2)  # 原高140 + 约24文档px
        self.assertEqual((n["props"]["slotGrid"]["cols"], n["props"]["slotGrid"]["rows"]), (9, 3))
        self.assertFalse(n["props"]["slotGrid"]["fixedSize"])
        cell = C.slot_grid_rects(n["frame"]["width"], n["frame"]["height"], n["props"]["slotGrid"])
        self.assertGreater(cell[0][2], 44)  # 不固定：同是9列，外框更宽，每格等比例一起变宽；不会新加列
        self.assertAlmostEqual(cell[0][2], (n["frame"]["width"] - 8 * 4) / 9, places=3)  # 返回坐标保留4位小数
        self.assertAlmostEqual(cell[0][3], (n["frame"]["height"] - 2 * 4) / 3, places=3)
        self.assertNotEqual(cell[0][2], cell[0][3])  # 关闭锁定宽高比后宽高按外框各自均分


class LibraryV140Tests(GuiCase):
    def test_long_names_use_wide_cards_and_no_library_title_is_clipped(self):
        panel = self.win.library_panel
        self.pump(5)
        cards = [b for b in panel.content.findChildren(QPushButton) if getattr(b, "_drag_mime", None) == LIB.LIBRARY_MIME]
        self.assertEqual(len(cards), 25)
        library_items = list(MOD.LIBRARY_ITEMS_BY_ID.values())
        long_ids = [item["id"] for item in library_items if panel._needs_wide_tile(item["label"])]
        # 除了用户截图里的4个长名控件，组合模块中的两个长名称（状态卡/快捷栏）也同样用宽卡。
        self.assertEqual(set(long_ids), {"mc_slot", "lite_stone_button", "lite_value_slot", "lite_inset_bar",
                                         "module_status", "module_hotbar"})
        # v1.6.2：组合模块与 Minecraft 组全部用宽卡，给左侧真实样式参考图留出足够空间。
        combo_ids = {item["id"] for group in MOD.LIBRARY_GROUPS if group["title"] in ("组合模块", "Minecraft · 我的世界控件") for item in group["items"]}
        wide_ids = set(long_ids) | combo_ids
        card_for = {card._drag_payload: card for card in cards}
        for item in library_items:
            card = card_for[item["id"]]
            title = next(l for l in card.findChildren(QLabel) if l.objectName() == "libTitle")
            with self.subTest(label=item["label"]):
                self.assertEqual(title.text(), item["label"])
                self.assertEqual(title.text(), title.toolTip())
                self.assertEqual(card.objectName(), "libWideCard" if item["id"] in wide_ids else "libCard")
                self.assertGreaterEqual(title.width(), title.sizeHint().width(),
                                        f"标题被挤压：{title.text()} width={title.width()} need={title.sizeHint().width()}")
                if item["id"] in long_ids:
                    subtitle = next(l for l in card.findChildren(QLabel) if l.objectName() == "libSub")
                    self.assertEqual(subtitle.text(), item["subtitle"])
                    self.assertTrue(subtitle.isVisible())
                    self.assertGreater(card.width(), 200)

    def test_text_switch_default_blank_preserves_existing_then_enabled_brings_sample_text(self):
        self.assertEqual(self.default_inspector_mode, "simple")
        self.replace_with_blank("默认空白控件")
        toggle = self.win.library_panel.default_text_toggle
        self.assertTrue(toggle.isVisible())
        self.assertFalse(toggle.isChecked())
        self.assertFalse(self.win.library_panel.default_text_enabled)

        # 点击真实库卡片路径（itemRequested → add_library_item）：基础按钮默认空白。
        panel = self.win.library_panel
        first_card = next(b for b in panel.content.findChildren(QPushButton) if getattr(b, "_drag_payload", "") == "base_button")
        first_card.click()
        self.pump(4)
        btn = self.win.store.selected_nodes()[0]
        self.assertEqual((btn["props"]["label"], btn["props"]["icon"], btn["props"]["hotkey"]), ("", "", ""))
        self.assertEqual(btn["name"], "按钮")
        self.assertEqual(btn["props"]["action"], "action")  # 动作语义不是可见文字，保留
        old_id = btn["id"]
        self.win.store.finish_edit(); self.pump(2)

        # 淡灰模组按钮：原来写“存点”等占位；空白后保留渐变/斜切/字色等外观。
        self.win.add_library_item("lite_stone_button")
        self.win.store.finish_edit(); self.pump(3)
        lite = self.win.store.selected_nodes()[0]
        self.assertEqual((lite["props"]["label"], lite["props"]["icon"], lite["props"]["hotkey"]), ("", "", ""))
        self.assertEqual(lite["style"]["bevelStyle"], "raised")
        self.assertEqual((lite["style"]["fill"], lite["style"]["fill2"], lite["style"]["border"]),
                         ("#757575", "#636363", "#000000"))
        self.assertEqual(self.win.store.node(old_id)["props"]["label"], "")
        self.win.store.set_selection([]); self.pump(2)

        # 打开左栏真实开关；之后新插入的才带回示例文案，已有空白按钮不变。
        toggle.click()
        self.pump(3)
        self.assertTrue(self.win.library_panel.default_text_enabled)
        self.win.add_library_item("base_button")
        self.win.store.finish_edit(); self.pump(3)
        new_btn = self.win.store.selected_nodes()[0]
        self.assertEqual((new_btn["props"]["label"], new_btn["props"]["icon"]), ("按钮", "→"))
        self.assertEqual(self.win.store.node(old_id)["props"]["label"], "")
        self.assertEqual(self.win.store.node(lite["id"])["props"]["label"], "")
        # 关回默认空白，再检查组合模块的所有可见示例标题/说明/进度标签/按钮文案都清空；数值/样式保留。
        toggle.click(); self.pump(3)
        self.assertFalse(self.win.library_panel.default_text_enabled)
        self.win.add_library_item("module_status")
        self.win.store.finish_edit(); self.pump(3)
        combo = self.win.store.selected_nodes()
        self.assertEqual(len(combo), 4)
        self.assertTrue(all(n["props"]["title"] == "" and n["props"]["subtitle"] == "" and n["props"]["icon"] == ""
                            for n in combo if n["type"] == "panel"))
        self.assertEqual([n["props"]["label"] for n in combo if n["type"] == "progress"], ["", "", ""])
        self.assertTrue(all(n["props"]["showLabel"] is False and n["props"]["showValue"] is False
                            and n["props"]["suffix"] == "" for n in combo if n["type"] == "progress"))
        # v1.4.1：进度填充比例仍是原值，只隐藏文字头（数字、百分号也都不画）。
        self.assertEqual([n["props"]["value"] for n in combo if n["type"] == "progress"], [86, 64, 42])
        self.win.store.set_selection([]); self.pump(2)
        self.win.add_library_item("module_dialog")
        self.win.store.finish_edit(); self.pump(3)
        dialog = self.win.store.selected_nodes()
        self.assertEqual(len(dialog), 4)
        self.assertTrue(all(n["props"].get("title", "") == "" and n["props"].get("subtitle", "") == "" and
                            n["props"].get("icon", "") == "" and n["props"].get("text", "") == "" and
                            n["props"].get("label", "") == "" for n in dialog))
        self.assertEqual([n["frame"]["height"] for n in dialog if n["type"] == "button"], [42, 42])
        # 打开/关闭开关都不会改旧空白按钮；现在默认关闭，新标签回到空白。
        self.assertEqual(self.win.store.node(old_id)["props"]["label"], "")
        self.assertFalse(self.win.library_panel.default_text_enabled)
        self.win.add_library_item("base_label")
        self.win.store.finish_edit(); self.pump(3)
        self.assertEqual(self.win.store.selected_nodes()[0]["props"]["text"], "")
        # 用户模板/已有节点不因开关变化被重写（仅旧节点检查）。
        self.assertEqual(self.win.store.node(lite["id"])["props"]["label"], "")

    def test_library_right_click_menu_adds_blank_or_sample_text_and_toggles_switch(self):
        self.replace_with_blank("库右键菜单")
        panel = self.win.library_panel
        menu = panel._make_item_menu("base_button")
        actions = [a for a in menu.actions() if a.text()]
        self.assertEqual(actions[0].text(), "添加「按钮」到屏幕中央（保持当前视野）")
        self.assertEqual(actions[-1].text(), "插入时带示例文字")
        self.assertTrue(actions[-1].isCheckable())
        self.assertFalse(actions[-1].isChecked())
        actions[0].trigger(); self.pump(4)
        blank = self.win.store.selected_nodes()[0]
        self.assertEqual(blank["props"]["label"], "")
        self.win.store.finish_edit(); self.pump(2)
        menu = panel._make_item_menu("base_button")
        text_action = next(a for a in menu.actions() if a.text() == "插入时带示例文字")
        text_action.trigger(); self.pump(4)
        self.assertTrue(panel.default_text_enabled)
        self.assertTrue(panel.default_text_toggle.isChecked())
        add = next(a for a in menu.actions() if a.text().startswith("添加「"))
        add.trigger(); self.pump(4)
        with_text = self.win.store.selected_nodes()[0]
        self.assertNotEqual(with_text["id"], blank["id"])
        self.assertEqual((with_text["props"]["label"], with_text["props"]["icon"]), ("按钮", "→"))
        self.assertEqual(self.win.store.node(blank["id"])["props"]["label"], "")
        # 未勾选插入时带示例文字的 checkbox 能从菜单同步回左栏；再次触发取消并新插空白。
        menu2 = panel._make_item_menu("base_button")
        checked = next(a for a in menu2.actions() if a.text() == "插入时带示例文字")
        self.assertTrue(checked.isChecked())
        checked.trigger(); self.pump(3)
        self.assertFalse(panel.default_text_enabled)
        self.assertFalse(panel.default_text_toggle.isChecked())
        self.win.add_library_item("base_button"); self.pump(3)
        newest = self.win.store.selected_nodes()[0]
        self.assertEqual(newest["props"]["label"], "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
