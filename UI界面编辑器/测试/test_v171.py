# -*- coding: utf-8 -*-
"""v1.7.1 滚动与旋转热区；v1.9.1 改为悬停的任意长页直接滚，不再要求先选中。"""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSize, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.storage import Storage


class GuiV171Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v171_")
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

    def load(self, nodes, selection):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection(selection)
        QTest.qWait(120)
        self.pump(5)

    def wheel_doc(self, point, delta):
        canvas = self.win.canvas
        local = canvas.doc_to_widget(QPointF(*point))
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(4)

    def test_wheel_scrolls_any_hovered_long_page_without_selection_and_never_other_pages(self):
        a, b = MOD.build_item("base_scroll")[0], MOD.build_item("base_scroll")[0]
        a["frame"].update({"x": 180, "y": 170})
        b["frame"].update({"x": 700, "y": 170})
        a["props"]["scrollY"] = 0
        b["props"]["scrollY"] = 0
        for page in (a, b):
            page["props"]["content"] = "\n".join(f"滚轮线性测试第 {i} 行" for i in range(60))
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": a["id"], "name": "长页内按钮"})
        child["frame"].update({"x": 44, "y": 94, "width": 156, "height": 44})
        self.load([a, child, b], [])
        canvas = self.win.canvas
        a_mid = (a["frame"]["x"] + a["frame"]["width"] / 2, a["frame"]["y"] + a["frame"]["height"] / 2)
        b_mid = (b["frame"]["x"] + b["frame"]["width"] / 2, b["frame"]["y"] + b["frame"]["height"] / 2)
        # 1) 完全未选择：悬停 A 就按屏幕像素滚 A，不缩放、不改 B、不凭空写历史。
        z0 = canvas.zoom
        self.wheel_doc(a_mid, -120)
        a_scroll = self.win.store.node(a["id"])["props"]["scrollY"]
        self.assertAlmostEqual(a_scroll, 120.0 / z0, places=2)
        self.assertEqual(self.win.store.node(b["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.zoom, z0)
        self.assertEqual(self.win.store.past, [])
        # 2) 只选中另一张长页，悬停在 A 上：仍只滚指针下的 A，不误改选中的 B 或缩放。
        self.win.store.set_selection([b["id"]])
        self.pump(3)
        z1 = canvas.zoom
        self.wheel_doc(a_mid, -120)
        a_after_b_select = self.win.store.node(a["id"])["props"]["scrollY"]
        self.assertAlmostEqual(a_after_b_select, a_scroll + 120.0 / z1, places=2)
        self.assertEqual(self.win.store.node(b["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.zoom, z1)
        # 3) 悬停 B：只滚 B，不缩放、不动 A。
        self.pump(4)
        z2 = canvas.zoom
        self.wheel_doc(b_mid, -120)
        b_scroll = self.win.store.node(b["id"])["props"]["scrollY"]
        self.assertAlmostEqual(b_scroll, 120.0 / z2, places=2)
        self.assertEqual(self.win.store.node(a["id"])["props"]["scrollY"], a_after_b_select)
        self.assertEqual(canvas.zoom, z2)
        self.win.store.finish_edit()
        # 4) 选中的是 A 的内嵌子模块：父页仍可直接滚；改选不会清空或替换该父页的 scrollY。
        self.win.store.set_selection([child["id"]])
        self.pump(3)
        z3 = canvas.zoom
        self.wheel_doc(a_mid, -120)
        a_after_child = self.win.store.node(a["id"])["props"]["scrollY"]
        self.assertAlmostEqual(a_after_child, a_after_b_select + 120.0 / z3, places=2)
        self.assertEqual(self.win.store.node(b["id"])["props"]["scrollY"], b_scroll)
        self.assertEqual(canvas.zoom, z3)
        # 5) 选中 A 本身：悬停页内仍线性滚动 A，不改选中的 B 以外的页面，不缩放。
        self.win.store.set_selection([a["id"]])
        self.pump(3)
        b_before = self.win.store.node(b["id"])["props"]["scrollY"]
        z4 = canvas.zoom
        self.wheel_doc(a_mid, -120)
        self.assertAlmostEqual(self.win.store.node(a["id"])["props"]["scrollY"], a_after_child + 120.0 / z4, places=2)
        self.assertEqual(self.win.store.node(b["id"])["props"]["scrollY"], b_before)
        self.assertEqual(canvas.zoom, z4)

    def test_compact_cursor_and_actual_hover_press_on_wide_diagonal_rotation_bars(self):
        node = MOD.build_item("base_button")[0]
        self.load([node], [node["id"]])
        canvas = self.win.canvas
        cursor = canvas._rotation_cursor()
        self.assertEqual(cursor.pixmap().size(), QSize(32, 32))
        self.assertEqual((cursor.hotSpot().x(), cursor.hotSpot().y()), (16, 16))
        image = cursor.pixmap().toImage()
        light = [(x, y) for y in range(32) for x in range(32)
                 if image.pixelColor(x, y).alpha() > 100 and min(image.pixelColor(x, y).red(), image.pixelColor(x, y).green(), image.pixelColor(x, y).blue()) > 185]
        self.assertLessEqual(max(x for x, _ in light) - min(x for x, _ in light) + 1, 26)
        self.assertLessEqual(max(y for _, y in light) - min(y for _, y in light) + 1, 26)
        for angle in (0, 28):
            self.win.store.mutate(lambda doc: M.get_node(doc, node["id"]).__setitem__("rotation", angle),
                                  "设置旋转角度", reason="property")
            self.pump(4)
            current = self.win.store.node(node["id"])
            center = canvas.frame_to_widget(current["frame"]).center()
            corners = canvas._handle_centers(current)
            for direction in ("nw", "ne", "se", "sw"):
                corner = corners[direction]
                ox, oy = corner.x() - center.x(), corner.y() - center.y()
                reach = math.hypot(ox, oy)
                ox, oy = ox / reach, oy / reach
                tx, ty = -oy, ox
                # v1.8.2：长方形长边缩到28px；沿轴20px、横向8px处仍可旋转，长边40px已超出。
                point = QPointF(corner.x() + ox * 20 + tx * 8, corner.y() + oy * 20 + ty * 8)
                self.assertEqual(canvas._rotate_handle_at(point), direction)
                canvas._update_hover_cursor(point)
                self.assertEqual(canvas._hover_rotate_name, direction)
                self.assertEqual(canvas.cursor().shape(), Qt.CursorShape.BitmapCursor)
                self.assertEqual(canvas.cursor().pixmap().size(), QSize(32, 32))
                # 真正按下也应进入旋转拖动（而非只让 _rotate_handle_at 返回）。
                press = QPoint(round(point.x()), round(point.y()))
                QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, press)
                self.pump(1)
                self.assertEqual(canvas.drag["mode"], "rotate")
                self.assertEqual(canvas.drag["corner"], direction)
                QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, press)
                self.pump(2)
                # 同时验证四边外的长方形界限：过宽、过长均不触发。
                self.assertIsNone(canvas._rotate_handle_at(QPointF(corner.x() + ox * 20 + tx * 11,
                                                                    corner.y() + oy * 20 + ty * 11)))
                self.assertIsNone(canvas._rotate_handle_at(QPointF(corner.x() + ox * 40, corner.y() + oy * 40)))
                # 黑色角点是缩放热区，不能误吞为旋转。
                self.assertEqual(canvas._handle_at(corner), direction)
                self.assertIsNone(canvas._rotate_handle_at(corner))
        self.assertEqual(self.win.store.node(node["id"])["rotation"], 28)


if __name__ == "__main__":
    unittest.main()
