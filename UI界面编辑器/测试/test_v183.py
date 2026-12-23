# -*- coding: utf-8 -*-
"""v1.8.3：长页独立透明度；底部几何调整时的滚动锚定；未聚焦属性控件滚轮守卫。"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qt_test_utils import get_app

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QCoreApplication
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
                               QScrollBar, QWidget)

from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage
from app import model as M
from app import modules as MOD


def opacity_fixture():
    page = MOD.build_item("base_scroll")[0]
    page["frame"].update({"x": 20, "y": 20, "width": 360, "height": 260})
    page["style"].update({"fill": "#ff0000", "fill2": "", "gradient": False, "borderWidth": 0,
                          "shadow": False, "radius": 0, "corner": "square", "bevel": False,
                          "opacity": 100})
    page["props"].update({"title": "", "subtitle": "", "content": "", "showScrollbar": False})
    child = MOD.build_item("base_shape")[0]
    child.update({"parentId": page["id"]})
    child["frame"].update({"x": 120, "y": 80, "width": 80, "height": 60})
    child["style"].update({"fill": "#0000ff", "fill2": "", "gradient": False, "borderWidth": 0,
                           "shadow": False, "radius": 0, "corner": "square", "bevel": False,
                           "opacity": 100})
    doc = M.create_blank_document()
    doc["screen"].update({"width": 400, "height": 300})
    doc["nodes"] = [page, child]
    return doc, page, child


class OpacityModelTests(unittest.TestCase):
    def test_old_scroll_has_no_new_fields_and_optional_opacity_is_bounded_and_persisted(self):
        scroll = MOD.build_item("base_scroll")[0]
        self.assertNotIn("contentOpacity", scroll["props"])
        self.assertNotIn("backgroundOpacity", scroll["props"])
        raw = copy.deepcopy(scroll)
        raw["props"].update({"contentOpacity": 37.5, "backgroundOpacity": 0})
        got = M.normalise_node(raw)["props"]
        self.assertEqual((got["contentOpacity"], got["backgroundOpacity"]), (37.5, 0))
        raw["props"].update({"contentOpacity": -5, "backgroundOpacity": 250})
        got = M.normalise_node(raw)["props"]
        self.assertEqual((got["contentOpacity"], got["backgroundOpacity"]), (0, 100))
        raw["props"].update({"contentOpacity": "bad", "backgroundOpacity": None})
        got = M.normalise_node(raw)["props"]
        self.assertEqual((got["contentOpacity"], got["backgroundOpacity"]), (100, 100))
        raw["props"]["scrollHold"] = -20
        self.assertEqual(M.normalise_node(raw)["props"]["scrollHold"], 0)
        raw["props"]["scrollHold"] = 240.5
        self.assertEqual(M.normalise_node(raw)["props"]["scrollHold"], 240.5)

    def test_png_content_and_background_opacity_are_independent(self):
        doc, page, child = opacity_fixture()
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        body = DocumentRenderer.scroll_metrics(page["props"], QRectF(0, 0, 360, 260), [child])["body"]
        blank = (50, 250)
        center = (round(page["frame"]["x"] + body.left() + child["frame"]["x"] + 40),
                  round(page["frame"]["y"] + body.top() + child["frame"]["y"] + 30))
        self.assertEqual(image.pixelColor(*blank).name(), "#ff0000")
        self.assertEqual(image.pixelColor(*center).name(), "#0000ff")

        page["props"]["backgroundOpacity"] = 25
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        faded = image.pixelColor(*blank)
        self.assertAlmostEqual(faded.alpha(), 64, delta=2)
        self.assertEqual(faded.red(), 255)
        # 背景几乎消失，但内容没有跟着变淡；内嵌模块仍是不透明纯蓝。
        blue = image.pixelColor(*center)
        self.assertEqual((blue.red(), blue.blue(), blue.alpha()), (0, 255, 255))

        page["props"]["backgroundOpacity"] = 0
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertEqual(image.pixelColor(*blank).alpha(), 0)
        self.assertEqual(image.pixelColor(*center).alpha(), 255)

        page["props"]["backgroundOpacity"] = 100
        page["props"]["contentOpacity"] = 0
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertEqual(image.pixelColor(*blank).name(), "#ff0000")
        self.assertEqual(image.pixelColor(*center).name(), "#ff0000")

        page["props"]["backgroundOpacity"] = 0
        page["props"]["contentOpacity"] = 50
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertEqual(image.pixelColor(*blank).alpha(), 0)
        blue = image.pixelColor(*center)
        self.assertGreater(blue.alpha(), 100)
        self.assertLess(blue.alpha(), 220)
        self.assertEqual(blue.blue(), 255)

        page["props"]["contentOpacity"] = 100
        page["style"]["opacity"] = 50
        page["props"]["backgroundOpacity"] = 50
        image = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertAlmostEqual(image.pixelColor(*blank).alpha(), 64, delta=2)
        both_faded = image.pixelColor(*center).alpha()
        self.assertGreater(both_faded, 80)
        self.assertLess(both_faded, 220)
        # 整体透明度再叠加到两部分：背景 50%×50%=25%，内容 100%×50%=50%（低于原 100%）。
        page["style"]["opacity"] = 100
        page["props"]["backgroundOpacity"] = 100
        full_content = DocumentRenderer.render_to_image(doc, 1.0, background=False)
        self.assertGreater(full_content.pixelColor(*center).alpha(), both_faded)

    def test_svg_has_matching_nested_opacity_for_background_and_content_only_when_needed(self):
        doc, page, child = opacity_fixture()
        plain = DocumentRenderer.export_svg(doc)
        self.assertNotIn('opacity="0.250"', plain)
        self.assertNotIn('opacity="0.500"', plain)
        page["props"].update({"backgroundOpacity": 25, "contentOpacity": 50, "title": "标题",
                              "showScrollbar": True})
        svg = DocumentRenderer.export_svg(doc)
        self.assertEqual(svg.count('opacity="0.250"'), 1)
        self.assertEqual(svg.count('opacity="0.500"'), 1)
        # 内容组包住标题/正文/内嵌子节点，但在滚动条之前闭合；背景组在内容之前。
        bg = svg.index('opacity="0.250"')
        content = svg.index('opacity="0.500"')
        self.assertLess(bg, content)
        self.assertIn('scrollheaderclip', svg)
        self.assertLess(svg.index('scrollheaderclip'), content)
        self.assertIn(f'data-node-id="{child["id"]}"', svg)
        self.assertGreater(svg.index(f'data-node-id="{child["id"]}"'), content)
        # 滚动条不放在正文透明度组里：其轨道出现在内嵌节点之后，且不在任何透明度组内。
        color = page["props"]["scrollbarTrack"]
        self.assertIn(f'fill="{color}"', svg)
        self.assertGreater(svg.index(f'fill="{color}"'), svg.index(f'data-node-id="{child["id"]}"'))


class ScrollAnchorModelTests(unittest.TestCase):
    def test_current_offset_reserves_bottom_space_only_while_content_is_shorter(self):
        page = MOD.build_item("base_scroll")[0]
        page["frame"].update({"x": 0, "y": 0, "width": 430, "height": 360})
        page["props"].update({"title": "", "subtitle": "", "content": "", "scrollY": 0})
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": page["id"]})
        child["frame"].update({"x": 50, "y": 480, "width": 200, "height": 70})
        rect = QRectF(0, 0, 430, 360)
        auto_full = DocumentRenderer.scroll_metrics(page["props"], rect, [child])
        old_max = auto_full["max_scroll"]
        self.assertGreater(old_max, 100)
        page["props"].update({"scrollY": old_max, "scrollHold": old_max})
        full = DocumentRenderer.scroll_metrics(page["props"], rect, [child])
        self.assertAlmostEqual(full["max_scroll"], old_max, places=3)
        self.assertAlmostEqual(full["offset"], old_max, places=3)
        old_height = full["total_h"]
        # 挪到底部模块上方，自动内容变短；当前视口底部仍保留，页面不会猛地缩短。
        child["frame"]["y"] = 408
        raised = DocumentRenderer.scroll_metrics(page["props"], rect, [child])
        self.assertAlmostEqual(raised["max_scroll"], old_max, places=3)
        self.assertAlmostEqual(raised["offset"], old_max, places=3)
        self.assertAlmostEqual(raised["total_h"], old_height, places=3)
        self.assertAlmostEqual(raised["thumb"].bottom(), raised["track"].bottom(), places=3)
        # 显式 scrollY=0 时就是真实自动内容长度：抬高的 72px 没有被写进页面长度。
        page["props"]["scrollY"] = 0
        auto = DocumentRenderer.scroll_metrics(page["props"], rect, [child])
        self.assertAlmostEqual(auto["max_scroll"], old_max - 72, places=3)
        self.assertAlmostEqual(auto["total_h"], old_height - 72, places=3)


class GuiV183Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v183_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)

    def tearDown(self):
        try:
            self.win.close()
            # 路由滚轮用真实 QWindow；显式销毁避免 offscreen 把下一次滚轮送到上一个已关闭窗口。
            self.win.deleteLater()
            self.pump(8)
            QTest.qWait(30)
            self.pump(3)
        finally:
            self._tmp.cleanup()

    def pump(self, n=3):
        for _ in range(n):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def load(self, nodes, selection):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection(selection)
        self.pump(5)

    def binding(self, scope, path, kind=None):
        return next(b["widget"] for b in self.win.inspector.bindings
                    if b["scope"] == scope and b["path"] == path and (kind is None or b["kind"] == kind))

    def wheel_at(self, local, delta):
        canvas = self.win.canvas
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def wheel_pixel_at(self, local, delta):
        """高精度滚轮只报屏幕像素增量；用来验证小于一格的连续移动。"""
        canvas = self.win.canvas
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(0, delta), QPoint(),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def test_both_opacity_controls_exist_in_simple_and_full_and_edit_only_their_own_property(self):
        for kind in ("base_scroll", "mc_scroll"):
            with self.subTest(kind=kind):
                node = MOD.build_item(kind)[0]
                self.win.inspector.set_mode("simple")
                self.load([node], [node["id"]])
                QTest.qWait(80)
                self.pump(4)
                for mode in ("simple", "full"):
                    if mode == "full":
                        self.win.inspector.set_mode("full")
                        QTest.qWait(80)
                        self.pump(4)
                    content = self.binding("node", "props.contentOpacity", "slider")
                    background = self.binding("node", "props.backgroundOpacity", "slider")
                    self.assertEqual((content.value(), background.value()), (100, 100))
                    props = self.win.store.node(node["id"])["props"]
                    self.assertNotIn("contentOpacity", props)
                    self.assertNotIn("backgroundOpacity", props)
                content.setValue(37)
                self.win.store.finish_edit()
                self.pump(4)
                props = self.win.store.node(node["id"])["props"]
                self.assertEqual(props["contentOpacity"], 37)
                self.assertNotIn("backgroundOpacity", props)
                background.setValue(64)
                self.win.store.finish_edit()
                self.pump(4)
                props = self.win.store.node(node["id"])["props"]
                self.assertEqual((props["contentOpacity"], props["backgroundOpacity"]), (37, 64))
                self.assertEqual(self.win.store.node(node["id"])["style"]["opacity"], 100)

    def test_all_visible_unfocused_inspector_sliders_spins_and_combos_ignore_wheel(self):
        for kind in ("base_scroll", "base_slider", "base_shape"):
            with self.subTest(kind=kind):
                node = MOD.build_item(kind)[0]
                self.win.inspector.set_mode("full")
                self.load([node], [node["id"]])
                self.win.canvas.setFocus(Qt.FocusReason.MouseFocusReason)
                self.pump(3)
                before = copy.deepcopy(self.win.store.doc)
                inspector = self.win.inspector
                targets, counts = [], {}
                for widget in inspector.content.findChildren(QWidget):
                    if not widget.isVisible() or isinstance(widget, QScrollBar):
                        continue
                    if isinstance(widget, (QAbstractSlider, QAbstractSpinBox, QComboBox)):
                        targets.append(widget)
                        counts[type(widget).__name__] = counts.get(type(widget).__name__, 0) + 1
                        if isinstance(widget, QAbstractSpinBox) and widget.lineEdit() is not None:
                            targets.append(widget.lineEdit())
                self.assertGreaterEqual(counts.get("QSlider", 0), 1)
                self.assertGreaterEqual(counts.get("QSpinBox", 0), 2)
                self.assertGreaterEqual(counts.get("QComboBox", 0), 1)
                bar = inspector.scroll.verticalScrollBar()
                for target in targets:
                    # v1.9.2：必须走真实 QWindow 路由；直接 sendEvent 不会重现 Qt 在投递前
                    # 自动把焦点交给 QComboBox 的行为，也就漏掉了用户实际遇到的改值。
                    bar.setValue(max(0, bar.maximum() // 2))
                    self.pump(2)
                    inspector.scroll.ensureWidgetVisible(target, 50, 80)
                    self.pump(4)
                    self.win.canvas.setFocus(Qt.FocusReason.MouseFocusReason)
                    self.pump(3)
                    self.assertFalse(target.hasFocus())
                    point = target.rect().center()
                    window_point = QPointF(target.mapTo(self.win, point))
                    self.assertTrue(self.win.rect().contains(window_point.toPoint()))
                    before_bar = bar.value()
                    delta = 120 if before_bar >= bar.maximum() else -120
                    QTest.wheelEvent(self.win.windowHandle(), window_point, QPoint(0, delta), QPoint(),
                                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate)
                    self.pump(3)
                    self.assertEqual(self.win.store.doc, before, f"{type(target).__name__} 在未聚焦时被滚轮改了文档")
                    self.assertFalse(target.hasFocus(), f"{type(target).__name__} 被滚轮抢走了焦点")
                    self.assertNotEqual(bar.value(), before_bar, "属性面板没有接管这次滚轮")
                self.assertEqual(self.win.store.selection, [node["id"]])

    def test_dragging_bottom_embedded_module_up_at_page_bottom_tracks_pointer_and_releases_cleanly(self):
        page = MOD.build_item("base_scroll")[0]
        page["frame"].update({"x": 150, "y": 100, "width": 430, "height": 360})
        page["props"]["scrollY"] = 0
        page["props"]["content"] = "长页顶部标题说明\n第二行正文\n第三行正文"
        top = MOD.build_item("base_button")[0]
        top.update({"parentId": page["id"], "name": "顶部模块"})
        top["frame"].update({"x": 50, "y": 0, "width": 200, "height": 70})
        bottom = MOD.build_item("base_button")[0]
        bottom.update({"parentId": page["id"], "name": "底部模块"})
        bottom["frame"].update({"x": 50, "y": 480, "width": 200, "height": 70})
        self.load([page, top, bottom], [page["id"]])
        canvas, store = self.win.canvas, self.win.store
        self.win.inspector.set_mode("simple")
        self.pump(3)
        point = canvas.doc_to_widget(QPointF(150 + 220, 100 + 180))
        for _ in range(40):
            self.wheel_at(point, -120)
            if store.node(page["id"])["props"]["scrollY"] >= 275.69:
                break
        old_scroll = store.node(page["id"])["props"]["scrollY"]
        self.assertAlmostEqual(old_scroll, 275.7, places=2)
        before = store.node(bottom["id"])
        before_center = canvas._child_widget_transform(before).map(QPointF(100, 35)).toPoint()
        zoom = canvas.zoom
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, before_center)
        self.pump(2)
        self.assertEqual(store.selection, [bottom["id"]])
        pointer_y = before_center.y()
        for k in range(1, 7):
            pointer_y = before_center.y() - round(12 * zoom * k)
            QTest.mouseMove(canvas, QPoint(before_center.x(), pointer_y))
            self.pump(2)
            current = store.node(bottom["id"])
            center = canvas._child_widget_transform(current).map(QPointF(100, 35)).toPoint()
            self.assertLess(current["frame"]["y"], 480)
            self.assertLessEqual(abs(center.y() - pointer_y), 3.0, f"第{k}步模块没有跟住指针：{center.y()} vs {pointer_y}")
            self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], old_scroll, places=2)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(before_center.x(), pointer_y))
        self.pump(5)
        dropped = store.node(bottom["id"])
        self.assertLess(dropped["frame"]["y"], 420)
        dropped_center = canvas._child_widget_transform(dropped).map(QPointF(100, 35)).toPoint()
        self.assertLessEqual(abs(dropped_center.y() - pointer_y), 3.0)
        # 松手不弹回底边。v1.9.1 的滚轮固定为“屏幕像素 / 画布缩放”的线性位移，
        # 这里用小于一格的高精度 pixelDelta 验证暂存底部仍在，也验证没有旧的 42px 固定步长。
        self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], old_scroll, places=2)
        probe = copy.deepcopy(store.node(page["id"])["props"])
        probe.pop("scrollHold", None)
        probe["scrollY"] = 0
        children = M.scroll_children(store.doc, page["id"])
        rect = QRectF(0, 0, page["frame"]["width"], page["frame"]["height"])
        actual_max = DocumentRenderer.scroll_metrics(probe, rect, children)["max_scroll"]
        self.assertLess(actual_max, old_scroll)
        zoom_before = canvas.zoom
        self.wheel_pixel_at(point, 16)
        held_scroll = store.node(page["id"])["props"]["scrollY"]
        self.assertAlmostEqual(held_scroll, old_scroll - 16.0 / zoom_before, places=2)
        self.assertGreater(held_scroll, actual_max)
        self.assertIn("scrollHold", store.node(page["id"])["props"])
        self.assertEqual(canvas.zoom, zoom_before)
        self.assertEqual(store.selection, [bottom["id"]])
        moved_up = canvas._child_widget_transform(store.node(bottom["id"])).map(QPointF(100, 35)).toPoint()
        self.assertAlmostEqual(moved_up.y() - dropped_center.y(), 16.0, delta=1.2)
        # 向下同量滚回旧底部；暂存的底部范围仍在。
        self.wheel_pixel_at(point, -16)
        self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], old_scroll, places=2)
        # 继续向上越过真实内容底部后自动收回，之后向下只能回到真实内容末端。
        for _ in range(24):
            self.wheel_pixel_at(point, 16)
            if store.node(page["id"])["props"]["scrollY"] <= actual_max:
                break
        self.assertLessEqual(store.node(page["id"])["props"]["scrollY"], actual_max)
        self.assertNotIn("scrollHold", store.node(page["id"])["props"])
        for _ in range(24):
            self.wheel_pixel_at(point, -16)
        self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], actual_max, places=2)
        self.assertEqual(canvas.zoom, zoom_before)
        self.assertEqual(store.selection, [bottom["id"]])
        # 同一个底部锚定也覆盖缩放手柄：在真实底部向上收短底边，模块跟手且不瞬间弹回。
        resized = store.node(bottom["id"])
        south = canvas._handle_centers(resized)["s"].toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, south)
        self.pump(2)
        self.assertEqual(canvas.drag and canvas.drag.get("mode"), "resize")
        pointer_y = south.y()
        for k in range(1, 5):
            pointer_y = south.y() - round(12 * zoom * k)
            QTest.mouseMove(canvas, QPoint(south.x(), pointer_y))
            self.pump(2)
            current = store.node(bottom["id"])
            edge = canvas._child_widget_transform(current).map(QPointF(100, current["frame"]["height"])).toPoint()
            self.assertLess(current["frame"]["height"], 70)
            self.assertLessEqual(abs(edge.y() - pointer_y), 2.5, f"缩小时底边没有跟住指针：{edge.y()} vs {pointer_y}")
            self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], actual_max, places=2)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(south.x(), pointer_y))
        self.pump(5)
        shrunk = store.node(bottom["id"])
        self.assertLess(shrunk["frame"]["height"], 70)
        self.assertEqual(shrunk["frame"]["y"], 408)
        shrunk_edge = canvas._child_widget_transform(shrunk).map(QPointF(100, shrunk["frame"]["height"])).toPoint()
        self.assertLessEqual(abs(shrunk_edge.y() - pointer_y), 2.5)
        self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], actual_max, places=2)
        self.assertEqual(store.node(page["id"])["props"].get("scrollHold"), actual_max)
        # 回到顶部会自然放弃暂存空间，不留下隐藏的页面长度。
        self.wheel_at(point, 120)
        self.assertLess(store.node(page["id"])["props"]["scrollY"], actual_max)
        for _ in range(20):
            self.wheel_at(point, 120)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0)
        self.assertNotIn("scrollHold", store.node(page["id"])["props"])


if __name__ == "__main__":
    unittest.main()
