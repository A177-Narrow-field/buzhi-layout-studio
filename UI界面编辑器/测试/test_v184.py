# -*- coding: utf-8 -*-
"""v1.8.4 空白间隔长页；v1.9.1 滚轮线性直达，不再跳过空白，滚动条仍可拖动/点轨道。"""
from __future__ import annotations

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
from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage
from app import model as M
from app import modules as MOD


class SparseScrollbarV184Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v184_")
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

    def load_sparse(self):
        # 与用户现场结构一致：只有上下两个相距很远的原版模块，中间没有正文。
        page = MOD.build_item("mc_scroll")[0]
        page["frame"].update({"x": 280, "y": 150, "width": 340, "height": 290})
        page["props"].update({"title": "", "subtitle": "", "content": "", "scrollY": 0})
        top = MOD.build_item("lite_inset_bar")[0]
        top.update({"parentId": page["id"]})
        top["frame"].update({"x": 6, "y": 0, "width": 288, "height": 34})
        bottom = MOD.build_item("mc_slider")[0]
        bottom.update({"parentId": page["id"]})
        bottom["frame"].update({"x": 94, "y": 708, "width": 200, "height": 44})
        doc = M.create_blank_document()
        doc["nodes"] = [page, top, bottom]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([page["id"]])
        self.win.inspector.set_mode("simple")
        self.pump(5)
        self.canvas = self.win.canvas
        self.canvas.set_zoom(1.0)
        self.pump(4)
        return page, top, bottom

    def geometry(self, page):
        current = self.win.store.node(page["id"])
        f = current["frame"]
        rect = QRectF(0, 0, f["width"], f["height"])
        children = M.scroll_children(self.win.store.doc, page["id"])
        return current, DocumentRenderer.scroll_metrics(current["props"], rect, children), children

    def wheel(self, local, delta):
        canvas = self.win.canvas
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def to_widget(self, page, local):
        return self.canvas._scroll_widget_transform(page).map(QPointF(local)).toPoint()

    def children_visible(self, page, props=None):
        _, m, children = self.geometry(page)
        if props is not None:
            f = self.win.store.node(page["id"])["frame"]
            m = DocumentRenderer.scroll_metrics(props, QRectF(0, 0, f["width"], f["height"]), children)
        body = m["body"]
        for child in children:
            if not child.get("visible", True):
                continue
            c = M.embedded_rotated_half_extents(child["frame"]["width"], child["frame"]["height"], child.get("rotation", 0))[1]
            cy = child["frame"]["y"] + child["frame"]["height"] / 2
            top = body.top() + cy - c - m["offset"]
            bottom = body.top() + cy + c - m["offset"]
            if bottom > body.top() and top < body.bottom():
                return True
        return False

    def test_wheel_moves_sparse_page_linearly_without_skipping_blank_interval(self):
        page, top, bottom = self.load_sparse()
        _, m, _ = self.geometry(page)
        self.assertEqual((m["text_h"], m["max_scroll"], m["offset"]), (0, 490, 0))
        pointer = self.canvas.doc_to_widget(QPointF(280 + 170, 150 + 145))
        zoom = self.canvas.zoom
        # v1.9.1：在 1.0 缩放下每格 angleDelta=120 就准确滚 120 内容像素，不吸附到模块。
        # 即使中间一段是空白也按滚轮原样停在那里；要快速穿越空白可以拖滑块或点轨道。
        self.assertFalse(self.children_visible(page, {**page["props"], "scrollY": 120}))
        self.wheel(pointer, -120)
        self.assertEqual(self.geometry(page)[1]["offset"], 120.0)
        self.assertFalse(self.children_visible(page))
        self.assertEqual((self.canvas.zoom, self.win.store.selection), (zoom, [page["id"]]))
        self.wheel(pointer, -120)
        self.assertEqual(self.geometry(page)[1]["offset"], 240.0)
        self.assertEqual((self.canvas.zoom, self.win.store.selection), (zoom, [page["id"]]))
        # 向上严格退回同样的量，不跳到内容端点。
        self.wheel(pointer, 120)
        self.assertEqual(self.geometry(page)[1]["offset"], 120.0)
        self.wheel(pointer, 120)
        self.assertEqual(self.geometry(page)[1]["offset"], 0.0)
        # 在顶部继续向上只停住，不越界也不改成画布缩放；选中和缩放都不变。
        self.wheel(pointer, 120)
        self.assertEqual(self.geometry(page)[1]["offset"], 0.0)
        self.assertEqual((self.canvas.zoom, self.win.store.selection), (zoom, [page["id"]]))

    def test_dragging_thumb_traverses_blank_page_without_moving_the_page_and_is_one_undo_step(self):
        page, top, bottom = self.load_sparse()
        frame = dict(page["frame"])
        m = self.geometry(page)[1]
        start = self.to_widget(page, m["thumb"].center())
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        self.pump(2)
        self.assertEqual(self.canvas.drag.get("mode"), "scroll")
        travel = m["track"].height() - m["thumb"].height()
        previous = -1.0
        for k in range(1, 5):
            QTest.mouseMove(self.canvas, QPoint(start.x(), start.y() + round(travel * k / 4)))
            self.pump(2)
            current, now, _ = self.geometry(page)
            self.assertGreater(now["offset"], previous)
            self.assertAlmostEqual(now["offset"], m["max_scroll"] * k / 4, delta=1.5)
            self.assertEqual(current["frame"], frame)
            self.assertEqual(self.win.store.selection, [page["id"]])
            previous = now["offset"]
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(start.x(), start.y() + round(travel * 4 / 4)))
        self.pump(5)
        self.assertIsNone(self.canvas.drag)
        self.assertAlmostEqual(self.geometry(page)[1]["offset"], m["max_scroll"], places=2)
        self.assertTrue(self.children_visible(page))
        self.assertEqual(self.win.store.node(page["id"])["frame"], frame)
        self.assertEqual(len(self.win.store.past), 1)
        self.win.store.undo()
        self.pump(5)
        self.assertEqual(self.geometry(page)[1]["offset"], 0.0)
        self.assertEqual(self.win.store.node(page["id"])["frame"], frame)
        # 反向拖回顶部：按住滑块中心往上推到底，仍是一步可撤销的滚动编辑。
        self.win.store.redo()
        self.pump(5)
        m = self.geometry(page)[1]
        bottom_center = self.to_widget(page, m["thumb"].center())
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, bottom_center)
        self.pump(2)
        for k in (1, 2, 3, 4):
            QTest.mouseMove(self.canvas, QPoint(bottom_center.x(), bottom_center.y() - round(travel * k / 4)))
            self.pump(2)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(bottom_center.x(), bottom_center.y() - round(travel)))
        self.pump(5)
        self.assertEqual(self.geometry(page)[1]["offset"], 0.0)
        self.assertEqual(self.win.store.node(page["id"])["frame"], frame)
        self.assertTrue(self.children_visible(page))

    def test_clicking_track_jumps_thumb_and_subsequent_drag_continues_from_that_position(self):
        page, top, bottom = self.load_sparse()
        frame = dict(page["frame"])
        m = self.geometry(page)[1]
        track = m["track"]
        click_local = QPointF(track.center().x(), track.top() + track.height() * 0.72)
        click = self.to_widget(page, click_local)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, click)
        self.pump(3)
        jumped = self.geometry(page)[1]["offset"]
        self.assertGreater(jumped, m["max_scroll"] * 0.6)
        self.assertLess(jumped, m["max_scroll"] * 0.99)
        self.assertEqual(self.canvas.drag.get("mode"), "scroll")
        self.assertEqual(self.win.store.node(page["id"])["frame"], frame)
        # 按住不松继续向下拖：最终到真实底端，页面本身和选择不动。
        QTest.mouseMove(self.canvas, QPoint(click.x(), click.y() + 200))
        self.pump(3)
        self.assertAlmostEqual(self.geometry(page)[1]["offset"], m["max_scroll"], places=2)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                           QPoint(click.x(), click.y() + 200))
        self.pump(5)
        self.assertEqual(self.win.store.node(page["id"])["frame"], frame)
        self.assertEqual(self.win.store.selection, [page["id"]])
        self.assertTrue(self.children_visible(page))


if __name__ == "__main__":
    unittest.main()
