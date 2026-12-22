from __future__ import annotations

import copy
import math
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import catalog as C
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


def make_doc(node):
    doc = M.create_blank_document()
    doc["nodes"] = [node]
    return doc


class DefaultsV160Tests(unittest.TestCase):
    def test_blank_document_is_16_9_and_styles_default_to_square(self):
        doc = M.create_blank_document()
        self.assertEqual((doc["screen"]["width"], doc["screen"]["height"]), (1920, 1080))
        self.assertEqual(doc["screen"]["width"] * 9, doc["screen"]["height"] * 16)
        for node_type in ("panel", "button", "slot", "image", "progress", "slider", "shape"):
            node = C.create_node(node_type)
            self.assertEqual((node["style"]["corner"], node["style"]["radius"]), ("square", 0), node_type)

    def test_rotation_bounds_and_normalisation(self):
        node = C.create_node("shape", {"frame": {"x": 100, "y": 100, "width": 200, "height": 100}, "rotation": 90})
        doc = make_doc(node)
        self.assertEqual(M.selection_bounds(doc, [node["id"]]), {"x": 150, "y": 50, "width": 100, "height": 200})
        raw = M.create_blank_document()
        raw["nodes"] = [copy.deepcopy(node)]
        raw["nodes"][0]["rotation"] = 999
        self.assertEqual(M.normalise_document(raw)["nodes"][0]["rotation"], 360)
        old = C.create_node("button")
        old.pop("rotation", None)
        self.assertNotIn("rotation", M.normalise_node(old))

    def test_slider_shapes_and_merged_minecraft_group(self):
        base = MOD.build_item("base_slider")[0]
        self.assertEqual((base["type"], base["props"]["value"], base["props"]["label"]), ("slider", 50, "滑块"))
        self.assertEqual((base["style"]["corner"], base["style"]["radius"], base["style"]["track"]), ("square", 0, "#0c131e"))
        self.assertTrue(base["style"]["knob"])
        mc = MOD.build_item("mc_slider")[0]
        self.assertEqual((mc["type"], mc["frame"]["width"], mc["frame"]["height"], mc["props"]["value"]), ("slider", 200, 44, 60))
        self.assertEqual((mc["style"]["bevel"], mc["style"]["bevelStyle"], mc["style"]["fill"], mc["style"]["knob"]), (False, "soft", "#a8a8a8", "#c6c6c6"))
        self.assertEqual(mc["props"]["labelColor"], "#f2f2f2")
        bar = MOD.build_item("lite_inset_bar")[0]
        self.assertEqual((bar["type"], bar["style"]["track"], bar["style"]["fill"], bar["style"]["bevel"], bar["style"]["bevelStyle"]), ("progress", "#000000", "#3b3b3b", True, "recessed"))
        self.assertEqual((bar["style"]["borderWidth"], bar["props"]["value"]), (0, 64))
        groups = {group["title"]: [item["id"] for item in group["items"]] for group in MOD.LIBRARY_GROUPS}
        self.assertEqual(groups["基础模块"], ["base_panel", "base_button", "base_label", "base_slot", "base_image", "base_progress", "base_slider", "base_scroll", "base_shape"])
        self.assertEqual(groups["Minecraft · 我的世界控件"], ["mc_panel", "mc_button", "mc_slot", "lite_stone_button", "lite_value_slot", "lite_inset_bar", "mc_slider", "mc_scroll"])
        self.assertFalse(any("浅灰模组" in title for title in groups))
        self.assertEqual(len(MOD.LIBRARY_ITEMS_BY_ID), 25)
        self.assertEqual({item[0] for item in C.SHAPE_CHOICES}, {"rect", "ellipse", "triangle", "diamond", "pentagon", "hexagon", "octagon", "star", "heart", "arrow", "plus", "message"})
        self.assertEqual(MOD.blank_library_text(copy.deepcopy([base]))[0]["props"]["showLabel"], False)


