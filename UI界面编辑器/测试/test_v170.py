# -*- coding: utf-8 -*-
"""v1.7.0：旋转后的内嵌外接框、滑块/滚动条高光与四种柄样式。"""
from __future__ import annotations

import copy
import math
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from app import catalog as C
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class ThumbStyleV170Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def slider(self):
        node = MOD.build_item("base_slider")[0]
        node["frame"].update({"x": 100, "y": 100, "width": 280, "height": 54})
        node["props"].update({"showLabel": False, "showValue": False, "value": 50})
        return node

    def scroll(self):
        node = MOD.build_item("base_scroll")[0]
        node["frame"].update({"x": 100, "y": 100, "width": 380, "height": 300})
        return node

    @staticmethod
    def render(node, pixel=False):
        doc = M.create_blank_document()
        doc["nodes"] = [copy.deepcopy(node)]
        return DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)

    @staticmethod
    def svg(node):
        doc = M.create_blank_document()
        doc["nodes"] = [copy.deepcopy(node)]
        return DocumentRenderer.export_svg(doc)

    def test_style_defaults_roundtrip_and_invalid_values_fallback(self):
        self.assertEqual(C.DEFAULT_STYLE["slider"]["knobStyle"], "embossed")
        self.assertEqual(C.DEFAULT_PROPS["scroll"]["scrollbarThumbStyle"], "embossed")
        self.assertEqual([v for v, _ in C.THUMB_STYLE_CHOICES], ["embossed", "pixel", "pill", "flat"])
        for value, _ in C.THUMB_STYLE_CHOICES:
            slider, scroll = self.slider(), self.scroll()
            slider["style"]["knobStyle"] = value
            scroll["props"]["scrollbarThumbStyle"] = value
            self.assertEqual(M.normalise_node(slider)["style"]["knobStyle"], value)
            self.assertEqual(M.normalise_node(scroll)["props"]["scrollbarThumbStyle"], value)
        slider, scroll = self.slider(), self.scroll()
        slider["style"]["knobStyle"] = "bogus"
        scroll["props"]["scrollbarThumbStyle"] = "bogus"
        self.assertEqual(M.normalise_node(slider)["style"]["knobStyle"], "embossed")
        self.assertEqual(M.normalise_node(scroll)["props"]["scrollbarThumbStyle"], "embossed")

    def test_slider_four_knob_styles_have_distinct_png_and_svg_depth(self):
        nodes = {}
        for mode, _ in C.THUMB_STYLE_CHOICES:
            node = self.slider()
            node["style"]["knobStyle"] = mode
            nodes[mode] = node
        base = QColor("#a7ead6")
        for pixel in (False, True):
            images = {mode: self.render(node, pixel) for mode, node in nodes.items()}
            color = lambda image, x, y: image.pixelColor(x, y)
            flat = images["flat"]
            self.assertTrue(all(color(flat, 240, y).name() == "#a7ead6" for y in range(101, 152)))
            self.assertGreater(color(images["embossed"], 240, 101).lightness(), base.lightness())
            self.assertLess(color(images["embossed"], 240, 152).lightness(), base.lightness())
            self.assertEqual(color(images["pixel"], 240, 101).name(), "#ffffff")
            self.assertEqual(color(images["pixel"], 244, 127).name(), "#555555")
            pill = [color(images["pill"], 240, y) for y in range(101, 153)]
            self.assertGreater(len({c.name() for c in pill}), 3)
            self.assertNotEqual(pill[0].name(), pill[-1].name())
        svgs = {mode: self.svg(node) for mode, node in nodes.items()}
        self.assertNotIn("thumbbevel", svgs["flat"])
        self.assertIn("thumbbevel", svgs["embossed"])
        self.assertIn('fill-opacity="0.651"', svgs["embossed"])
        self.assertIn('fill="#555555"', svgs["pixel"])
        self.assertIn('stroke-opacity=".14"', svgs["pill"])
        self.assertEqual(len(set(svgs.values())), 4)

    def test_scrollbar_four_thumb_styles_have_distinct_png_and_svg_depth(self):
        nodes = {}
        for mode, _ in C.THUMB_STYLE_CHOICES:
            node = self.scroll()
            node["props"]["scrollbarThumbStyle"] = mode
            nodes[mode] = node
        base = QColor("#53c6a9")
        for pixel in (False, True):
            images = {mode: self.render(node, pixel) for mode, node in nodes.items()}
            for mode, node in nodes.items():
                m = DocumentRenderer.scroll_metrics(node["props"], QRectF(100, 100, 380, 300), [])
                thumb = m["thumb"]
                cx, top = int(thumb.x() + thumb.width() / 2), int(thumb.y())
                bottom = int(thumb.bottom()) - 1
                color = lambda y, x=cx, image=images[mode]: image.pixelColor(x, y)
                if mode == "flat":
                    self.assertTrue(all(color(y).name() == "#53c6a9" for y in range(top + 1, bottom + 1)))
                elif mode == "embossed":
                    self.assertGreater(color(top + 1).lightness(), base.lightness())
                    self.assertLess(color(bottom).lightness(), base.lightness())
                elif mode == "pixel":
                    self.assertEqual(color(top + 1).name(), "#ffffff")
                    self.assertEqual(color(top + 12, int(thumb.right()) - 2).name(), "#555555")
                else:
                    self.assertNotEqual(color(top + 1).name(), color(bottom).name())
        svgs = {mode: self.svg(node) for mode, node in nodes.items()}
        self.assertNotIn("thumbbevel", svgs["flat"])
        self.assertIn("thumbbevel", svgs["embossed"])
        self.assertIn('fill-opacity="0.651"', svgs["embossed"])
        self.assertIn('fill="#555555"', svgs["pixel"])
        self.assertIn('stroke-opacity=".14"', svgs["pill"])
        self.assertEqual(len(set(svgs.values())), 4)


