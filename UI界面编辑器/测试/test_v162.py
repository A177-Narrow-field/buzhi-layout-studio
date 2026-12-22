from __future__ import annotations

import copy
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLabel, QMenu, QPushButton

from app import catalog as C
from app import dialogs as DLG
from app import library as LIB
from app import main_window as MW
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class StorageV162Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v162_storage_")
        self.storage = Storage(str(Path(self._tmp.name) / "用户数据"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_template_rename_persists_only_name_and_handles_missing_blank_and_long_names(self):
        nodes_a = MOD.build_item("base_button")
        nodes_b = MOD.build_item("module_status")
        a = self.storage.add_template("原来的名字", nodes_a)
        b = self.storage.add_template("另一个模板", nodes_b)
        before_nodes = copy.deepcopy(self.storage.load_templates())
        renamed = self.storage.rename_template(a["id"], "  新的模板名字  ")
        self.assertEqual(renamed["name"], "新的模板名字")
        self.assertEqual(renamed["id"], a["id"])
        self.assertEqual(renamed["createdAt"], a["createdAt"])
        loaded = self.storage.load_templates()
        self.assertEqual([t["name"] for t in loaded], [b["name"], "新的模板名字"])
        self.assertEqual(loaded[1]["nodes"], before_nodes[1]["nodes"])
        self.assertEqual(loaded[0]["nodes"], before_nodes[0]["nodes"])
        self.assertEqual(loaded[0]["id"], b["id"])
        self.assertIsNone(self.storage.rename_template("t_missing", "不会创建"))
        self.assertEqual(self.storage.rename_template(a["id"], "   ")["name"], "未命名组合")
        long_name = "很长" * 50
        self.assertEqual(len(self.storage.rename_template(a["id"], long_name)["name"]), 60)
        self.assertEqual(self.storage.load_templates()[1]["name"], "很长" * 30)


class GuiV162Tests(unittest.TestCase):
    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v162_")
        self.storage = Storage(str(Path(self._tmp.name) / "用户数据"))
        self.win = MainWindow(self.storage)
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(6)
        QTest.qWait(80)
        self.pump(2)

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

    def wait_search(self):
        QTest.qWait(130)
        self.pump(3)

    def binding(self, scope, path, kind=None):
        return next(b["widget"] for b in self.win.inspector.bindings
                    if b["scope"] == scope and b["path"] == path and (kind is None or b["kind"] == kind))

    def load_one(self, item_id, mode="full"):
        node = MOD.build_item(item_id)[0]
        doc = M.create_blank_document()
        doc["nodes"] = [node]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([node["id"]])
        self.win.inspector.set_mode(mode)
        QTest.qWait(90)
        self.pump(4)
        return self.win.store.node(node["id"])

    def send_wheel(self, target, delta):
        point = QPoint(max(1, target.width() // 2), max(1, target.height() // 2))
        event = QWheelEvent(QPointF(point), QPointF(target.mapToGlobal(point)), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(target, event)
        self.pump(2)

    def test_screen_dialog_ratio_glyphs_show_number_inside_real_aspect_frame(self):
        dialog = DLG.ScreenDialog(self.win, 1920, 1080)
        dialog.show()
        QTest.qWait(160)
        self.pump(3)
        try:
            buttons = [button for button in dialog.findChildren(QPushButton) if button.objectName() == "presetCard"]
            self.assertEqual(len(buttons), len(C.SCREEN_PRESETS))
            self.assertEqual(len(buttons), 15)
            ratios = {button.property("presetRatio") for button in buttons}
            for wanted in ("4:3", "2.35:1", "2:1", "1.85:1", "9:16", "3:4", "1:1", "1:2", "16:9"):
                self.assertIn(wanted, ratios)
            for button in buttons:
                preset = next(p for p in C.SCREEN_PRESETS if p["ratio"] == button.property("presetRatio"))
                glyph = next(label for label in button.findChildren(QLabel) if label.objectName() == "presetRatioGlyph")
                with self.subTest(ratio=preset["ratio"], preset=preset["id"]):
                    self.assertEqual(glyph.text(), preset["ratio"])
                    self.assertTrue(glyph.isVisible())
                    self.assertEqual(glyph.alignment() & Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignHCenter)
                    self.assertLessEqual(glyph.width(), 96)
                    self.assertLessEqual(glyph.height(), 60)
                    self.assertGreaterEqual(glyph.height(), 24)
                    expected = preset["width"] / preset["height"]
                    actual = glyph.width() / glyph.height()
                    self.assertLess(abs(actual / expected - 1.0), 0.04)
                    self.assertTrue(button.rect().contains(glyph.geometry()))
                    image = glyph.grab().toImage()
                    bright = sum(1 for y in range(3, image.height() - 3) for x in range(2, image.width() - 2)
                                 if image.pixelColor(x, y).red() + image.pixelColor(x, y).green() + image.pixelColor(x, y).blue() > 420)
                    self.assertGreater(bright, 8, f'{preset["ratio"]} 的示意框里没有可读数字')
                    border = image.pixelColor(glyph.width() // 2, 0)
                    inner = image.pixelColor(glyph.width() // 2, 3)
                    self.assertNotEqual(border.rgb(), inner.rgb())
            self.assertEqual((C.SCREEN_PRESETS[0]["width"], C.SCREEN_PRESETS[0]["height"]), (1920, 1080))
            self.assertEqual(C.ratio_label(1880, 800), "2.35:1")
            self.assertEqual(C.ratio_label(1480, 800), "1.85:1")
            self.assertEqual(C.ratio_label(900, 1200), "3:4")
            self.assertEqual(C.ratio_label(720, 1440), "1:2")
        finally:
            dialog.close()
            self.pump(2)

    def test_canvas_has_no_inner_ratio_badge_and_outside_ratio_indicators_remain(self):
        canvas = self.win.canvas
        self.assertFalse(hasattr(canvas, "_paint_canvas_ratio"))
        self.assertFalse(hasattr(canvas, "_ratio_badge"))
        self.assertFalse(hasattr(canvas, "_aspect_ratio_text"))
        self.assertIn("16:9", self.win.ratio_button.text())
        self.assertIn("1920 × 1080", self.win.ratio_button.text())
        self.assertIn("16:9", self.win.inspector.header_badge.text())
        self.assertIn("1920×1080", self.win.inspector.header_badge.text())
        self.assertEqual(canvas.grab().toImage().pixelColor(0, 0).alpha(), 255)

    def test_focused_slider_spin_and_combo_wheel_change_their_own_values_not_panel_scroll(self):
        node = self.load_one("base_slider")
        bar = self.win.inspector.scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 100)
        slider = self.binding("node", "props.value", "slider")
        before = self.win.store.node(node["id"])["props"]["value"]
        bar.setValue(min(300, bar.maximum()))
        self.send_wheel(slider, -120)
        self.assertEqual(self.win.store.node(node["id"])["props"]["value"], before)
        self.assertGreater(bar.value(), 300)
        QTest.mouseClick(slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         QPoint(min(36, slider.width() // 4), slider.height() // 2))
        self.pump(3)
        self.assertTrue(slider.hasFocus())
        after_click = self.win.store.node(node["id"])["props"]["value"]
        bar.setValue(300)
        self.send_wheel(slider, -120)
        moved = self.win.store.node(node["id"])["props"]["value"]
        self.assertLess(moved, after_click)
        self.assertEqual(bar.value(), 300)

        spin = self.binding("node", "rotation", "unit").spin
        line_edit = spin.lineEdit()
        QTest.mouseClick(line_edit, Qt.MouseButton.LeftButton)
        self.pump(3)
        self.assertTrue(line_edit.hasFocus())
        rotation = self.win.store.node(node["id"])["rotation"]
        bar.setValue(300)
        self.send_wheel(line_edit, 360)
        self.assertGreater(self.win.store.node(node["id"])["rotation"], rotation)
        self.assertEqual(bar.value(), 300)

        combo = self.binding("node", "props.fontFamily", "select")
        combo.setCurrentIndex(0)
        self.pump(2)
        combo.setFocus(Qt.FocusReason.MouseFocusReason)
        self.pump(2)
        self.assertTrue(combo.hasFocus())
        index = combo.currentIndex()
        bar.setValue(300)
        self.send_wheel(combo, -120)
        self.assertNotEqual(combo.currentIndex(), index)
        self.assertEqual(self.win.store.node(node["id"])["props"]["fontFamily"], combo.currentData())
        self.assertEqual(bar.value(), 300)

        rotation = self.win.store.node(node["id"])["rotation"]
        bar.setValue(120)
        self.send_wheel(spin, -360)
        self.assertEqual(self.win.store.node(node["id"])["rotation"], rotation)
        self.assertGreater(bar.value(), 120)

    def test_custom_solid_background_menu_color_picker_renders_and_respects_cancel(self):
        self.win.inspector.set_mode("full")
        self.pump(3)
        self.win.add_library_item("base_button")
        self.pump(4)
        self.assertTrue(self.win.store.selection)
        menu = self.win.background_choice_menu()
        self.assertEqual([a.data() for a in menu.actions()], ["solid", "image"])
        self.assertIn("纯色背景", menu.actions()[0].text())
        self.assertIn("图片背景", menu.actions()[1].text())
        choose_solid = lambda menu, *args: next(a for a in menu.actions() if a.data() == "solid")
        with mock.patch.object(self.win, "_exec_background_menu", side_effect=choose_solid), \
                mock.patch.object(MW.QColorDialog, "getColor", return_value=QColor("#1a2b3c")) as picker:
            self.win.background_button.click()
            self.pump(5)
        picker.assert_called_once()
        bg = self.win.store.doc["screen"]["background"]
        self.assertEqual((bg["type"], bg["from"]), ("solid", "#1a2b3c"))
        self.assertEqual(self.win.store.selection, [])
        self.assertEqual(self.win.store.undo_label, "设置自定义纯色背景 #1a2b3c")
        image = DocumentRenderer.render_to_image(self.win.store.doc, 0.25, background=True)
        self.assertEqual(image.pixelColor(20, 20).name(), "#1a2b3c")
        QTest.qWait(100)
        self.pump(4)
        fields = [label.text() for label in self.win.inspector.content.findChildren(QLabel) if label.objectName() == "fieldLabel"]
        self.assertIn("自定义纯色（点色块打开取色器）", fields)
        history = len(self.win.store.past)
        before = copy.deepcopy(self.win.store.doc["screen"]["background"])
        with mock.patch.object(MW.QColorDialog, "getColor", return_value=QColor()):
            self.win.choose_solid_background()
            self.pump(2)
        self.assertEqual(self.win.store.doc["screen"]["background"], before)
        self.assertEqual(len(self.win.store.past), history)

    def test_background_menu_image_choice_still_uses_local_image_picker(self):
        menu = self.win.background_choice_menu()
        choose_image = lambda menu, *args: next(a for a in menu.actions() if a.data() == "image")
        with mock.patch.object(self.win, "_exec_background_menu", side_effect=choose_image), mock.patch.object(self.win, "pick_image") as picker:
            self.win.customize_background()
        picker.assert_called_once_with("background")
        self.assertEqual(self.win.background_button.icon().isNull(), False)

    def test_every_library_card_has_real_rendered_reference_thumbnail_with_mc_styles(self):
        panel = self.win.library_panel
        self.pump(4)
        cards = [b for b in panel.content.findChildren(QPushButton)
                 if getattr(b, "_drag_mime", None) == LIB.LIBRARY_MIME]
        self.assertEqual(len(cards), 23)
        for card in cards:
            item_id = card._drag_payload
            with self.subTest(item=item_id):
                preview = card.findChild(QLabel, "libModulePreview")
                self.assertIsNotNone(preview)
                self.assertEqual(preview.property("moduleId"), item_id)
                self.assertIn("实际样式参考图", preview.accessibleName())
                self.assertTrue(preview.isVisible())
                wide = card.objectName() == "libWideCard"
                expected_preview = LIB.module_preview_pixmap(item_id, 80 if wide else 74, 46 if wide else 38)
                self.assertEqual((preview.pixmap().width(), preview.pixmap().height()),
                                 (expected_preview.width(), expected_preview.height()))
                self.assertFalse(preview.pixmap().isNull())
                self.assertTrue(card.rect().contains(preview.geometry()))
                self.assertEqual(card.findChild(QLabel, "libIconBox"), None)
        self.assertEqual(panel.findChildren(QLabel, "libIconBox"), [])
        for item_id in ("mc_panel", "mc_button", "mc_slot", "lite_stone_button", "lite_value_slot", "lite_inset_bar", "mc_slider"):
            self.assertEqual(next(c for c in cards if c._drag_payload == item_id).objectName(), "libWideCard")
        light = LIB.module_preview_pixmap("mc_panel", 80, 46).toImage()
        tones = {light.pixelColor(x, y).name() for y in range(light.height()) for x in range(light.width())
                 if light.pixelColor(x, y).alpha() > 200}
        self.assertIn("#c6c6c6", tones)
        primary = LIB.module_preview_pixmap("style_primary", 74, 38).toImage()
        self.assertTrue(any(primary.pixelColor(x, y).green() > 140 and primary.pixelColor(x, y).alpha() > 200
                            for y in range(primary.height()) for x in range(primary.width())))

    def test_template_rename_button_persists_through_dialog_and_cancel_blank_are_safe(self):
        record = self.storage.add_template("我的旧模板", MOD.build_item("base_button"))
        self.win.templates = self.storage.load_templates()
        self.win.templates_panel.set_templates(self.win.templates)
        self.win._switch_left_tab(1)
        self.pump(4)
        original_nodes = copy.deepcopy(self.storage.load_templates()[0]["nodes"])
        rename_button = next(b for b in self.win.templates_panel.content.findChildren(QPushButton)
                             if b.toolTip() == "重命名这个模板")
        with mock.patch.object(MW.QInputDialog, "getText", return_value=("保存后的新名字", True)) as prompt:
            rename_button.click()
            self.pump(5)
        prompt.assert_called_once()
        self.assertEqual(self.storage.load_templates()[0]["name"], "保存后的新名字")
        self.assertEqual(self.win.templates_panel.templates[0]["name"], "保存后的新名字")
        self.assertIn("保存后的新名字", [l.text() for l in self.win.templates_panel.content.findChildren(QLabel)])
        self.assertEqual(self.storage.load_templates()[0]["nodes"], original_nodes)
        self.assertEqual(self.storage.load_templates()[0]["id"], record["id"])
        for answer in (("不要保存", False), ("   ", True)):
            with mock.patch.object(MW.QInputDialog, "getText", return_value=answer):
                self.win.rename_template(record["id"])
                self.pump(3)
            self.assertEqual(self.storage.load_templates()[0]["name"], "保存后的新名字")
        self.assertEqual(self.win.store.doc["nodes"], [])

    def test_template_search_matches_name_module_and_copy_then_restores_all(self):
        first = self.storage.add_template("我的第一套", [C.create_node("button", {"name": "确认按钮", "props": {"label": "确认存档"}})])
        second = self.storage.add_template("第二个模板", [C.create_node("panel", {"name": "背包底板", "props": {"title": "行囊"}})])
        self.win.templates = self.storage.load_templates()
        panel = self.win.templates_panel
        panel.set_templates(self.win.templates)
        self.win._switch_left_tab(1)
        self.pump(4)
        def visible_ids():
            return [c._drag_payload for c in panel.content.findChildren(LIB._TemplateCard)]
        self.assertEqual(set(visible_ids()), {first["id"], second["id"]})
        for query, expected in (("第一套", [first["id"]]), ("存档", [first["id"]]), ("背包", [second["id"]]), ("PANEL", [second["id"]])):
            with self.subTest(query=query):
                panel.search.setText(query)
                self.wait_search()
                self.assertEqual(visible_ids(), expected)
        panel.search.setText("完全不存在的关键词")
        self.wait_search()
        self.assertEqual(visible_ids(), [])
        notice = next(label for label in panel.content.findChildren(QLabel) if label.objectName() == "templateNoMatch")
        self.assertTrue(notice.isVisible())
        self.assertIn("没有找到匹配的模板", notice.text())
        self.assertEqual(len(panel.templates), 2)
        panel.search.clear()
        self.wait_search()
        self.assertEqual(set(visible_ids()), {first["id"], second["id"]})
        self.assertTrue(panel.search.isClearButtonEnabled())

    def test_unselected_library_and_template_clicks_center_on_visible_screen_not_document_center(self):
        canvas = self.win.canvas
        canvas.fit_mode = False
        canvas.zoom = 0.55
        canvas.origin = QPointF(-400, -240)
        canvas.update()
        self.pump(4)
        visible = canvas._canvas_rect().intersected(QRectF(canvas.rect()))
        self.assertFalse(visible.isEmpty())
        target = canvas.widget_to_doc(visible.center())
        doc_center = QPointF(960, 540)
        self.assertGreater(abs(target.x() - doc_center.x()) + abs(target.y() - doc_center.y()), 120)
        self.win.store.set_selection([])
        self.win.insert_counter = 0
        self.win.add_library_item("base_button")
        self.pump(4)
        node = self.win.store.selected_nodes()[0]
        center = QPointF(node["frame"]["x"] + node["frame"]["width"] / 2, node["frame"]["y"] + node["frame"]["height"] / 2)
        self.assertAlmostEqual(center.x(), target.x(), delta=1.0)
        self.assertAlmostEqual(center.y(), target.y(), delta=1.0)
        self.assertGreater(abs(center.x() - doc_center.x()) + abs(center.y() - doc_center.y()), 120)

        self.win.store.set_selection([])
        self.win.insert_counter = 0
        record = self.storage.add_template("居中模板", [C.create_node("label", {"frame": {"width": 160, "height": 40}})])
        self.win.templates = self.storage.load_templates()
        self.win.templates_panel.set_templates(self.win.templates)
        self.win.insert_template(record["id"])
        self.pump(4)
        inserted = self.win.store.selected_nodes()[0]
        group_center = QPointF(inserted["frame"]["x"] + inserted["frame"]["width"] / 2,
                               inserted["frame"]["y"] + inserted["frame"]["height"] / 2)
        self.assertAlmostEqual(group_center.x(), target.x(), delta=1.0)
        self.assertAlmostEqual(group_center.y(), target.y(), delta=1.0)
        self.assertEqual(inserted["constraints"], {"h": "center", "v": "middle"})

    def test_original_mc_slider_keeps_black_outline_but_has_no_bevel_highlights_or_shadows(self):
        self.assertEqual(LIB.module_preview_pixmap("mc_slider", 80, 46).isNull(), False)
        for pixel in (False, True):
            with self.subTest(pixel=pixel):
                node = MOD.build_item("mc_slider")[0]
                self.assertEqual((node["style"]["bevel"], node["style"]["border"], node["style"]["borderWidth"],
                                  node["style"]["shadow"]), (False, "#000000", 1, False))
                node["frame"].update({"x": 100, "y": 100})
                node["props"].update({"showLabel": False, "showValue": False})
                doc = M.create_blank_document()
                doc["nodes"] = [node]
                image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)
                w, h = node["frame"]["width"], node["frame"]["height"]
                color = lambda x, y: image.pixelColor(x, y).name()
                self.assertEqual(color(100, 100), "#000000")
                self.assertEqual(color(100 + w - 1, 100 + h - 1), "#000000")
                top_unfilled = [color(100 + w - 10, 100 + i) for i in range(3)]
                bottom_unfilled = [color(100 + w - 10, 100 + h - 1 - i) for i in range(3)]
                self.assertEqual(top_unfilled, ["#000000", "#c6c6c6", "#c6c6c6"])
                self.assertEqual(bottom_unfilled, ["#000000", "#c6c6c6", "#c6c6c6"])
                knob_w = 12
                knob_x = int(round(100 + (w - knob_w) * node["props"]["value"] / 100.0 + knob_w / 2))
                self.assertEqual([color(knob_x, 100 + h // 2 + offset) for offset in (-5, 5)], ["#c6c6c6", "#c6c6c6"])
                immediate_inside = [color(knob_x, 101), color(knob_x, 100 + h - 2),
                                    color(205, 100 + h // 2), color(210, 100 + h // 2)]
                self.assertEqual(immediate_inside, ["#c6c6c6", "#c6c6c6", "#a8a8a8", "#a8a8a8"])
                for side_pixels in ((image.pixelColor(101, y) for y in range(100, 100 + h)),
                                    (image.pixelColor(198, y) for y in range(100, 100 + h)),
                                    (image.pixelColor(x, 101) for x in range(100, 100 + w)),
                                    (image.pixelColor(x, 100 + h - 2) for x in range(100, 100 + w))):
                    for pixel_color in side_pixels:
                        self.assertNotIn(pixel_color.name(), ("#373737", "#ffffff", "#555555"))
                        self.assertLessEqual(max(pixel_color.red(), pixel_color.green(), pixel_color.blue()), 198)
                        if pixel:
                            self.assertIn(pixel_color.name(), ("#000000", "#a8a8a8", "#c6c6c6"))
                svg = DocumentRenderer.export_svg(doc)
                self.assertGreaterEqual(svg.count('fill="#000000"'), 8)
                self.assertEqual(svg.count('shape-rendering="crispEdges"'), 2)
                for forbidden in ("#373737", "#ffffff", "#555555"):
                    self.assertNotIn(f'fill="{forbidden}"', svg)

    def test_rotation_trigger_is_a_narrow_diagonal_extension_not_the_whole_corner_area(self):
        node = self.load_one("base_button")
        canvas = self.win.canvas
        for angle in (0, 28):
            with self.subTest(angle=angle):
                self.win.store.mutate(lambda doc: M.get_node(doc, node["id"]).__setitem__("rotation", angle),
                                      "设置旋转角度", reason="property")
                self.pump(3)
                current = self.win.store.node(node["id"])
                rect = canvas.frame_to_widget(current["frame"])
                center = rect.center()
                corners = canvas._handle_centers(current)
                for direction in ("nw", "ne", "se", "sw"):
                    corner = corners[direction]
                    ox, oy = corner.x() - center.x(), corner.y() - center.y()
                    reach = math.hypot(ox, oy)
                    ox, oy = ox / reach, oy / reach
                    tx, ty = -oy, ox
                    for gap in (8.0, 14.0, 20.0):
                        for across in (-3.8, 0.0, 3.8):
                            point = QPointF(corner.x() + ox * gap + tx * across, corner.y() + oy * gap + ty * across)
                            self.assertEqual(canvas._rotate_handle_at(point), direction)
                    self.assertIsNone(canvas._rotate_handle_at(QPointF(corner.x() + ox * 8 + tx * 4.6,
                                                                       corner.y() + oy * 8 + ty * 4.6)))
                    self.assertIsNone(canvas._rotate_handle_at(QPointF(corner.x() + ox * 23, corner.y() + oy * 23)))
                    for sign in (-1, 1):
                        inward_x = (-ox + sign * tx) / (2 ** 0.5)
                        inward_y = (-oy + sign * ty) / (2 ** 0.5)
                        near_edge = QPointF(corner.x() + inward_x * 10 + ox, corner.y() + inward_y * 10 + oy)
                        self.assertIsNone(canvas._rotate_handle_at(near_edge))
                        canvas._update_hover_cursor(near_edge)
                        self.assertIsNone(canvas._hover_rotate_name)
        current = self.win.store.node(node["id"])
        self.assertEqual(current["rotation"], 28)


if __name__ == "__main__":
    unittest.main()