class RenderV160Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def test_all_shapes_render_and_export_vectors(self):
        for shape in C.SHAPE_KEYS:
            with self.subTest(shape=shape):
                node = C.create_node("shape", {"frame": {"x": 40, "y": 40, "width": 180, "height": 140}, "props": {"shape": shape}})
                node["style"].update({"fill": "#ffcc00", "fill2": "", "shadow": False})
                doc = make_doc(node)
                img = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
                self.assertGreater(img.pixelColor(130, 110).alpha(), 0)
                self.assertEqual(img.pixelColor(41, 41).alpha(), 255 if shape == "rect" else 0)
                svg = DocumentRenderer.export_svg(doc)
                root = ET.fromstring(svg)
                self.assertTrue(root.findall(".//{http://www.w3.org/2000/svg}path"))
                self.assertIn('fill="#ffcc00"', svg)

    def test_image_vector_masks_clip_all_shapes(self):
        for shape in C.SHAPE_KEYS:
            with self.subTest(shape=shape):
                node = C.create_node("image", {"frame": {"x": 40, "y": 40, "width": 180, "height": 140}, "props": {"shape": shape}})
                node["style"].update({"fill": "#ffcc00", "borderWidth": 0})
                img = DocumentRenderer.render_to_image(make_doc(node), 1.0, background=False, pixel=True)
                self.assertEqual(img.pixelColor(41, 41).alpha(), 255 if shape == "rect" else 0)
                self.assertGreater(img.pixelColor(130, 110).alpha(), 0)
                self.assertIn("clipPath", DocumentRenderer.export_svg(make_doc(node)))

    def test_rotated_node_render_export_and_hit_geometry(self):
        node = C.create_node("panel", {"frame": {"x": 200, "y": 150, "width": 300, "height": 100}, "rotation": 30, "style": {"fill": "#ffcc00", "fill2": "", "shadow": False, "opacity": 100}})
        flat = copy.deepcopy(node)
        flat["rotation"] = 0
        rotated = DocumentRenderer.render_to_image(make_doc(node), 1.0, background=False)
        plain = DocumentRenderer.render_to_image(make_doc(flat), 1.0, background=False)
        self.assertNotEqual(bytes(rotated.constBits()), bytes(plain.constBits()))
        self.assertGreater(rotated.pixelColor(301, 218).alpha(), 0)
        svg = DocumentRenderer.export_svg(make_doc(node))
        self.assertIn("rotate(30.000", svg)

    def test_slider_and_minecraft_bevel_pixels(self):
        base = MOD.build_item("base_slider")[0]
        base["frame"].update({"x": 20, "y": 20, "width": 280, "height": 34})
        base["props"].update({"showLabel": False, "showValue": False})
        low = copy.deepcopy(base)
        low["props"]["value"] = 0
        high = copy.deepcopy(base)
        high["props"]["value"] = 100
        img_low = DocumentRenderer.render_to_image(make_doc(low), 1.0, background=False)
        img_high = DocumentRenderer.render_to_image(make_doc(high), 1.0, background=False)
        self.assertNotEqual(img_low.pixelColor(150, 37).name(), img_high.pixelColor(150, 37).name())
        svg = DocumentRenderer.export_svg(make_doc(high))
        ET.fromstring(svg)
        self.assertIn("<linearGradient", svg)
        self.assertIn('fill="#a7ead6"', svg)
        for item_id in ("base_slider", "mc_slider"):
            with self.subTest(label_above_track=item_id):
                node = MOD.build_item(item_id)[0]
                root = ET.fromstring(DocumentRenderer.export_svg(make_doc(node)))
                ns = "{http://www.w3.org/2000/svg}"
                group = root.find(f".//{ns}g[@data-node-id='{node['id']}']")
                text = group.find(f".//{ns}text")
                track = group.find(f"{ns}path")
                m = re.match(r"M([\d.]+),([\d.]+)", track.attrib["d"])
                self.assertIsNotNone(m)
                self.assertLess(float(text.attrib["y"]), float(m.group(2)))
        raised = ("mc_panel", "mc_button", "lite_stone_button")
        for item_id in raised:
            with self.subTest(item=item_id):
                node = MOD.build_item(item_id)[0]
                node["frame"].update({"x": 100, "y": 100})
                w, h = node["frame"]["width"], node["frame"]["height"]
                img = DocumentRenderer.render_to_image(make_doc(node), 1.0, background=False, pixel=True)
                color = lambda x, y: img.pixelColor(x, y).name()
                border = int(node["style"]["borderWidth"])
                top = [color(115, 100 + y) for y in range(border + 3)]
                left = [color(100 + x, 100 + h // 4) for x in range(border + 3)]
                bottom = [color(115, 100 + h - 1 - y) for y in range(border + 3)]
                right = [color(100 + w - 1 - y, 100 + h // 4) for y in range(border + 3)]
                border_color = node["style"]["border"]
                self.assertEqual(top[:border], [border_color] * border, item_id + " top border")
                self.assertEqual(left[:border], [border_color] * border, item_id + " left border")
                self.assertEqual(bottom[:border], [border_color] * border, item_id + " bottom border")
                self.assertEqual(right[:border], [border_color] * border, item_id + " right border")
                self.assertEqual(top[border:border + 2], ["#ffffff", "#ffffff"], item_id + " top")
                self.assertEqual(left[border:border + 2], ["#ffffff", "#ffffff"], item_id + " left")
                self.assertEqual(bottom[border:border + 2], ["#555555", "#555555"], item_id + " bottom")
                self.assertEqual(right[border:border + 2], ["#555555", "#555555"], item_id + " right")
                self.assertTrue(all(c not in ("#ffffff", "#000000") for c in (top[border + 2], left[border + 2], bottom[border + 2], right[border + 2])), item_id + " bands must be exactly 2px")
        for item_id, fill in (("mc_slot", "#8b8b8b"), ("lite_inset_bar", "#3b3b3b")):
            with self.subTest(item=item_id):
                node = MOD.build_item(item_id)[0]
                node["frame"].update({"x": 100, "y": 100})
                w, h = node["frame"]["width"], node["frame"]["height"]
                img = DocumentRenderer.render_to_image(make_doc(node), 1.0, background=False, pixel=True)
                color = lambda x, y: img.pixelColor(x, y).name()
                self.assertEqual((color(115, 100), color(115, 101), color(115, 102)), ("#373737", "#373737", fill), item_id + " top")
                self.assertEqual((color(100, 110), color(101, 110)), ("#373737", "#373737"), item_id + " left")
                self.assertEqual((color(115, 100 + h - 1), color(115, 100 + h - 2)), ("#ffffff", "#ffffff"), item_id + " bottom")
                self.assertEqual((color(100 + w - 1, 110), color(100 + w - 2, 110)), ("#ffffff", "#ffffff"), item_id + " right")
                self.assertNotEqual(color(115, 100 + h - 3), "#ffffff")
                self.assertNotEqual(color(100 + w - 3, 110), "#ffffff")
        vanilla = MOD.build_item("mc_panel")[0]
        self.assertIn('fill="#ffffff"', DocumentRenderer.export_svg(make_doc(vanilla)))
        self.assertIn('fill="#555555"', DocumentRenderer.export_svg(make_doc(vanilla)))


class GuiV160Tests(unittest.TestCase):
    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v160_")
        self.storage = Storage(str(Path(self._tmp.name) / "用户数据"))
        self.win = MainWindow(self.storage)
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)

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
        return next(b["widget"] for b in self.win.inspector.bindings if b["scope"] == scope and b["path"] == path and (kind is None or b["kind"] == kind))

    def test_topbar_blank_button_grid_and_gallery_default(self):
        self.assertEqual(len(self.win.store.doc["nodes"]), 0)
        self.assertEqual(self.win.save_status_text.text(), "未保存到工程库")
        self.assertFalse(self.win.grid_button.isChecked())
        self.assertTrue(self.win.blank_button.isVisible())
        self.assertGreaterEqual(self.win.blank_button.mapTo(self.win, QPoint(0, 0)).x(), 0)
        self.assertLessEqual(self.win.blank_button.mapTo(self.win, QPoint(self.win.blank_button.width(), 0)).x(), self.win.width())
        docs = [self.storage.load_example(e["file"]) for e in self.storage.list_examples()[:2]]
        self.assertEqual(docs[0]["meta"]["name"], "原版灰 · 工作台与背包")
        self.assertTrue(any(n["style"].get("fill") == "#c6c6c6" for n in docs[0]["nodes"]))
        self.win._replace_document(docs[0], project_id=None, dirty=False, save_status="example")
        self.pump(3)
        self.win.blank_button.click()
        self.pump(4)
        self.assertEqual(len(self.win.store.doc["nodes"]), 0)
        self.assertEqual(self.win.store.save_status, "new")
        self.assertEqual((self.win.store.doc["screen"]["width"], self.win.store.doc["screen"]["height"]), (1920, 1080))
        self.assertEqual(self.storage.list_examples()[0]["title"], "原版灰 · 工作台与背包")

    def test_wheel_zooms_without_ctrl_around_pointer(self):
        canvas = self.win.canvas
        canvas.fit_to_view()
        self.pump(3)
        anchor = QPointF(canvas.width() * 0.56, canvas.height() * 0.48)
        before_zoom = canvas.zoom
        before_doc = canvas.widget_to_doc(anchor)
        for delta in (120, -120):
            event = QWheelEvent(anchor, QPointF(canvas.mapToGlobal(anchor.toPoint())), QPoint(), QPoint(0, delta), Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
            QApplication.sendEvent(canvas, event)
            self.pump(2)
            if delta > 0:
                self.assertAlmostEqual(canvas.zoom, before_zoom * 1.13)
            else:
                self.assertAlmostEqual(canvas.zoom, before_zoom)
            after = canvas.widget_to_doc(anchor)
            self.assertAlmostEqual(after.x(), before_doc.x(), places=2)
            self.assertAlmostEqual(after.y(), before_doc.y(), places=2)

    def test_multiselection_march_animation_only_when_needed(self):
        canvas = self.win.canvas
        doc = M.create_blank_document()
        a = C.create_node("button", {"frame": {"x": 100, "y": 100, "width": 140, "height": 60}})
        b = C.create_node("button", {"frame": {"x": 300, "y": 190, "width": 160, "height": 70}})
        doc["nodes"] = [a, b]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.pump(4)
        self.assertFalse(canvas._march_timer.isActive())
        self.win.store.set_selection([a["id"], b["id"]])
        self.pump(2)
        self.assertEqual(canvas._march_phase, 0)
        self.assertTrue(canvas._march_timer.isActive())
        QTest.qWait(190)
        self.pump(2)
        self.assertGreater(canvas._march_phase, 0)
        region = canvas._march_region()
        self.assertIsNotNone(region)
        bounds = region.boundingRect()
        self.assertLess(bounds.width() * bounds.height(), canvas.width() * canvas.height())
        canvas._march_timer.stop()
        canvas._march_phase = 0
        canvas.update()
        self.pump(2)
        first_image = canvas.grab().toImage()
        first = bytes(first_image.constBits())
        canvas._march_phase = 1
        canvas.update()
        self.pump(2)
        second_image = canvas.grab().toImage()
        second = bytes(second_image.constBits())
        self.assertEqual(first_image.format(), second_image.format())
        self.assertNotEqual(first, second)
        self.win.store.set_selection([a["id"]])
        self.pump(2)
        self.assertFalse(canvas._march_timer.isActive())
        self.assertEqual(canvas._march_phase, 0)
        self.win.store.set_selection([a["id"], b["id"]])
        self.pump(2)
        self.assertTrue(canvas._march_timer.isActive())
        canvas.set_preview_mode(True)
        self.assertFalse(canvas._march_timer.isActive())
        canvas.set_preview_mode(False)
        self.win.store.set_selection([])
        self.pump(2)
        self.assertFalse(canvas._march_timer.isActive())

    def test_inspector_rotation_slider_shapes_and_rotated_hit_targets(self):
        self.win.inspector.set_mode("simple")
        self.win.add_library_item("base_slider")
        self.pump(4)
        node = self.win.store.selected_nodes()[0]
        self.assertEqual(node["type"], "slider")
        value = self.binding("node", "props.value", "slider")
        self.assertEqual(value.value(), 50)
        value.setValue(80)
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["value"], 80)
        rotation = self.binding("node", "rotation", "unit")
        rotation.spin.setValue(45)
        self.pump(2)
        rotation.spin.editingFinished.emit()
        changed = self.win.store.node(node["id"])
        self.assertEqual(changed["rotation"], 45)
        center = changed["frame"]
        cx = center["x"] + center["width"] / 2
        cy = center["y"] + center["height"] / 2
        canvas = self.win.canvas
        to_widget = lambda x, y: QPointF(canvas.origin.x() + x * canvas.zoom, canvas.origin.y() + y * canvas.zoom)
        self.assertEqual(canvas._hit_node(to_widget(cx, cy)), changed["id"])
        rad = 45 * math.pi / 180
        reach = center["width"] / 2 - 1
        self.assertEqual(canvas._hit_node(to_widget(cx + reach * math.cos(rad), cy + reach * math.sin(rad))), changed["id"])
        self.assertIsNone(canvas._hit_node(to_widget(center["x"] + 1, center["y"] + 1)))
        ax = center["width"] / 2 * math.cos(rad)
        ay = center["width"] / 2 * math.sin(rad)
        handle = canvas._handle_centers(changed)["e"]
        expected = to_widget(cx + ax, cy + ay)
        self.assertAlmostEqual(handle.x(), expected.x(), places=2)
        self.assertAlmostEqual(handle.y(), expected.y(), places=2)
        self.win.inspector.set_mode("full")
        self.pump(4)
        self.assertTrue(self.binding("node", "style.knob", "color").hex_edit.text().lower().startswith("#a7ead6"))
        self.assertIsNotNone(self.binding("node", "style.track", "color"))
        self.assertIsNotNone(self.binding("node", "props.label", "line"))
        doc = M.create_blank_document()
        shape = C.create_node("shape", {"props": {"shape": "triangle"}})
        image = C.create_node("image")
        doc["nodes"] = [shape, image]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.inspector.set_mode("simple")
        self.pump(4)
        for node_type, target in (("shape", "heart"), ("image", "star")):
            current = next(n for n in self.win.store.doc["nodes"] if n["type"] == node_type)
            self.win.store.set_selection([current["id"]])
            self.pump(3)
            combo = self.binding("node", "props.shape", "select")
            self.assertEqual(combo.count(), len(C.SHAPE_CHOICES))
            self.assertGreaterEqual(combo.findData(target), 0)
            combo.setCurrentIndex(combo.findData(target))
            self.pump(2)
            self.assertEqual(self.win.store.node(current["id"])["props"]["shape"], target)
        self.assertEqual(self.win.canvas._hit_node(to_widget(changed["frame"]["x"], changed["frame"]["y"])), None)


if __name__ == "__main__":
    unittest.main()
