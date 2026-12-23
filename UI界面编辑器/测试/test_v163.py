from __future__ import annotations

import copy
import re
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QPlainTextEdit

from app import catalog as C
from app import main_window as MW
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer, make_font
from app.storage import Storage


class ContentPolicyV163Tests(unittest.TestCase):
    def test_screen_ratio_names_and_descriptions_are_neutral(self):
        portrait = next(p for p in C.SCREEN_PRESETS if p["id"] == "portrait")
        self.assertEqual(portrait["label"], "竖屏画布 · 9:16")
        self.assertEqual(portrait["desc"], "手机竖屏界面、信息流与窄窗口布局")
        for preset in C.SCREEN_PRESETS:
            for value in (preset["label"], preset["desc"]):
                self.assertNotIn("短视频", value)
                self.assertNotIn("画布 · 9:16（", value)
        self.assertEqual(len(C.SCREEN_PRESETS), 15)

    def test_embedded_text_offsets_are_optional_and_survive_normalization(self):
        button = C.create_node("button")
        for key in ("textOffsetX", "textOffsetY"):
            self.assertNotIn(key, button["props"])
        button["props"].update({"textOffsetX": 24.5, "textOffsetY": -8})
        normalized = M.normalise_node(copy.deepcopy(button))
        self.assertEqual((normalized["props"]["textOffsetX"], normalized["props"]["textOffsetY"]), (24.5, -8))
        for key in ("glyphSize", "labelOffsetX"):
            raw = C.create_node("slot" if key == "glyphSize" else "slider")
            raw["props"][key] = -999999 if key == "labelOffsetX" else 999999
            allowed_low, allowed_high = (-20000, 20000) if key == "labelOffsetX" else (0, 1000)
            self.assertEqual(M.normalise_node(copy.deepcopy(raw))["props"][key], allowed_low if key == "labelOffsetX" else allowed_high)
        for item_id in ("base_scroll", "mc_scroll"):
            raw = MOD.build_item(item_id)[0]
            self.assertEqual(M.normalise_node(copy.deepcopy(raw)), raw)


