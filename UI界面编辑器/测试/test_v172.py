# -*- coding: utf-8 -*-
"""v1.8.1 内嵌模块上的滚轮；v1.9.1 改为指针下长页直接滚，不再受选中状态影响。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class WheelContextV172Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v172_")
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

    def wheel_at(self, local, delta, modifiers=Qt.KeyboardModifier.NoModifier):
        canvas = self.win.canvas
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def test_wheel_scrolls_the_long_page_under_pointer_and_its_child_without_selection_gate(self):
        a, b = MOD.build_item("base_scroll")[0], MOD.build_item("base_scroll")[0]
        a["frame"].update({"x": 150, "y": 170})
        b["frame"].update({"x": 760, "y": 170})
        a["props"]["scrollY"] = 0
        b["props"]["scrollY"] = 0
        for page in (a, b):
            page["props"]["content"] = "\n".join(f"滚轮线性测试第 {i} 行" for i in range(40))
        child = MOD.build_item("base_shape")[0]
        child.update({"parentId": a["id"], "name": "长页内圆形"})
        child["frame"].update({"x": 80, "y": 80, "width": 130, "height": 130})
        unrelated = MOD.build_item("base_shape")[0]
        unrelated["frame"].update({"x": 80, "y": 650})
        self.load([a, child, b, unrelated], [child["id"]])
        canvas, store = self.win.canvas, self.win.store
        # 真正悬停在子模块上：父页按指针移动，不缩放，也不滚别的长页。
        local = canvas._child_widget_transform(store.node(child["id"])).map(QPointF(65, 65))
        zoom = canvas.zoom
        self.wheel_at(local, -120)
        first = store.node(a["id"])["props"]["scrollY"]
        self.assertGreater(first, 0)
        self.assertEqual(store.node(b["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.zoom, zoom)
        self.assertEqual(store.selection, [child["id"]])
        # 子模块被滚走之后，悬停父页空白正文仍可继续滚，不必再点父页。
        mid = canvas.doc_to_widget(QPointF(150 + a["frame"]["width"] / 2, 170 + a["frame"]["height"] / 2))
        self.wheel_at(mid, -120)
        self.assertGreater(store.node(a["id"])["props"]["scrollY"], first)
        self.assertEqual(canvas.zoom, zoom)
        # Ctrl 仍始终缩放，不动滚动位置。
        before = store.node(a["id"])["props"]["scrollY"]
        self.wheel_at(mid, 120, Qt.KeyboardModifier.ControlModifier)
        self.assertGreater(canvas.zoom, zoom)
        self.assertEqual(store.node(a["id"])["props"]["scrollY"], before)
        zoom = canvas.zoom
        # 选中的是另一张长页时，悬停 A 也只滚指针下的 A，不滚 B、不改选、不缩放。
        store.set_selection([b["id"]])
        self.pump(3)
        self.wheel_at(mid, -120)
        self.assertGreater(store.node(a["id"])["props"]["scrollY"], before)
        self.assertEqual(store.node(b["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.zoom, zoom)
        self.assertEqual(store.selection, [b["id"]])
        # 悬停 B 只滚 B，不碰 A。
        a_before_b = store.node(a["id"])["props"]["scrollY"]
        b_mid = canvas.doc_to_widget(QPointF(760 + b["frame"]["width"] / 2, 170 + b["frame"]["height"] / 2))
        self.wheel_at(b_mid, -120)
        self.assertGreater(store.node(b["id"])["props"]["scrollY"], 0)
        self.assertEqual(store.node(a["id"])["props"]["scrollY"], a_before_b)
        # 选中长页外的普通形状也不会给指针下的长页加回选中门槛。
        store.set_selection([unrelated["id"]])
        self.pump(3)
        zoom = canvas.zoom
        self.wheel_at(mid, -120)
        self.assertGreater(store.node(a["id"])["props"]["scrollY"], a_before_b)
        self.assertEqual(canvas.zoom, zoom)
        self.assertEqual(store.selection, [unrelated["id"]])

    def test_repeated_wheels_over_embedded_shape_reach_true_bottom_without_reselecting(self):
        page = MOD.build_item("base_scroll")[0]
        page["frame"].update({"x": 220, "y": 150, "width": 430, "height": 330})
        page["props"]["scrollY"] = 0
        page["props"]["content"] = ""
        # 大形状的下半部在视口外，中心从开始到滚到底始终可见；可以一直把指针放在形状上滚动。
        shape = MOD.build_item("base_shape")[0]
        shape.update({"parentId": page["id"], "name": "底部大形状"})
        shape["frame"].update({"x": 50, "y": 80, "width": 240, "height": 330})
        # 截图对应的情况：外框八个手柄属于长页本身（显示选中），形状只是内嵌子模块。
        self.load([page, shape], [page["id"]])
        canvas, store = self.win.canvas, self.win.store
        children = [store.node(shape["id"])]
        f = page["frame"]
        metrics = DocumentRenderer.scroll_metrics(store.node(page["id"])["props"], QRectF(0, 0, f["width"], f["height"]), children)
        self.assertGreater(metrics["max_scroll"], 100)
        previous = 0.0
        for _ in range(40):
            child = store.node(shape["id"])
            local = canvas._child_widget_transform(child).map(QPointF(child["frame"]["width"] / 2, child["frame"]["height"] / 2))
            zoom = canvas.zoom
            self.wheel_at(local, -120)
            current = store.node(page["id"])["props"]["scrollY"]
            self.assertGreaterEqual(current, previous)
            self.assertEqual(canvas.zoom, zoom)
            self.assertEqual(store.selection, [page["id"]])
            previous = current
            if current >= metrics["max_scroll"] - 0.01:
                break
        self.assertAlmostEqual(previous, metrics["max_scroll"], places=2)
        # 到最底后继续滚不会越过边界或变成缩放；父页始终保持选中。
        local = canvas._child_widget_transform(store.node(shape["id"])).map(QPointF(120, 165))
        zoom = canvas.zoom
        self.wheel_at(local, -120)
        self.assertAlmostEqual(store.node(page["id"])["props"]["scrollY"], metrics["max_scroll"], places=2)
        self.assertEqual(canvas.zoom, zoom)
        self.assertEqual(store.selection, [page["id"]])


if __name__ == "__main__":
    unittest.main()
