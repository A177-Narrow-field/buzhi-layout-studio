from __future__ import annotations

import copy
import math
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QComboBox

from app import catalog as C
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer, rounded_or_cut_path
from app.storage import Storage


class DefaultsV161Tests(unittest.TestCase):
    def test_blank_document_and_screen_preset_use_full_hd(self):
        doc = M.create_blank_document()
        self.assertEqual((doc["screen"]["width"], doc["screen"]["height"]), (1920, 1080))
        self.assertEqual(doc["screen"]["name"], "16:9 · 全高清桌面")
        self.assertEqual(C.SCREEN_PRESETS[0]["id"], "hd")
        self.assertEqual((C.SCREEN_PRESETS[0]["width"], C.SCREEN_PRESETS[0]["height"]), (1920, 1080))
        self.assertIn("推荐", C.SCREEN_PRESETS[0]["tag"])
        self.assertEqual((C.create_screen()["width"], C.create_screen()["height"]), (1920, 1080))
        self.assertEqual((C.create_screen(960, 540)["width"], C.create_screen(960, 540)["height"]), (960, 540))

    def test_corner_radius_can_reach_and_exceed_the_geometric_extreme(self):
        node = C.create_node("panel")
        node["style"]["radius"] = 750
        self.assertEqual(M.normalise_node(copy.deepcopy(node))["style"]["radius"], 750)
        node["style"]["radius"] = 99999999
        self.assertEqual(M.normalise_node(copy.deepcopy(node))["style"]["radius"], 1000000)
        rect = QRectF(0, 0, 1600, 1000)
        for mode in ("round", "cut"):
            with self.subTest(mode=mode):
                old_cap = rounded_or_cut_path(rect, mode, 400)
                extreme = rounded_or_cut_path(rect, mode, 500)
                beyond = rounded_or_cut_path(rect, mode, 1000000)
                self.assertNotEqual(old_cap, extreme)
                self.assertEqual(extreme, beyond)

    def test_both_builtin_sliders_default_to_depth_with_black_outlines(self):
        for item_id in ("base_slider", "mc_slider"):
            with self.subTest(item=item_id):
                style = MOD.build_item(item_id)[0]["style"]
                self.assertTrue(style["bevel"])
                self.assertEqual(style["bevelStyle"], "recessed")
                self.assertEqual((style["border"], style["borderWidth"]), ("#000000", 1))
        for item_id in ("mc_panel", "mc_button", "mc_slot", "lite_stone_button", "lite_value_slot", "lite_inset_bar", "mc_slider"):
            with self.subTest(item=item_id):
                style = MOD.build_item(item_id)[0]["style"]
                self.assertTrue(style["bevel"])
                self.assertIn(style["bevelStyle"], ("raised", "recessed"))