class RotatedBoundsV170Tests(unittest.TestCase):
    def setUp(self):
        self.scroll = MOD.build_item("base_scroll")[0]
        self.child = MOD.build_item("base_button")[0]
        self.child["parentId"] = self.scroll["id"]
        self.child["frame"].update({"x": 44, "y": 30, "width": 156, "height": 44})

    def test_rotated_inset_bounds_follow_true_aabb_and_recover_both_extremes(self):
        body_w = M.scroll_text_column(self.scroll["props"], 380, 300)[1]
        self.assertAlmostEqual(body_w, 332.0)
        for angle, expected in ((0, (0.0, 176.0, 0.0)), (90, (-56.0, 232.0, 56.0)),
                                (180, (0.0, 176.0, 0.0)), (270, (-56.0, 232.0, 56.0))):
            xmin, xmax = M.embedded_x_bounds(self.scroll, 156, 44, angle)
            self.assertAlmostEqual(xmin, expected[0], delta=1e-7)
            self.assertAlmostEqual(xmax, expected[1], delta=1e-7)
            self.child["rotation"] = angle
            self.assertAlmostEqual(M.embedded_y_minimum(self.child), expected[2], delta=1e-7)
        hx, hy = M.embedded_rotated_half_extents(156, 44, 45)
        self.assertAlmostEqual(hx, hy, delta=1e-9)
        self.assertAlmostEqual(hx, 100 / math.sqrt(2), delta=1e-7)
        for angle in (0, 10, 28, 45, 73, 90, 135, 180, 270, 350):
            with self.subTest(angle=angle):
                child = copy.deepcopy(self.child)
                child["rotation"] = angle
                for x, y, edge in ((9999, 9999, "right"), (-9999, -9999, "left"), (9999, -9999, "top")):
                    child["frame"].update({"x": x, "y": y})
                    raw = M.create_blank_document()
                    raw["nodes"] = [copy.deepcopy(self.scroll), copy.deepcopy(child)]
                    node = M.get_node(M.normalise_document(raw), child["id"])
                    corners = M.rotated_corners(node["frame"], angle)
                    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
                    self.assertGreaterEqual(min(xs), -1e-6)
                    self.assertLessEqual(max(xs), body_w + 1e-6)
                    self.assertGreaterEqual(min(ys), -1e-6)
                    if edge == "right":
                        self.assertAlmostEqual(max(xs), body_w, delta=1e-5)
                    elif edge == "left":
                        self.assertAlmostEqual(min(xs), 0.0, delta=1e-5)
                    else:
                        self.assertAlmostEqual(min(ys), 0.0, delta=1e-5)
        self.child["rotation"] = 90
        raw = M.create_blank_document()
        raw["nodes"] = [copy.deepcopy(self.scroll), copy.deepcopy(self.child)]
        doc = M.normalise_document(raw)
        M.nudge_nodes(doc, [self.child["id"]], -999, -999)
        node = M.get_node(doc, self.child["id"])
        self.assertEqual((node["frame"]["x"], node["frame"]["y"]), (-56.0, 56.0))
        M.nudge_nodes(doc, [self.child["id"]], 11, 13)
        self.assertEqual((node["frame"]["x"], node["frame"]["y"]), (-45.0, 69.0))