class GuiV163Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v163_")
        self.storage = Storage(str(Path(self._tmp.name) / "用户数据"))
        self.win = MainWindow(self.storage)
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)

    def tearDown(self):
        try:
            self.win.close()
            self.pump(3)
            QTest.qWait(30)
            self.pump(2)
        finally:
            self._tmp.cleanup()

    def pump(self, n=3):
        for _ in range(n):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def binding(self, scope, path, kind=None):
        return next(b["widget"] for b in self.win.inspector.bindings
                    if b["scope"] == scope and b["path"] == path and (kind is None or b["kind"] == kind))

    def load_nodes(self, nodes, select=None, mode=None):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection(select or [])
        if mode:
            self.win.inspector.set_mode(mode)
        QTest.qWait(130)
        self.pump(4)

    def isolated_render(self, node, pixel=True):
        node["frame"].update({"x": 100, "y": 100})
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        return doc, DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)

    def ink_stats(self, image, predicate, x0=100, y0=100, width=500, height=300):
        points = [(x, y) for y in range(y0, y0 + height) for x in range(x0, x0 + width) if predicate(image.pixelColor(x, y))]
        self.assertTrue(points, "没有找到用于测量的文字像素")
        return (len(points), sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))

    def text_xy(self, svg, contain=None):
        values = [(float(x), float(y), text) for x, y, text in re.findall(r'<text x="([\-0-9.]+)" y="([\-0-9.]+)"[^>]*>([^<]*)</text>', svg)]
        if contain is not None:
            values = [item for item in values if contain in item[2]]
        self.assertTrue(values)
        return values

    def test_rotation_cursor_is_compact_32px_with_head_top_left_and_short_arc_right(self):
        cursor = self.win.canvas._rotation_cursor()
        pixmap = cursor.pixmap()
        self.assertEqual(pixmap.size(), QSize(32, 32))
        self.assertEqual((cursor.hotSpot().x(), cursor.hotSpot().y()), (16, 16))
        image = pixmap.toImage()
        light = [(x, y) for y in range(image.height()) for x in range(image.width())
                 if image.pixelColor(x, y).alpha() > 100 and min(image.pixelColor(x, y).red(), image.pixelColor(x, y).green(), image.pixelColor(x, y).blue()) > 185]
        self.assertGreaterEqual(len(light), 80)
        # 缩到32px后实色内芯仍有40+像素、宽高至少8px；仍在左上并指向左。
        triangle = [(x, y) for x, y in light if x <= 13]
        self.assertGreaterEqual(len(triangle), 40)
        self.assertGreaterEqual(max(x for x, _ in triangle) - min(x for x, _ in triangle) + 1, 8)
        self.assertGreaterEqual(max(y for _, y in triangle) - min(y for _, y in triangle) + 1, 8)
        self.assertTrue(all(y <= 13 for x, y in triangle))
        # 短弧只绕右侧，三角头留在左上，不回到旧版左下位置。
        self.assertEqual([1 for x, y in light if x <= 13 and y >= 19], [])
        self.assertGreaterEqual(min(x for x, y in light if x >= 14), 14)
        self.assertEqual(max(x for x, y in light if x >= 14), 25)

    def test_rotation_label_in_compact_inspector_is_complete_and_high_contrast(self):
        node = MOD.build_item("base_slider")[0]
        self.load_nodes([node], [node["id"]], mode="simple")
        rotation = self.binding("node", "rotation", "unit")
        self.assertEqual(rotation.prefix_label.text(), "旋转")
        advance = rotation.prefix_label.fontMetrics().horizontalAdvance("旋转")
        self.assertGreaterEqual(rotation.prefix_label.width(), advance + 4)
        self.assertGreaterEqual(rotation.prefix_label.width(), 30)
        image = rotation.prefix_label.grab().toImage()
        bright = sum(1 for y in range(image.height()) for x in range(image.width())
                     if sum((image.pixelColor(x, y).red(), image.pixelColor(x, y).green(), image.pixelColor(x, y).blue())) > 330)
        self.assertGreater(bright, 12)
        self.assertIn("color: #a9c3c8", Path(__file__).resolve().parents[1].joinpath("资源", "theme.qss").read_text(encoding="utf-8"))

    def test_slider_tracks_ignore_legacy_bevel_while_default_embossed_knobs_ignore_it_too(self):
        for item_id in ("base_slider", "mc_slider"):
            node = MOD.build_item(item_id)[0]
            node["style"].update({"bevel": True, "bevelStyle": "recessed"})
            node["props"].update({"showLabel": False, "showValue": False})
            doc, _image = self.isolated_render(node)
            for pixel in (False, True):
                image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)
                w, h = node["frame"]["width"], node["frame"]["height"]
                color = lambda x, y: image.pixelColor(x, y).name()
                track_inside = color(100 + w - 10, 101)
                self.assertNotIn(track_inside, ("#373737", "#ffffff", "#555555"), (item_id, pixel))
                self.assertEqual(track_inside, node["style"]["track"] if item_id == "base_slider" else "#c6c6c6")
                knob_x = int(round(100 + (w - 12) * node["props"]["value"] / 100.0 + 6))
                # v1.7.0：柄的质感由 knobStyle 决定（默认立体高光），旧通用 bevel/recessed 不再把它压回平面。
                self.assertEqual(node["style"]["knobStyle"], "embossed")
                self.assertNotEqual(color(knob_x, 101), node["style"]["knob"])
                self.assertNotEqual(color(knob_x, 100 + h - 2), node["style"]["knob"])
                self.assertEqual(color(knob_x, 100 + h // 2), node["style"]["knob"])
                self.assertEqual((color(knob_x, 100), color(knob_x, 100 + h - 1)), ("#000000", "#000000"))
            svg = DocumentRenderer.export_svg(doc)
            self.assertIn("thumbbevel", svg)
            self.assertIn('fill="#ffffff" fill-opacity="0.651"', svg)
            self.assertNotIn('fill="#373737"', svg)
            self.assertNotIn('fill="#555555"', svg)
        self.assertFalse(C.DEFAULT_STYLE["slider"]["bevel"])
        self.assertFalse(C.STYLE_CONFIG["slider"]["bevel"])

    def test_button_embedded_text_offset_changes_png_and_svg_without_moving_button(self):
        node = MOD.build_item("base_button")[0]
        node["style"].update({"fill": "#000000", "fill2": "", "borderWidth": 0, "shadow": False, "bevel": False})
        node["props"].update({"label": "ABCD", "icon": "", "hotkey": "", "fontSize": 28, "fontWeight": 700, "textColor": "#ffffff", "align": "center"})
        doc, image = self.isolated_render(node)
        base = self.ink_stats(image, lambda c: c.red() > 240 and c.green() > 240 and c.blue() > 240, width=node["frame"]["width"], height=node["frame"]["height"])
        svg_base = DocumentRenderer.export_svg(doc)
        bx, by, _ = self.text_xy(svg_base, "ABCD")[0]
        node["props"].update({"textOffsetX": 24, "textOffsetY": -9})
        image2 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        moved = self.ink_stats(image2, lambda c: c.red() > 240 and c.green() > 240 and c.blue() > 240, width=node["frame"]["width"], height=node["frame"]["height"])
        self.assertAlmostEqual(moved[1] - base[1], 24, delta=0.6)
        self.assertAlmostEqual(moved[2] - base[2], -9, delta=0.6)
        self.assertEqual((node["frame"]["x"], node["frame"]["y"]), (100, 100))
        mx, my, _ = self.text_xy(DocumentRenderer.export_svg(doc), "ABCD")[0]
        self.assertAlmostEqual(mx - bx, 24, places=2)
        self.assertAlmostEqual(my - by, -9, places=2)

    def test_panel_title_and_subtitle_move_independently_in_png_and_svg(self):
        node = MOD.build_item("base_panel")[0]
        node["style"].update({"fill": "#00000000", "fill2": "", "borderWidth": 0, "shadow": False, "bevel": False})
        node["props"].update({"title": "TITLE", "subtitle": "SUB", "icon": "", "showHeader": True, "align": "left", "titleColor": "#ffffff",
                              "subtitleColor": "#ff0000", "titleSize": 28, "subtitleSize": 20, "divider": False, "padding": 20})
        doc, image = self.isolated_render(node)
        w, h = 360, 220
        white = lambda c: c.red() > 240 and c.green() > 240 and c.blue() > 240
        red = lambda c: c.red() > 240 and c.green() < 20 and c.blue() < 20
        title0 = self.ink_stats(image, white, width=w, height=h)
        sub0 = self.ink_stats(image, red, width=w, height=h)
        svg0 = DocumentRenderer.export_svg(doc)
        tx0, ty0, _ = self.text_xy(svg0, "TITLE")[0]
        sx0, sy0, _ = self.text_xy(svg0, "SUB")[0]
        node["props"].update({"titleOffsetX": 31, "titleOffsetY": 17, "subtitleOffsetX": -11, "subtitleOffsetY": 24})
        image2 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        title1 = self.ink_stats(image2, white, width=w, height=h)
        sub1 = self.ink_stats(image2, red, width=w, height=h)
        self.assertAlmostEqual(title1[1] - title0[1], 31, delta=0.6)
        self.assertAlmostEqual(title1[2] - title0[2], 17, delta=0.6)
        self.assertAlmostEqual(sub1[1] - sub0[1], -11, delta=0.6)
        self.assertAlmostEqual(sub1[2] - sub0[2], 24, delta=0.6)
        svg1 = DocumentRenderer.export_svg(doc)
        tx1, ty1, _ = self.text_xy(svg1, "TITLE")[0]
        sx1, sy1, _ = self.text_xy(svg1, "SUB")[0]
        self.assertAlmostEqual(tx1 - tx0, 31, places=2)
        self.assertAlmostEqual(ty1 - ty0, 17, places=2)
        self.assertAlmostEqual(sx1 - sx0, -11, places=2)
        self.assertAlmostEqual(sy1 - sy0, 24, places=2)

    def test_progress_label_and_value_move_independently_in_png_and_svg(self):
        node = MOD.build_item("base_progress")[0]
        node["style"].update({"track": "#00000000", "fill": "#00000000", "fill2": "", "borderWidth": 0, "shadow": False, "bevel": False})
        node["props"].update({"label": "LABEL", "value": 42, "showLabel": True, "showValue": False, "labelSize": 22, "labelColor": "#ffffff"})
        doc, image = self.isolated_render(node)
        w, h = node["frame"]["width"], 90
        white = lambda c: c.red() > 240 and c.green() > 240 and c.blue() > 240
        label0 = self.ink_stats(image, white, width=w, height=h)
        svg0 = DocumentRenderer.export_svg(doc)
        lx0, ly0, _ = self.text_xy(svg0, "LABEL")[0]
        node["props"].update({"labelOffsetX": 23, "labelOffsetY": 11})
        image2 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        label1 = self.ink_stats(image2, white, width=w, height=h)
        self.assertAlmostEqual(label1[1] - label0[1], 23, delta=0.6)
        self.assertAlmostEqual(label1[2] - label0[2], 11, delta=0.6)
        lx1, ly1, _ = self.text_xy(DocumentRenderer.export_svg(doc), "LABEL")[0]
        self.assertAlmostEqual(lx1 - lx0, 23, places=2)
        self.assertAlmostEqual(ly1 - ly0, 11, places=2)

        node["props"].update({"label": "", "showLabel": False, "showValue": True, "valueOffsetX": 0, "valueOffsetY": 0, "suffix": "%"})
        image3 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        value0 = self.ink_stats(image3, white, width=w, height=h)
        vx0, vy0, _ = self.text_xy(DocumentRenderer.export_svg(doc), "42%")[0]
        node["props"].update({"valueOffsetX": -19, "valueOffsetY": 13})
        image4 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        value1 = self.ink_stats(image4, white, width=w, height=h)
        self.assertAlmostEqual(value1[1] - value0[1], -19, delta=0.6)
        self.assertAlmostEqual(value1[2] - value0[2], 13, delta=0.6)
        vx1, vy1, _ = self.text_xy(DocumentRenderer.export_svg(doc), "42%")[0]
        self.assertAlmostEqual(vx1 - vx0, -19, places=2)
        self.assertAlmostEqual(vy1 - vy0, 13, places=2)

    def test_slider_label_and_slot_text_offsets_and_sizes_apply_in_png_and_svg(self):
        slider = MOD.build_item("base_slider")[0]
        slider["style"].update({"track": "#00000000", "fill": "#00000000", "fill2": "", "knob": "#00000000", "borderWidth": 0})
        slider["props"].update({"label": "LABEL", "showValue": False, "labelSize": 22, "labelColor": "#ffffff", "fontWeight": 700})
        doc, image = self.isolated_render(slider)
        w, h = slider["frame"]["width"], 90
        white = lambda c: c.red() > 240 and c.green() > 240 and c.blue() > 240
        before = self.ink_stats(image, white, width=w, height=h)
        lx0, ly0, _ = self.text_xy(DocumentRenderer.export_svg(doc), "LABEL")[0]
        slider["props"].update({"labelOffsetX": 27, "labelOffsetY": -10})
        after = self.ink_stats(DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True), white, width=w, height=h)
        self.assertAlmostEqual(after[1] - before[1], 27, delta=0.8)
        self.assertAlmostEqual(after[2] - before[2], -10, delta=0.8)
        lx1, ly1, _ = self.text_xy(DocumentRenderer.export_svg(doc), "LABEL")[0]
        self.assertAlmostEqual(lx1 - lx0, 27, places=2)
        self.assertAlmostEqual(ly1 - ly0, -10, places=2)

        slot = MOD.build_item("base_slot")[0]
        slot["style"].update({"fill": "#00000000", "border": "#00000000", "borderWidth": 0, "bevel": False, "bevelStyle": "soft"})
        slot["props"].update({"assetId": "", "glyph": "A", "glyphColor": "#ffffff", "count": None})
        slot["frame"].update({"x": 100, "y": 100})
        doc = M.create_blank_document()
        doc["nodes"] = [slot]
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        g0 = self.ink_stats(image, white, width=44, height=44)
        svg = DocumentRenderer.export_svg(doc)
        self.assertRegex(svg, r'<text x="22\.00" y="22\.00"[^>]*font-size="22\.00"')
        slot["props"].update({"glyphOffsetX": 12, "glyphOffsetY": -6})
        image2 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        g1 = self.ink_stats(image2, white, width=44, height=44)
        self.assertAlmostEqual(g1[1] - g0[1], 12, delta=0.8)
        self.assertAlmostEqual(g1[2] - g0[2], -6, delta=0.8)
        self.assertEqual(g1[0], g0[0])
        slot["props"].update({"glyphSize": 32, "count": 9, "countSize": 0, "countOffsetX": 0, "countOffsetY": 0})
        image2 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        g2 = self.ink_stats(image2, white, width=44, height=44)
        self.assertGreater(g2[0], g0[0] * 1.6)
        cream = lambda c: c.red() > 220 and c.green() > 220 and c.blue() > 180 and c.blue() < 245
        c0 = self.ink_stats(image2, cream, width=44, height=44)
        slot["props"].update({"countOffsetX": -16, "countOffsetY": -13})
        image3 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        c_move = self.ink_stats(image3, cream, width=44, height=44)
        self.assertAlmostEqual(c_move[1] - c0[1], -16, delta=1.0)
        self.assertAlmostEqual(c_move[2] - c0[2], -13, delta=1.0)
        self.assertEqual(c_move[0], c0[0])
        slot["props"]["countSize"] = 30
        image4 = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        c1 = self.ink_stats(image4, cream, width=44, height=44)
        self.assertGreater(c1[0], c0[0] * 2)
        svg2 = DocumentRenderer.export_svg(doc)
        self.assertRegex(svg2, r'<text x="34\.00" y="16\.00"[^>]*font-size="32\.00"')
        self.assertRegex(svg2, r'<text x="24\.00" y="27\.00"[^>]*font-size="30\.00"')

    def test_scroll_metrics_modern_and_minecraft_auto_thumb_width_and_fixed_height(self):
        for item_id, expected_width in (("base_scroll", 8), ("mc_scroll", 10)):
            with self.subTest(item=item_id):
                node = MOD.build_item(item_id)[0]
                w, h = node["frame"]["width"], node["frame"]["height"]
                auto = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
                self.assertGreater(auto["total_h"], auto["body"].height())
                self.assertGreater(auto["max_scroll"], 100)
                self.assertEqual(auto["track"].width(), expected_width)
                self.assertEqual(auto["track"].x(), w - auto["pad"] - expected_width)
                self.assertLess(auto["thumb"].height(), auto["track"].height())
                self.assertLess(auto["thumb"].height(), auto["total_h"])
                self.assertGreaterEqual(auto["thumb"].height(), node["props"]["scrollbarMinThumb"] - 0.01)
                self.assertAlmostEqual(auto["thumb"].y(), auto["track"].y(), places=3)
                self.assertAlmostEqual(auto["track"].bottom() + auto["pad"], h, places=3)
                node["props"]["scrollbarWidth"] = 24
                wider = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
                self.assertEqual(wider["track"].width(), 24)
                self.assertEqual(wider["body"].width(), auto["body"].width() - (24 - expected_width))
                auto_h = wider["thumb"].height()
                node["props"]["scrollbarThumbHeight"] = 63
                fixed = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
                self.assertEqual(fixed["thumb"].height(), 63)
                self.assertNotEqual(fixed["thumb"].height(), auto_h)
                node["props"]["scrollbarThumbHeight"] = 0
                self.assertAlmostEqual(DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))["thumb"].height(), auto_h, places=3)
        modern, mc = MOD.build_item("base_scroll")[0], MOD.build_item("mc_scroll")[0]
        self.assertEqual((modern["style"]["bevel"], mc["style"]["bevel"], mc["style"]["bevelStyle"]), (False, True, "raised"))
        self.assertEqual((mc["style"]["fill"], mc["style"]["radius"]), ("#c6c6c6", 0))

    def test_scroll_png_clips_and_moves_body_while_header_stays_fixed_and_svg_matches(self):
        node = MOD.build_item("base_scroll")[0]
        doc, image0 = self.isolated_render(node, pixel=False)
        w, h = node["frame"]["width"], node["frame"]["height"]
        m0 = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
        svg0 = DocumentRenderer.export_svg(doc)
        self.assertIn("旅者手册 · 第一章", svg0)
        self.assertIn(f'fill="{node["props"]["scrollbarThumb"]}"', svg0)
        self.assertIn('id="scrollclip', svg0)
        # 用 copy 出的固定标题/副标题区域做逐字节比较（不包含右侧滚动条，滑块会移动）。
        crop0 = image0.copy(100, 100, int(m0["track"].left() - 2), int(m0["body"].top() - 100)).convertToFormat(QImage.Format.Format_RGBA8888)
        node["props"]["scrollY"] = 173
        image1 = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        m1 = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
        crop1 = image1.copy(100, 100, int(m1["track"].left() - 2), int(m1["body"].top() - 100)).convertToFormat(QImage.Format.Format_RGBA8888)
        self.assertNotEqual(m0["offset"], m1["offset"])
        self.assertGreater(m1["thumb"].y(), m0["thumb"].y())
        self.assertEqual(crop0, crop1)
        body0 = image0.copy(100, 100 + int(m0["body"].top()), int(m0["body"].width()), int(m0["body"].height())).convertToFormat(QImage.Format.Format_RGBA8888)
        body1 = image1.copy(100, 100 + int(m1["body"].top()), int(m1["body"].width()), int(m1["body"].height())).convertToFormat(QImage.Format.Format_RGBA8888)
        self.assertNotEqual(body0, body1)
        svg1 = DocumentRenderer.export_svg(doc)
        self.assertNotIn("旅者手册 · 第一章", svg1)
        self.assertIn("装备养护", svg1)
        # 达到最大值时滑块到底；再增加偏移不会越界。
        node["props"]["scrollY"] = 999999
        bottom = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, w, h))
        self.assertAlmostEqual(bottom["offset"], bottom["max_scroll"], places=3)
        self.assertAlmostEqual(bottom["thumb"].bottom(), bottom["track"].bottom(), places=3)
        mc = MOD.build_item("mc_scroll")[0]
        mc_doc, mc_image = self.isolated_render(mc)
        self.assertFalse(mc_image.isNull())
        mc_svg = DocumentRenderer.export_svg(mc_doc)
        self.assertIn("圆石", mc_svg)
        self.assertIn(f'fill="{mc["props"]["scrollbarThumb"]}"', mc_svg)
        self.assertIn(f'stroke="{mc["props"]["scrollbarBorder"]}"', mc_svg)

    def wheel(self, doc_point, delta):
        canvas = self.win.canvas
        local = canvas.doc_to_widget(QPointF(*doc_point))
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def test_wheel_scrolls_only_selected_long_page_while_unselected_or_outside_still_zooms(self):
        node = MOD.build_item("base_scroll")[0]
        node["frame"].update({"x": 300, "y": 180})
        self.load_nodes([node])  # 未选中任何模块：鼠标扫过长页不能误滚。
        canvas = self.win.canvas
        start_zoom = canvas.zoom
        history = len(self.win.store.past)
        self.wheel((360, 230), -120)
        self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], 0)
        self.assertLess(canvas.zoom, start_zoom)  # 负 delta 落回普通画布缩放（缩小），而不是滚动。
        self.assertEqual(len(self.win.store.past), history)
        # 选中长页后：滚轮滚动自身且不缩放；同一段连续滚轮合并为一步撤销。
        self.win.store.set_selection([node["id"]])
        self.pump(3)
        zoom_selected = canvas.zoom
        self.wheel((360, 230), -120)
        first = self.win.store.node(node["id"])["props"]["scrollY"]
        self.assertGreater(first, 0)
        self.assertEqual(canvas.zoom, zoom_selected)
        self.assertEqual(len(self.win.store.past), history)
        self.wheel((360, 230), -120)
        second = self.win.store.node(node["id"])["props"]["scrollY"]
        self.assertGreater(second, first)
        self.assertEqual(canvas.zoom, zoom_selected)
        self.win.store.finish_edit()
        self.assertEqual(len(self.win.store.past), history + 1)
        self.assertEqual(self.win.store.past[-1]["label"], "滚动长页内容")
        max_scroll = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, node["frame"]["width"], node["frame"]["height"]))["max_scroll"]
        self.assertTrue(canvas.scroll_node_by(node["id"], 100000))
        self.win.store.finish_edit()
        self.assertAlmostEqual(self.win.store.node(node["id"])["props"]["scrollY"], max_scroll, places=2)
        before_up = self.win.store.node(node["id"])["props"]["scrollY"]
        self.wheel((360, 230), 120)
        self.win.store.finish_edit()
        self.assertLess(self.win.store.node(node["id"])["props"]["scrollY"], before_up)
        self.assertGreater(self.win.store.node(node["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.zoom, zoom_selected)
        y_before = self.win.store.node(node["id"])["props"]["scrollY"]
        self.wheel((1500, 900), 120)
        self.assertGreater(canvas.zoom, zoom_selected)
        self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], y_before)

    def test_scroll_library_insert_keeps_long_content_and_inspector_adjusts_width_height_text_and_top(self):
        # v1.6.6：默认关闭示例文字时新长页为空白；此用例验证开启开关后保留原始长文。
        self.win.library_panel.default_text_toggle.setChecked(True)
        self.win.add_library_item("base_scroll")
        self.pump(5)
        node = self.win.store.selected_nodes()[0]
        self.assertEqual(node["type"], "scroll")
        self.assertGreater(len(node["props"]["content"].splitlines()), 10)
        self.assertTrue(node["props"]["title"])
        self.win.inspector.set_mode("full")
        QTest.qWait(120)
        self.pump(4)
        node = self.win.store.node(node["id"])
        width = self.binding("node", "props.scrollbarWidth", "unit")
        width.spin.setValue(26)
        self.pump(3)
        self.assertEqual(self.win.store.node(node["id"])["props"]["scrollbarWidth"], 26)
        auto = DocumentRenderer.scroll_metrics(self.win.store.node(node["id"])["props"], QRectF(0, 0, node["frame"]["width"], node["frame"]["height"]))
        self.assertEqual(auto["track"].width(), 26)
        fixed = self.binding("node", "props.scrollbarThumbHeight", "unit")
        fixed.spin.setValue(58)
        self.pump(3)
        self.assertEqual(DocumentRenderer.scroll_metrics(self.win.store.node(node["id"])["props"], QRectF(0, 0, node["frame"]["width"], node["frame"]["height"]))["thumb"].height(), 58)
        body = self.binding("node", "props.content", "plain")
        self.assertIsInstance(body, QPlainTextEdit)
        body.setPlainText("\n".join(f"第 {i} 条 · 可滚轮浏览的长页内容" for i in range(1, 45)))
        self.win.store.finish_edit()
        self.pump(5)
        self.assertIn("第 44 条", self.win.store.node(node["id"])["props"]["content"])
        later = DocumentRenderer.scroll_metrics(self.win.store.node(node["id"])["props"], QRectF(0, 0, node["frame"]["width"], node["frame"]["height"]))
        self.assertGreater(later["max_scroll"], auto["max_scroll"])
        position = self.binding("node", "props.scrollY", "unit")
        position.spin.setValue(240)
        self.win.store.finish_edit()
        self.pump(4)
        self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], 240)
        reset = next(b for b in self.win.inspector.content.findChildren(QPushButton) if b.text() == "回到长页顶部")
        reset.click()
        self.pump(4)
        self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], 0)
        self.assertEqual(self.win.store.undo_label, "回到长页顶部")


if __name__ == "__main__":
    unittest.main()