class PixelsV161Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def render(self, item_id, *, pixel=False):
        node = MOD.build_item(item_id)[0]
        node["frame"].update({"x": 100, "y": 100})
        if item_id in ("base_slider", "mc_slider"):
            node["props"].update({"showLabel": False, "showValue": False})
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)
        return node, doc, image

    def test_every_minecraft_control_has_border_then_full_two_pixel_bands(self):
        expected = {
            "mc_panel": ("raised", 1, "#000000"), "mc_button": ("raised", 1, "#000000"),
            "mc_slot": ("recessed", 0, "#00000000"), "lite_stone_button": ("raised", 2, "#000000"),
            "lite_value_slot": ("recessed", 3, "#a0a0a0"), "lite_inset_bar": ("recessed", 0, "#00000000"),
        }
        for item_id, (mode, border, border_color) in expected.items():
            for pixel in (False, True):
                with self.subTest(item=item_id, pixel=pixel):
                    node, _doc, image = self.render(item_id, pixel=pixel)
                    self.assertEqual((node["style"]["bevel"], node["style"]["bevelStyle"]), (True, mode))
                    self.assertEqual((node["style"]["borderWidth"], node["style"]["border"]), (border, border_color))
                    w, h = node["frame"]["width"], node["frame"]["height"]
                    color = lambda x, y: image.pixelColor(x, y).name()
                    light, dark = ("#ffffff", "#555555") if mode == "raised" else ("#373737", "#ffffff")
                    sides = {
                        "top": ([color(115, 100 + i) for i in range(border + 3)], light),
                        "left": ([color(100 + i, 100 + h // 4) for i in range(border + 3)], light),
                        "bottom": ([color(115, 100 + h - 1 - i) for i in range(border + 3)], dark),
                        "right": ([color(100 + w - 1 - i, 100 + h // 4) for i in range(border + 3)], dark),
                    }
                    for side, (pixels, band) in sides.items():
                        if border:
                            self.assertEqual(pixels[:border], [border_color] * border, item_id + " " + side + " outline")
                        self.assertEqual(pixels[border:border + 2], [band, band], item_id + " " + side + " band")
                        self.assertNotEqual(pixels[border + 2], band, item_id + " " + side + " band thicker than 2px")
                        if border:
                            self.assertNotEqual(pixels[border + 2], border_color, item_id + " " + side + " outline thicker than borderWidth")
                    svg = DocumentRenderer.export_svg(self.render(item_id)[1])
                    self.assertIn('shape-rendering="crispEdges"', svg)
                    self.assertIn(f'fill="{band}"', svg)
                    if border:
                        self.assertGreaterEqual(svg.count(f'fill="{border_color}"'), 4)

    def test_slider_track_is_recessed_and_knob_is_raised_with_black_outline(self):
        for item_id in ("base_slider", "mc_slider"):
            for pixel in (False, True):
                with self.subTest(item=item_id, pixel=pixel):
                    node, doc, image = self.render(item_id, pixel=pixel)
                    w, h = node["frame"]["width"], node["frame"]["height"]
                    color = lambda x, y: image.pixelColor(x, y).name()
                    top = [color(100 + w - 10, 100 + i) for i in range(5)]
                    bottom = [color(100 + w - 10, 100 + h - 1 - i) for i in range(5)]
                    self.assertEqual(top[:3], ["#000000", "#373737", "#373737"], item_id + " recessed top")
                    self.assertEqual(bottom[:3], ["#000000", "#ffffff", "#ffffff"], item_id + " recessed bottom")
                    self.assertNotIn(top[3], ("#000000", "#373737"))
                    self.assertNotIn(bottom[3], ("#000000", "#ffffff"))
                    knob_w = 12 if item_id == "mc_slider" else max(10.0, min(22.0, h * 0.66))
                    knob_x = int(round(100 + (w - knob_w) * node["props"]["value"] / 100.0 + knob_w / 2))
                    knob_top = [color(knob_x, 100 + i) for i in range(4)]
                    knob_bottom = [color(knob_x, 100 + h - 1 - i) for i in range(4)]
                    self.assertEqual(knob_top[:3], ["#000000", "#ffffff", "#ffffff"], item_id + " raised knob top")
                    self.assertEqual(knob_bottom[:3], ["#000000", "#555555", "#555555"], item_id + " raised knob bottom")
                    self.assertEqual(knob_top[3], node["style"]["knob"])
                    self.assertEqual(knob_bottom[3], node["style"]["knob"])
                    left = [color(100 + i, 100 + h // 2) for i in range(3)]
                    right = [color(100 + w - 1 - i, 100 + h // 4) for i in range(3)]
                    self.assertEqual(left, ["#000000", "#373737", "#373737"])
                    self.assertEqual(right, ["#000000", "#ffffff", "#ffffff"])
                    svg = DocumentRenderer.export_svg(doc)
                    for fill in ("#000000", "#373737", "#ffffff", "#555555", node["style"]["knob"]):
                        self.assertIn(f'fill="{fill}"', svg)
                    self.assertGreaterEqual(svg.count('shape-rendering="crispEdges"'), 2)

    def test_light_mod_example_value_slot_uses_the_same_depth_language(self):
        with tempfile.TemporaryDirectory(prefix="buzhi_test_v161_example_") as folder:
            storage = Storage(str(Path(folder) / "用户数据"))
            example = next(storage.load_example(e["file"]) for e in storage.list_examples() if "浅灰模组" in e["title"])
        slot = next(n for n in example["nodes"] if "数值槽" in n["name"] and "当前页签" in n["name"])
        self.assertEqual((slot["style"]["bevel"], slot["style"]["bevelStyle"]), (True, "recessed"))
        image = DocumentRenderer.render_to_image(example, 1.0, background=False, pixel=True)
        x, y = round(slot["frame"]["x"]), round(slot["frame"]["y"])
        self.assertEqual([image.pixelColor(x + 60, y + i).name() for i in range(5)],
                         ["#a0a0a0", "#a0a0a0", "#a0a0a0", "#373737", "#373737"])


class GuiV161Tests(unittest.TestCase):
    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v161_")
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

    def load_one(self, item_id, mode="full"):
        node = MOD.build_item(item_id)[0]
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([node["id"]])
        self.win.inspector.set_mode(mode)
        QTest.qWait(80)
        self.pump(4)
        return self.win.store.node(node["id"])

    def send_wheel(self, target, delta):
        point = QPoint(max(1, target.width() // 2), max(1, target.height() // 2))
        event = QWheelEvent(QPointF(point), QPointF(target.mapToGlobal(point)), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(target, event)
        self.pump(2)

    def test_inspector_wheel_scrolls_without_changing_slider_spin_or_combo_values(self):
        node = self.load_one("base_slider")
        bar = self.win.inspector.scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        cases = [("props.value", None, QPoint(0, -120)), ("style.opacity", None, QPoint(0, -120)),
                 ("rotation", "spin", QPoint(0, -120)), ("rotation", "edit", QPoint(0, -120)),
                 ("style.borderWidth", "spin", QPoint(0, -120)), ("props.fontFamily", None, QPoint(0, -120))]
        before_history = len(self.win.store.past)
        for path, part, delta in cases:
            with self.subTest(field=path, part=part):
                widget = self.binding("node", path)
                target = widget
                if isinstance(getattr(widget, "spin", None), QAbstractSpinBox):
                    target = widget.spin
                if part == "edit":
                    target = target.lineEdit()
                snapshot = copy.deepcopy(self.win.store.node(node["id"]))
                bar.setValue(0)
                self.send_wheel(target, delta.y())
                self.assertGreater(bar.value(), 0, path + " wheel was swallowed")
                self.assertEqual(self.win.store.node(node["id"]), snapshot, path + " value changed by wheel")
        self.assertEqual(len(self.win.store.past), before_history)
        value = self.binding("node", "props.value", "slider")
        value.setValue(72)
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["value"], 72)
        rotation = self.binding("node", "rotation", "unit")
        rotation.spin.setValue(35)
        rotation.spin.editingFinished.emit()
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["rotation"], 35)
        combo = self.binding("node", "props.fontFamily")
        self.assertIsInstance(combo, QComboBox)
        combo.setCurrentIndex(combo.findData("serif"))
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["fontFamily"], "serif")

    def test_inspector_related_fields_are_contiguous_and_geometry_owns_padding(self):
        expected = {
            "base_slider": ["props.label", "props.value", "props.suffix", "props.labelSize", "props.fontFamily", "props.fontWeight", "props.labelColor", "props.showLabel", "props.showValue"],
            "base_button": ["props.label", "props.icon", "props.hotkey", "props.fontFamily", "props.fontWeight", "props.fontSize", "props.letterSpacing", "props.align", "props.textColor", "props.action", "props.tooltip"],
            "base_label": ["props.text", "props.fontFamily", "props.fontWeight", "props.fontSize", "props.lineHeight", "props.letterSpacing", "props.italic", "props.align", "props.valign", "props.color"],
            "mc_panel": ["props.title", "props.subtitle", "props.icon", "props.fontFamily", "props.fontWeight", "props.titleSize", "props.subtitleSize", "props.align", "props.titleColor", "props.subtitleColor", "props.showHeader", "props.divider", "props.dividerColor"],
        }
        styles = {
            "base_slider": ["style.track", "style.knob", "style.fill", "style.fill2", "style.gradientAngle", "style.border", "style.borderWidth", "style.corner", "style.radius", "style.bevel", "style.bevelStyle", "style.opacity"],
            "mc_panel": ["style.fill", "style.fill2", "style.gradientAngle", "style.border", "style.borderWidth", "style.corner", "style.radius", "style.bevel", "style.bevelStyle", "style.shadow", "style.opacity"],
        }
        for item_id, props_order in expected.items():
            with self.subTest(item=item_id):
                self.load_one(item_id)
                paths = [b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"]
                self.assertEqual(paths[:len(props_order)], props_order)
                if item_id in styles:
                    style_order = styles[item_id]
                    self.assertEqual(paths[len(props_order):len(props_order) + len(style_order)], style_order)
                if item_id == "mc_panel":
                    rotation = paths.index("rotation")
                    self.assertEqual(paths[rotation:rotation + 3], ["rotation", "style.padding", "lockAspect"])

    def test_inspector_radius_control_reaches_beyond_old_four_hundred_cap(self):
        node = self.load_one("mc_panel")
        radius = self.binding("node", "style.radius")
        self.assertGreaterEqual(radius.spin.maximum(), 1000000)
        radius.spin.setValue(750)
        radius.spin.editingFinished.emit()
        self.pump(3)
        self.assertEqual(self.win.store.node(node["id"])["style"]["radius"], 750)
        self.win.store.node(node["id"])["style"]["corner"] = "round"
        self.win.store.node(node["id"])["frame"].update({"width": 1600, "height": 1000})
        svg = DocumentRenderer.export_svg(self.win.store.doc)
        self.assertIn('d="M500.00,0.00', svg)

    def test_multiselect_flows_on_each_own_edge_and_not_the_union(self):
        canvas = self.win.canvas
        doc = M.create_blank_document()
        a = C.create_node("button", {"frame": {"x": 300, "y": 250, "width": 240, "height": 120}})
        b = C.create_node("panel", {"frame": {"x": 1100, "y": 630, "width": 280, "height": 150}, "rotation": -17,
                                    "style": {"fill": "#4b3e6a", "fill2": ""}, "props": {"title": "旋转卡片"}})
        doc["nodes"] = [a, b]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.pump(4)
        self.assertFalse(canvas._march_timer.isActive())
        self.win.store.set_selection([a["id"], b["id"]])
        self.pump(3)
        self.assertTrue(canvas._march_timer.isActive())
        region = canvas._march_region()
        aw, bw = canvas.frame_to_widget(a["frame"]), canvas.frame_to_widget(b["frame"])
        self.assertTrue(region.contains(QPoint(round(aw.center().x()), round(aw.top()))))
        self.assertTrue(region.contains(QPoint(round(bw.center().x()), round(bw.top()))))
        self.assertFalse(region.contains(aw.center().toPoint()))
        gap = QPoint((round(aw.right()) + round(bw.left())) // 2, (round(aw.center().y()) + round(bw.center().y())) // 2)
        self.assertFalse(region.contains(gap))
        canvas._march_timer.stop()
        canvas._march_phase = 0
        canvas.update()
        self.pump(3)
        first = canvas.grab().toImage()
        canvas._march_phase = 1
        canvas.update()
        self.pump(3)
        second = canvas.grab().toImage()
        self.assertEqual(first.format(), second.format())

        def changed(bounds):
            area = bounds.adjusted(-4, -4, 4, 4).toAlignedRect().intersected(first.rect())
            count = 0
            for y in range(area.top(), area.bottom() + 1):
                for x in range(area.left(), area.right() + 1):
                    if first.pixelColor(x, y) != second.pixelColor(x, y):
                        count += 1
            return count

        self.assertGreater(changed(aw), 0, "first selected module outline did not flow")
        self.assertGreater(changed(bw), 0, "rotated selected module outline did not flow")
        self.assertEqual(first.pixelColor(gap), second.pixelColor(gap))
        self.assertEqual(first.pixelColor(aw.center().toPoint()), second.pixelColor(aw.center().toPoint()))
        for x, y in ((gap.x(), round(aw.top())), (gap.x(), round(aw.bottom())), (round((aw.right() + bw.left()) / 2), round(aw.top()))):
            self.assertNotEqual(first.pixelColor(x, y).name(), "#ffd166")
        self.win.store.set_selection([a["id"]])
        self.pump(3)
        self.assertFalse(canvas._march_timer.isActive())

    def test_canvas_ratio_badge_sits_inside_frame_and_is_editor_only(self):
        canvas = self.win.canvas
        screen = canvas.store.doc["screen"]
        self.assertEqual((screen["width"], screen["height"]), (1920, 1080))
        self.assertEqual(canvas._aspect_ratio_text(screen), "16:9")
        self.assertEqual(canvas._aspect_ratio_text({"width": 1080, "height": 1920}), "9:16")
        self.assertEqual(canvas._aspect_ratio_text({"width": 720, "height": 720}), "1:1")
        self.assertEqual(canvas._aspect_ratio_text({"width": 1000, "height": 777}), "1000:777")
        frame = canvas._canvas_rect()
        badge, text = canvas._ratio_badge(frame)
        self.assertTrue(frame.contains(badge))
        self.assertTrue(QRectF(canvas.rect()).contains(badge))
        self.assertIn("画布比例", text)
        self.assertIn("16:9", text)
        self.assertIn("1920 × 1080 px", text)
        self.assertGreater(badge.width(), 180)
        self.assertGreaterEqual(badge.height(), 28)
        self.pump(3)
        editor = canvas.grab().toImage()
        canvas.preview = True
        canvas.update()
        self.pump(3)
        preview = canvas.grab().toImage()
        canvas.preview = False
        canvas.update()
        self.pump(3)
        area = badge.toAlignedRect().intersected(editor.rect())
        changed = sum(editor.pixelColor(x, y) != preview.pixelColor(x, y)
                      for y in range(area.top(), area.bottom() + 1)
                      for x in range(area.left(), area.right() + 1))
        self.assertGreater(changed, 200)
        self.assertNotIn("画布比例", DocumentRenderer.export_svg(self.win.store.doc))

    def rotation_start(self, direction, gap=8.0):
        canvas = self.win.canvas
        node = self.win.store.selected_nodes()[0]
        center = canvas.frame_to_widget(node["frame"]).center()
        corner = canvas._handle_centers(node)[direction]
        dx, dy = corner.x() - center.x(), corner.y() - center.y()
        length = math.hypot(dx, dy)
        return center, corner, QPointF(corner.x() + dx / length * gap, corner.y() + dy / length * gap)

    def rotate_point(self, center, start, degrees):
        rad = math.radians(degrees)
        dx, dy = start.x() - center.x(), start.y() - center.y()
        return QPoint(round(center.x() + dx * math.cos(rad) - dy * math.sin(rad)),
                      round(center.y() + dx * math.sin(rad) + dy * math.cos(rad)))

    def test_four_corner_outside_zones_support_photoshop_style_rotation(self):
        node = self.load_one("mc_panel")
        canvas = self.win.canvas
        before_frame = copy.deepcopy(node["frame"])
        for direction in ("nw", "ne", "se", "sw"):
            center, handle, start = self.rotation_start(direction)
            self.assertIsNone(canvas._rotate_handle_at(handle))
            self.assertEqual(canvas._rotate_handle_at(start), direction)
        self.assertIsNone(canvas._rotate_handle_at(canvas.frame_to_widget(node["frame"]).center()))
        direction = "se"
        center, _handle, start = self.rotation_start(direction)
        canvas._update_hover_cursor(start)
        self.assertEqual(canvas._hover_rotate_name, direction)
        self.assertEqual(canvas.cursor().shape(), Qt.CursorShape.BitmapCursor)
        target = self.rotate_point(center, start, 40)
        press = QPoint(round(start.x()), round(start.y()))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, press)
        self.pump(1)
        self.assertEqual(canvas.drag["mode"], "rotate")
        QTest.mouseMove(canvas, target)
        self.pump(2)
        self.assertAlmostEqual(self.win.store.node(node["id"])["rotation"], 40, delta=1.5)
        self.assertEqual(self.win.store.node(node["id"])["frame"], before_frame)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, target)
        self.pump(3)
        self.assertIsNone(canvas.drag)
        self.assertEqual(self.win.store.past[-1]["label"], "旋转模块")
        self.win.store.undo()
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"]).get("rotation", 0), 0)

    def test_rotated_corners_and_shift_snap_and_locked_guard(self):
        node = self.load_one("base_button")
        canvas = self.win.canvas
        self.win.store.mutate(lambda doc: M.get_node(doc, node["id"]).__setitem__("rotation", 28), "设置旋转角度", reason="property")
        self.pump(3)
        for direction in ("nw", "ne", "se", "sw"):
            _center, _handle, start = self.rotation_start(direction)
            self.assertEqual(canvas._rotate_handle_at(start), direction)
        center, _handle, start = self.rotation_start("ne")
        press = QPoint(round(start.x()), round(start.y()))
        target = self.rotate_point(center, start, 26)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, press)
        QTest.mouseMove(canvas, target)
        self.pump(3)
        self.assertEqual(canvas.drag["mode"], "rotate")
        canvas._drag_rotate(QPointF(target), Qt.KeyboardModifier.ShiftModifier)
        self.pump(3)
        rotated = self.win.store.node(node["id"])["rotation"]
        self.assertAlmostEqual(rotated % 15, 0, places=5)
        self.assertNotAlmostEqual(rotated, 28, delta=1)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, target)
        self.pump(3)
        self.assertIsNone(canvas.drag)
        current = self.win.store.node(node["id"])
        self.win.store.mutate(lambda doc: current.__setitem__("locked", True), "锁定模块", reason="property")
        self.pump(3)
        for direction in ("nw", "ne", "se", "sw"):
            _center, _handle, start = self.rotation_start(direction)
            self.assertIsNone(canvas._rotate_handle_at(start))


if __name__ == "__main__":
    unittest.main()
