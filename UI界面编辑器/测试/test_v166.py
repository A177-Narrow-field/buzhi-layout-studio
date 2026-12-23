# -*- coding: utf-8 -*-
"""v1.6.6 第六轮：属性滚轮焦点、精简长页、空白库项、滚轮反转与滚动条避让文字。"""
from __future__ import annotations

import copy
import math
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton

from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class AdaptiveColumnV166Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def test_text_column_never_overlaps_bar_for_either_side_any_width_gap_or_horizontal_offset(self):
        rect = QRectF(0, 0, 380, 300)
        tried = 0
        for side in ("right", "left"):
            for width in (8, 24, 60):
                for gap in (0, 8, 24):
                    for offset_x in (-400, -230, -120, -30, 0, 20, 80, 300, 400):
                        with self.subTest(side=side, width=width, gap=gap, offset=offset_x):
                            props = copy.deepcopy(MOD.build_item("base_scroll")[0]["props"])
                            props.update({"scrollbarSide": side, "scrollbarWidth": width, "scrollbarGap": gap, "scrollbarOffsetX": offset_x})
                            m = DocumentRenderer.scroll_metrics(props, rect)
                            track, body = m["track"], m["body"]
                            self.assertTrue(rect.contains(track), f"轨道越出长页：{track}")
                            self.assertTrue(body.left() >= rect.left() + m["pad"] - 0.001)
                            self.assertTrue(body.right() <= rect.right() - m["pad"] + 0.001)
                            self.assertGreater(body.width(), 0.9)
                            # 共同文字列只能在轨道左边或以右留出完整 gap，绝不允许压进轨道。
                            left_of_bar = body.right() <= track.left() - gap + 0.001
                            right_of_bar = body.left() >= track.right() + gap - 0.001
                            self.assertTrue(left_of_bar or right_of_bar, f"正文与轨道重叠：body={body} track={track} gap={gap}")
                            if gap >= 0:
                                self.assertFalse(body.intersects(track))
                            tried += 1
        self.assertEqual(tried, 2 * 3 * 3 * 9)

    def test_mc_left_bar_title_subtitle_and_divider_render_outside_track_in_png_and_svg(self):
        node = MOD.build_item("mc_scroll")[0]
        props = node["props"]
        props["scrollbarSide"] = "left"
        rect = QRectF(0, 0, node["frame"]["width"], node["frame"]["height"])
        m = DocumentRenderer.scroll_metrics(props, rect)
        self.assertGreaterEqual(m["body"].left(), m["track"].right() + props["scrollbarGap"] - 0.001)
        self.assertEqual(m["body"].width(), 294)
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
        # #111111 是原版长页标题颜色。旧布局标题从 x=14 起会被 x14..24 的左侧轨道盖掉首字；
        # 现在标题与正文同列，从 x32 起画，轨道左边不应再有标题像素。
        ink = [(x, y) for y in range(0, int(math.ceil(m["body"].top()))) for x in range(0, image.width()) if image.pixelColor(x, y).name() == "#111111"]
        self.assertGreater(len(ink), 20)
        self.assertGreaterEqual(min(x for x, y in ink), int(math.floor(m["body"].left())))
        self.assertEqual([(x, y) for x, y in ink if x < m["track"].right()], [])
        # SVG 的标题、分隔线和裁切都使用同一安全文字列；超长标题不能溢出盖到左侧滚动条。
        props["title"] = props["title"] * 8
        svg = DocumentRenderer.export_svg(doc)
        self.assertIn('scrollheaderclip', svg)
        self.assertIn(f'<text x="{m["body"].left():.2f}"', svg)
        self.assertIn(f'<line x1="{m["body"].left():.2f}"', svg)
        self.assertIn(f'x2="{m["body"].right():.2f}"', svg)
        self.assertIn(f'<rect x="{m["body"].left():.2f}" y="0" width="{m["body"].width():.2f}" height="{m["body"].top():.2f}"', svg)

    def test_base_bar_moved_across_center_makes_room_on_the_other_side_for_header_and_body(self):
        node = MOD.build_item("base_scroll")[0]
        props = node["props"]
        props.update({"scrollbarSide": "left", "scrollbarOffsetX": 100, "scrollbarThumbStyle": "flat", "title": "这是一个足够长的标题用来检查不压在滚动条下面", "subtitle": "副标题同样必须在文字列里"})
        rect = QRectF(0, 0, node["frame"]["width"], node["frame"]["height"])
        m = DocumentRenderer.scroll_metrics(props, rect)
        self.assertAlmostEqual(m["track"].x(), 16 + 100)
        # 左侧留给文字的净宽比右侧小，自动换到轨道右边（轨道右缘+gap）。
        self.assertAlmostEqual(m["body"].left(), m["track"].right() + props["scrollbarGap"])
        self.assertGreater(m["body"].left(), m["track"].right())
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        svg = DocumentRenderer.export_svg(doc)
        self.assertIn(f'<text x="{m["body"].left():.2f}"', svg)
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertFalse(image.isNull())
        # 亮色标题/副标题/正文都只能出现在轨道右侧的列里；轨道及其左侧只有底/边色。
        light = [(x, y) for y in range(0, int(m["body"].bottom())) for x in range(0, int(math.ceil(m["track"].right()))) if image.pixelColor(x, y).lightness() > 180]
        self.assertEqual(light[:12], [])