class GuiV170Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v170_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)
        self.scroll = MOD.build_item("base_scroll")[0]
        self.scroll["frame"].update({"x": 300, "y": 160})
        self.child = MOD.build_item("base_button")[0]
        self.child.update({"parentId": self.scroll["id"], "name": "旋转边界按钮"})
        self.child["frame"].update({"x": 44, "y": 30, "width": 156, "height": 44})
        self.load([self.scroll, self.child], self.child["id"], "simple")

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

    def load(self, nodes, node_id, mode):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([node_id])
        self.win.inspector.set_mode(mode)
        QTest.qWait(120)
        self.pump(5)

    def binding(self, path, kind=None):
        return next(b["widget"] for b in self.win.inspector.bindings if b["scope"] == "node" and b["path"] == path and (kind is None or b["kind"] == kind))

    def drag_child(self, canvas, node, screen_dx):
        center = canvas._child_widget_transform(node).map(QPointF(node["frame"]["width"] / 2, node["frame"]["height"] / 2)).toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        self.pump(1)
        for k in range(1, 5):
            QTest.mouseMove(canvas, center + QPoint(round(screen_dx * k / 4), 0))
            self.pump(1)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + QPoint(round(screen_dx), 0))
        self.pump(5)

    def aabb(self, node):
        corners = M.rotated_corners(node["frame"], node.get("rotation", 0))
        return tuple(round(v, 9) for v in (min(x for x, _ in corners), max(x for x, _ in corners), min(y for _, y in corners)))

    def test_inspector_thumb_style_choices_persist_and_change_svg(self):
        slider = MOD.build_item("base_slider")[0]
        self.load([slider], slider["id"], "simple")
        quick = self.binding("style.knobStyle", "segmented")
        self.assertEqual(quick.value(), "embossed")
        quick._buttons["pill"].click()
        self.pump(4)
        self.assertEqual(self.win.store.node(slider["id"])["style"]["knobStyle"], "pill")
        self.win.inspector.set_mode("full")
        QTest.qWait(100)
        self.pump(4)
        control = self.binding("style.knobStyle", "segmented")
        self.assertEqual(control.value(), "pill")
        control._buttons["flat"].click()
        self.pump(4)
        self.assertEqual(self.win.store.node(slider["id"])["style"]["knobStyle"], "flat")
        self.win.store.undo()
        self.pump(3)
        self.assertEqual(self.win.store.node(slider["id"])["style"]["knobStyle"], "pill")
        self.assertIn('stroke-opacity=".14"', DocumentRenderer.export_svg(self.win.store.doc))
        scroll = self.scroll
        self.load([scroll], scroll["id"], "full")
        style = self.binding("props.scrollbarThumbStyle", "segmented")
        style._buttons["pixel"].click()
        self.pump(4)
        self.assertEqual(self.win.store.node(scroll["id"])["props"]["scrollbarThumbStyle"], "pixel")
        self.assertIn('fill="#555555"', DocumentRenderer.export_svg(self.win.store.doc))

    def test_rotating_reflows_inside_and_drag_reaches_true_rotated_edges(self):
        canvas = self.win.canvas
        rotation = self.binding("rotation", "unit")
        rotation.spin.setValue(90)
        self.win.store.finish_edit()
        self.pump(5)
        node = self.win.store.node(self.child["id"])
        self.assertEqual(node["rotation"], 90.0)
        self.assertEqual((node["frame"]["x"], node["frame"]["y"]), (44.0, 56.0))
        self.assertEqual(self.aabb(node), (100.0, 144.0, 0.0))
        x_input, y_input = self.binding("frame.x", "unit"), self.binding("frame.y", "unit")
        self.assertEqual((x_input.spin.minimum(), x_input.spin.maximum()), (-56.0, 232.0))
        self.assertEqual(y_input.spin.minimum(), 56.0)
        y_input.spin.setValue(-999)
        self.win.store.finish_edit()
        self.pump(4)
        self.assertEqual(self.win.store.node(self.child["id"])["frame"]["y"], 56.0)
        x_input = self.binding("frame.x", "unit")
        x_input.spin.setValue(-999)
        self.win.store.finish_edit()
        self.pump(4)
        node = self.win.store.node(self.child["id"])
        self.assertEqual(node["frame"]["x"], -56.0)
        self.assertEqual(self.aabb(node), (0.0, 44.0, 0.0))
        self.drag_child(canvas, node, round(500 * canvas.zoom))
        right = self.win.store.node(self.child["id"])
        self.assertEqual((right["frame"]["x"], right["frame"]["y"]), (232.0, 56.0))
        self.assertEqual(self.aabb(right), (288.0, 332.0, 0.0))
        self.drag_child(canvas, right, -round(500 * canvas.zoom))
        left = self.win.store.node(self.child["id"])
        self.assertEqual((left["frame"]["x"], left["frame"]["y"]), (-56.0, 56.0))
        self.drag_child(canvas, left, round(32 * canvas.zoom))
        back = self.win.store.node(self.child["id"])
        self.assertGreater(back["frame"]["x"], -56.0)
        self.assertLessEqual(back["frame"]["x"], -24.0)
        self.assertEqual(self.win.store.node(self.scroll["id"])["frame"]["x"], 300)
        self.assertEqual(self.win.store.node(self.scroll["id"])["frame"]["y"], 160)
        rotation = self.binding("rotation", "unit")
        rotation.spin.setValue(45)
        self.win.store.finish_edit()
        self.pump(5)
        turned = self.win.store.node(self.child["id"])
        self.assertEqual(turned["rotation"], 45.0)
        self.assertAlmostEqual(turned["frame"]["x"], 100 / math.sqrt(2) - 78, delta=1e-5)
        corners = M.rotated_corners(turned["frame"], 45)
        self.assertAlmostEqual(min(x for x, _ in corners), 0.0, delta=1e-5)
        self.assertGreaterEqual(min(y for _, y in corners), -1e-5)
        x_input, y_input = self.binding("frame.x", "unit"), self.binding("frame.y", "unit")
        # Inspector 数值框是整数：下限向上取整、右限向下取整，保证输入值仍在真实外接框范围内。
        self.assertEqual(x_input.spin.minimum(), math.ceil(100 / math.sqrt(2) - 78))
        self.assertEqual(x_input.spin.maximum(), math.floor(332 - 100 / math.sqrt(2) - 78))
        self.assertEqual(y_input.spin.minimum(), math.ceil(100 / math.sqrt(2) - 22))


if __name__ == "__main__":
    unittest.main()
