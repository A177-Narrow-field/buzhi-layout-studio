# -*- coding: utf-8 -*-
"""v1.6.8：内嵌模块不能移出正文顶部，旋转光标左右镜像纠正方向。"""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from app import model as M
from app import modules as MOD
from app.canvas import CanvasView
from app.main_window import MainWindow
from app.storage import Storage


class EmbeddedTopBoundaryV168Tests(unittest.TestCase):
    def test_existing_negative_embedded_y_recovers_to_top_while_top_level_negative_stays(self):
        scroll = MOD.build_item("base_scroll")[0]
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": scroll["id"]})
        child["frame"].update({"x": -25, "y": -180})
        top = MOD.build_item("base_label")[0]
        top["frame"].update({"x": -40, "y": -120})
        raw = M.create_blank_document()
        raw["nodes"] = [scroll, child, top]
        doc = M.normalise_document(raw)
        got_child = M.get_node(doc, child["id"])
        got_top = M.get_node(doc, top["id"])
        # v1.6.9：向左越界的旧内嵌模块也一并恢复，X=-25 收到正文左沿0。
        self.assertEqual((got_child["frame"]["x"], got_child["frame"]["y"]), (0, 0))
        self.assertEqual(got_child["parentId"], scroll["id"])
        self.assertEqual((got_top["frame"]["x"], got_top["frame"]["y"]), (-40, -120))
        # 方向键向上：内嵌模块停在0；顶层模块仍可自由移动到负坐标。
        M.nudge_nodes(doc, [child["id"], top["id"]], -2, -10)
        self.assertEqual((got_child["frame"]["x"], got_child["frame"]["y"]), (0, 0))
        self.assertEqual((got_top["frame"]["x"], got_top["frame"]["y"]), (-42, -130))


class GuiV168Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v168_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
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

    def load_child(self):
        scroll = MOD.build_item("base_scroll")[0]
        scroll["frame"].update({"x": 300, "y": 160})
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": scroll["id"], "name": "顶部测试按钮"})
        child["frame"].update({"x": 44, "y": 30, "width": 156, "height": 44})
        doc = M.create_blank_document()
        doc["nodes"] = [scroll, child]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([child["id"]])
        self.win.inspector.set_mode("simple")
        QTest.qWait(140)
        self.pump(5)
        return scroll, child

    def drag_child(self, canvas, node, screen_dy):
        center = canvas._child_widget_transform(node).map(QPointF(node["frame"]["width"] / 2, node["frame"]["height"] / 2)).toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        self.pump(1)
        for k in range(1, 5):
            QTest.mouseMove(canvas, center + QPoint(0, round(screen_dy * k / 4)))
            self.pump(1)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + QPoint(0, round(screen_dy)))
        self.pump(5)

    def test_canvas_drag_and_inspector_stop_at_content_top_and_can_still_move_down(self):
        scroll, child = self.load_child()
        canvas = self.win.canvas
        y_input = self.binding("node", "frame.y", "unit")
        self.assertEqual(y_input.spin.minimum(), 0)
        # 从 Y=30 往上拖远超顶部：此前会写成很大的负数，滚到0也看不到、抓不回。
        self.drag_child(canvas, child, -round(500 * canvas.zoom))
        moved = self.win.store.node(child["id"])
        self.assertEqual(moved["frame"]["y"], 0)
        self.assertEqual(moved["frame"]["x"], 44)
        self.assertEqual(moved["parentId"], scroll["id"])
        self.assertEqual(self.win.store.node(scroll["id"])["frame"]["y"], 160)
        # 到底后仍可向反方向拖回正文内部，并非锁死。
        self.drag_child(canvas, moved, round(64 * canvas.zoom))
        down = self.win.store.node(child["id"])
        self.assertGreater(down["frame"]["y"], 40)
        self.assertLessEqual(down["frame"]["y"], 80)
        # 属性数字框也不能输入负 Y 把模块送进不可达区域；最小值为0。
        y_input = self.binding("node", "frame.y", "unit")
        y_input.spin.setValue(-80)
        self.win.store.finish_edit()
        self.pump(5)
        self.assertEqual(self.win.store.node(child["id"])["frame"]["y"], 0)

    def test_rotation_cursor_is_flipped_vertically_arrow_top_left_arc_right_and_same_size_hotspot(self):
        class Dummy:
            _rotation_cursor_cache = None
        cursor = CanvasView._rotation_cursor(Dummy())
        pixmap = cursor.pixmap()
        self.assertEqual(pixmap.size(), QSize(40, 40))
        self.assertEqual((cursor.hotSpot().x(), cursor.hotSpot().y()), (20, 20))
        image = pixmap.toImage()
        light = [(x, y) for y in range(40) for x in range(40)
                 if image.pixelColor(x, y).alpha() > 100 and min(image.pixelColor(x, y).red(), image.pixelColor(x, y).green(), image.pixelColor(x, y).blue()) > 185]
        self.assertGreater(len(light), 110)
        # v1.7.0：再上下翻转后，实色三角在左上并指向左；右侧短弧仍从底部绕到顶部。
        triangle = [(x, y) for x, y in light if x <= 16]
        self.assertGreaterEqual(len(triangle), 46)
        self.assertGreaterEqual(max(x for x, y in triangle) - min(x for x, y in triangle) + 1, 10)
        self.assertGreaterEqual(max(y for x, y in triangle) - min(y for x, y in triangle) + 1, 10)
        self.assertTrue(all(y <= 16 for x, y in triangle))
        arc = [(x, y) for x, y in light if x >= 22]
        self.assertGreaterEqual(min(x for x, y in arc), 22)
        self.assertEqual(max(x for x, y in arc), 32)
        self.assertGreater(sum(1 for x, y in arc if y <= 16), 15)
        # 旧版左下三角位置不再残留浅色；右侧短弧仍明显伸出到三角所在的上半部。
        self.assertFalse(any(x <= 16 and y >= 23 for x, y in light))


if __name__ == "__main__":
    unittest.main()