class GuiV166Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v166_")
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

    def load_nodes(self, nodes, select=None, mode="simple"):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        if select is not None:
            self.win.store.set_selection(select)
        self.win.inspector.set_mode(mode)
        QTest.qWait(120)
        self.pump(5)

    def wheel_event(self, target, delta=0, pixel=0, *, inverted=False, modifiers=Qt.KeyboardModifier.NoModifier, at=None):
        point = QPoint(target.width() // 2, target.height() // 2) if at is None else QPoint(*at)
        event = QWheelEvent(QPointF(point), QPointF(target.mapToGlobal(point)), QPoint(0, pixel), QPoint(0, delta),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, inverted)
        QApplication.sendEvent(target, event)
        self.pump(3)

    def test_property_textarea_wheel_always_scrolls_inspector_even_after_click(self):
        scroll = MOD.build_item("base_scroll")[0]
        scroll["props"]["content"] = "\n".join(f"第 {i} 条：这是比较长的属性文字，用来让多行文本框出现内部滚动条。" for i in range(1, 35))
        # 完整模式属性更长，确保外层面板可滚动；控件焦点路由与精简模式相同。
        self.load_nodes([scroll], [scroll["id"]], mode="full")
        inspector = self.win.inspector
        edit = self.binding("node", "props.content", "plain")
        self.assertIsInstance(edit, QPlainTextEdit)
        outer = inspector.scroll.verticalScrollBar()
        internal = edit.verticalScrollBar()
        self.assertGreater(outer.maximum(), 120)
        self.assertGreater(internal.maximum(), 0)
        outer.setValue(120)
        # 1) 未点击文本域，滚轮在正文区域上只能滚外层属性面板，不能滚文本框自己。
        self.wheel_event(edit.viewport(), delta=-120)
        self.assertGreater(outer.value(), 120)
        self.assertEqual(internal.value(), 0)
        # 2) 未聚焦时连它的内部滚动条也不接受滚轮，同样滚外层。
        outer_before = outer.value()
        outer.setValue(max(0, outer_before - 20))
        outer_before = outer.value()
        self.wheel_event(internal, delta=-120)
        self.assertGreater(outer.value(), outer_before)
        self.assertEqual(internal.value(), 0)
        # 3) v1.9.2：明确点击进入文本框后也只能用键盘/光标/内部滚动条滚正文；
        #    鼠标滚轮仍属于外层面板，不会把属性正文滚跑，更不改文档。
        edit.verticalScrollBar().setValue(0)
        QTest.mouseClick(edit.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(30, 24))
        self.pump(4)
        self.assertTrue(edit.hasFocus() or edit.viewport().hasFocus())
        outer.setValue(100)
        QTest.qWait(20)
        self.wheel_event(edit.viewport(), delta=-120)
        self.assertGreater(outer.value(), 100)
        self.assertEqual(internal.value(), 0)
        self.assertEqual(self.win.store.doc["nodes"][0]["props"]["content"], scroll["props"]["content"])
        # 4) 即使点过文本框，悬停它自己的内部滚动条也只滚外层属性面板。
        outer_before = outer.value()
        self.wheel_event(internal, delta=-120)
        self.assertGreater(outer.value(), outer_before)
        self.assertEqual(internal.value(), 0)
        # 5) 点回画布后焦点释放，行为不变。
        self.win.canvas.setFocus(Qt.FocusReason.MouseFocusReason)
        self.pump(3)
        self.assertFalse(edit.hasFocus())
        internal.setValue(0)
        outer.setValue(100)
        self.wheel_event(edit.viewport(), delta=-120)
        self.assertGreater(outer.value(), 100)
        self.assertEqual(internal.value(), 0)
        outer.setValue(140)
        outer_before = outer.value()
        self.wheel_event(internal, delta=120)
        self.assertLess(outer.value(), outer_before)
        self.assertEqual(internal.value(), 0)

    def test_compact_long_page_is_five_core_fields_for_both_styles_and_full_retains_advanced_controls(self):
        heights = {}
        for kind in ("base_scroll", "mc_scroll"):
            with self.subTest(kind=kind):
                node = MOD.build_item(kind)[0]
                self.load_nodes([node], [node["id"]], mode="simple")
                inspector = self.win.inspector
                props_paths = {b["path"] for b in inspector.bindings if b["scope"] == "node" and b["path"].startswith("props.")}
                # v1.9.0：精简首屏直接显示自带文字的字体、字号、行高和内边距；高级滚动条微调仍在完整模式。
                self.assertEqual(props_paths, {"props.title", "props.subtitle", "props.content", "props.contentOpacity", "props.backgroundOpacity", "props.scrollbarSide", "props.scrollbarWidth", "props.fontFamily", "props.fontWeight", "props.titleSize", "props.subtitleSize", "props.fontSize", "props.lineHeight", "props.letterSpacing", "props.itemGap", "props.contentPadding"})
                self.assertFalse(any(b.text() == "回到长页顶部" for b in inspector.content.findChildren(QPushButton)))
                labels = [lab.text() for lab in inspector.content.findChildren(QLabel) if lab.objectName() == "fieldLabel"]
                self.assertIn("滚动条放在", labels)
                self.assertIn("滚动条宽度", labels)
                for advanced_label in ("水平微调 X（正=右）", "垂直微调 Y（正=下）", "当前滚动位置（px，0 = 顶部）"):
                    self.assertNotIn(advanced_label, labels)
                for core_label in ("字体", "标题 / 副标题字号", "正文字号 / 行高（倍）", "字距 / 条目间距 / 内边距"):
                    self.assertIn(core_label, labels)
                hint = next(lab.text() for lab in inspector.content.findChildren(QLabel) if lab.objectName() == "hintText" and "正文每行一条" in lab.text())
                self.assertLess(len(hint), 65)
                heights[kind] = inspector.content.sizeHint().height()
                self.win.inspector.set_mode("full")
                QTest.qWait(120)
                self.pump(4)
                full_paths = {b["path"] for b in inspector.bindings if b["scope"] == "node" and b["path"].startswith("props.")}
                for advanced in ("props.titleSize", "props.fontSize", "props.scrollbarOffsetX", "props.scrollbarOffsetY", "props.showScrollbar", "props.scrollY"):
                    self.assertIn(advanced, full_paths)
                self.assertTrue(any(b.text() == "回到长页顶部" for b in inspector.content.findChildren(QPushButton)))
                self.assertGreater(inspector.content.sizeHint().height(), heights[kind] * 1.5)

    def test_default_text_off_inserts_completely_blank_long_pages_in_both_styles_and_on_restores_samples(self):
        panel = self.win.library_panel
        self.assertFalse(panel.default_text_enabled)
        for kind in ("base_scroll", "mc_scroll"):
            with self.subTest(kind=kind, enabled=False):
                self.win.add_library_item(kind)
                self.pump(4)
                node = self.win.store.selected_nodes()[0]
                self.assertEqual(node["type"], "scroll")
                self.assertEqual((node["props"]["title"], node["props"]["subtitle"], node["props"]["content"]), ("", "", ""))
                self.assertGreater(node["props"]["scrollbarWidth"], 0)
                svg = DocumentRenderer.export_svg(self.win.store.doc)
                for sample in ("旅者手册", "晨雾还没散去", "行囊物品栏", "圆石", "橡木木板"):
                    self.assertNotIn(sample, svg)
                self.assertFalse(DocumentRenderer.render_to_image(self.win.store.doc, 0.5).isNull())
        panel.default_text_toggle.setChecked(True)
        self.pump(3)
        for kind in ("base_scroll", "mc_scroll"):
            with self.subTest(kind=kind, enabled=True):
                self.win.add_library_item(kind)
                self.pump(4)
                sample = next(n for n in reversed(self.win.store.doc["nodes"]) if n["type"] == "scroll")
                self.assertTrue(sample["props"]["title"])
                self.assertTrue(sample["props"]["subtitle"])
                self.assertGreater(len(sample["props"]["content"].splitlines()), 5)

    def test_every_library_item_has_no_visible_sample_text_when_blank_mode_clears_it(self):
        text_keys = ("title", "subtitle", "icon", "label", "text", "glyph", "content", "hotkey")
        seen = set()
        for group in MOD.LIBRARY_GROUPS:
            for item in group["items"]:
                item_id = item["id"]
                if item_id in seen:
                    continue
                seen.add(item_id)
                with self.subTest(item=item_id):
                    blank = MOD.blank_library_text(MOD.build_item(item_id))
                    for node in blank:
                        props = node.get("props", {})
                        for key in text_keys:
                            self.assertEqual(props.get(key, ""), "", f"{item_id}/{node['type']} 仍带示例文字 {key}")
                        if node["type"] in ("progress", "slider"):
                            self.assertFalse(props.get("showLabel", False))
                            self.assertFalse(props.get("showValue", False))
                            self.assertEqual(props.get("suffix", ""), "")
                        if node["type"] == "scroll":
                            self.assertEqual(node["name"], item["label"])
        self.assertEqual(len(seen), 25)

    def canvas_wheel(self, canvas, raw_angle=0, raw_pixel=0, *, inverted=False, modifiers=Qt.KeyboardModifier.NoModifier, doc_point=(500, 300)):
        local = canvas.doc_to_widget(QPointF(*doc_point))
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(0, raw_pixel), QPoint(0, raw_angle),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, inverted)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def test_inverted_wheel_up_scrolls_back_for_mouse_pixels_and_ctrl_still_zooms_both_styles(self):
        for kind in ("base_scroll", "mc_scroll"):
            with self.subTest(kind=kind):
                node = MOD.build_item(kind)[0]
                node["frame"].update({"x": 300, "y": 160})
                node["props"]["scrollY"] = 200
                self.load_nodes([node], select=[node["id"]], mode="simple")
                canvas = self.win.canvas
                zoom = canvas.zoom
                # 系统反转滚轮时，向上滚的原始 delta 为负且 inverted=True；必须先归一到向上。
                self.canvas_wheel(canvas, raw_angle=-120, inverted=True)
                up1 = self.win.store.node(node["id"])["props"]["scrollY"]
                self.assertLess(up1, 200)
                self.assertEqual(canvas.zoom, zoom)
                # 反转模式下原始正值表示向下，应继续往页底滚，而不是向上。
                self.canvas_wheel(canvas, raw_angle=120, inverted=True)
                down = self.win.store.node(node["id"])["props"]["scrollY"]
                self.assertGreater(down, up1)
                self.assertEqual(canvas.zoom, zoom)
                # 高精度触控板只送 pixelDelta 时同样遵守 inverted。
                self.canvas_wheel(canvas, raw_pixel=-15, inverted=True)
                up_pixel = self.win.store.node(node["id"])["props"]["scrollY"]
                self.assertLess(up_pixel, down)
                self.assertEqual(canvas.zoom, zoom)
                # 常规非反转滚轮仍然向上减、向下加。
                self.win.store.finish_edit()
                self.canvas_wheel(canvas, raw_angle=120, inverted=False)
                normal_up = self.win.store.node(node["id"])["props"]["scrollY"]
                self.assertLess(normal_up, up_pixel)
                self.assertEqual(canvas.zoom, zoom)
                # Ctrl 在反转模式下仍先缩放，不移动 scrollY。
                y_before = self.win.store.node(node["id"])["props"]["scrollY"]
                zoom_before = canvas.zoom
                self.canvas_wheel(canvas, raw_angle=-120, inverted=True, modifiers=Qt.KeyboardModifier.ControlModifier, doc_point=(500, 300))
                self.assertGreater(canvas.zoom, zoom_before)
                self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], y_before)
                # 连续反转向上轮可实际回到顶部，不会卡在中间或反向。
                self.win.store.finish_edit()
                for _ in range(12):
                    self.canvas_wheel(canvas, raw_angle=-120, inverted=True, doc_point=(500, 300))
                self.assertEqual(self.win.store.node(node["id"])["props"]["scrollY"], 0)
                self.assertGreater(canvas.zoom, zoom_before)


if __name__ == "__main__":
    unittest.main()
