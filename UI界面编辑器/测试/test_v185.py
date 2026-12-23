# -*- coding: utf-8 -*-
"""v1.8.5：通过真实 Qt 窗口路由送滚轮，并兼容鼠标驱动只报告 X 轴增量。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qt_test_utils import get_app

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QCoreApplication
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow
from app.storage import Storage
from app import model as M
from app import modules as MOD


class PlatformWheelV185Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v185_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)
        page = MOD.build_item("mc_scroll")[0]
        page["frame"].update({"x": 180, "y": 120, "width": 652, "height": 386})
        page["props"].update({"title": "", "subtitle": "", "content": "", "scrollY": 0})
        top = MOD.build_item("lite_inset_bar")[0]
        top.update({"parentId": page["id"]})
        top["frame"].update({"x": 6, "y": 0, "width": 288, "height": 34})
        bottom = MOD.build_item("mc_slider")[0]
        bottom.update({"parentId": page["id"]})
        bottom["frame"].update({"x": 94, "y": 708, "width": 200, "height": 44})
        # 用户最新的草稿在滑块下面又加了一个形状：路径应继续走到它，而不是停在第一个露出的模块。
        extra = MOD.build_item("mc_slider")[0]
        extra.update({"parentId": page["id"]})
        extra["frame"].update({"x": 435, "y": 927, "width": 120, "height": 120})
        doc = M.create_blank_document()
        doc["nodes"] = [page, top, bottom, extra]
        self.page = page
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([page["id"]])
        self.win.inspector.set_mode("simple")
        self.pump(5)
        self.canvas = self.win.canvas
        self.canvas.set_zoom(1.0)
        # 真实窗口路由必须让指针位置确实落在画布内；不依赖空白文档遗留的视图原点。
        self.canvas.origin = QPointF(100, 100)
        self.canvas.update()
        self.pump(4)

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

    def window_point(self):
        self.assertTrue(self.win.isVisible())
        local = self.canvas._scroll_widget_transform(self.win.store.node(self.page["id"])).map(QPointF(170, 145))
        return QPointF(self.canvas.mapTo(self.win, local.toPoint()))

    def routed_wheel(self, angle=(0, -120), pixel=(0, 0)):
        QTest.wheelEvent(self.win.windowHandle(), self.window_point(), QPoint(*angle), QPoint(*pixel),
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate)
        self.pump(3)
        return self.win.store.node(self.page["id"])["props"]["scrollY"]

    def test_platform_routed_vertical_wheel_continues_in_both_directions(self):
        # 不再手工构造/直接 sendEvent 给 Canvas：走 QWindow 的真实命中和事件路由。
        self.assertEqual(self.routed_wheel(), 394.0)
        self.assertEqual(self.routed_wheel(), 436.0)
        self.assertEqual(self.routed_wheel(), 478.0)
        self.assertEqual(self.routed_wheel((0, 120)), 436.0)
        self.assertEqual(self.routed_wheel((0, 120)), 394.0)
        self.assertEqual(self.routed_wheel((0, 120)), 0.0)
        self.assertEqual(self.win.store.selection, [self.page["id"]])
        self.assertEqual(self.canvas.zoom, 1.0)
        frame = self.win.store.node(self.page["id"])["frame"]
        self.assertEqual((frame["x"], frame["y"], frame["width"], frame["height"]), (180, 120, 652, 386))

    def x_axis_wheel(self, angle=(0, 0), pixel=(0, 0)):
        # Qt 的窗口路由把纯横向增量当横向滚轮，且全零 angleDelta 的纯像素事件不路由。
        # 向量归一化在这里单独验证；真实纵向窗口路由已由上一条 QTest 用例覆盖。
        canvas = self.canvas
        local = canvas._scroll_widget_transform(self.win.store.node(self.page["id"])).map(QPointF(170, 145))
        event = QWheelEvent(local, QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(*angle), QPoint(*pixel),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)
        return self.win.store.node(self.page["id"])["props"]["scrollY"]

    def test_wheel_reported_only_on_x_axis_still_scrolls_the_page(self):
        self.assertEqual(self.x_axis_wheel(angle=(-120, 0)), 394.0)
        self.assertEqual(self.win.store.selection, [self.page["id"]])
        self.assertEqual(self.canvas.zoom, 1.0)
        self.assertEqual(self.x_axis_wheel(angle=(120, 0)), 0.0)
        # 高精度触摸板/滚轮可能是不到一格的小增量；连续几次也必须走出空白，而不是原地卡住。
        moved = [self.x_axis_wheel(pixel=(-15, 0)) for _ in range(4)]
        self.assertTrue(all(b > a for a, b in zip([0.0] + moved, moved)))
        self.assertEqual(moved[-1], 394.0)
        self.assertEqual(self.x_axis_wheel(angle=(120, 0)), 0.0)
        self.assertEqual(self.canvas.zoom, 1.0)


if __name__ == "__main__":
    unittest.main()
