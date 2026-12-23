# -*- coding: utf-8 -*-
"""v1.9.1：滚轮直接按屏幕像素线性滚动，不吸附、不要求预选，真实画面逐像素验证。"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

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


class DirectWheelV191Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v191_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(10)
        QTest.qWait(80)
        self.pump(3)

    def tearDown(self):
        try:
            self.win._set_preview(False)
            self.win.canvas.set_scroll_edit_mode(None)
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

    def load_user_page(self):
        """复刻用户草稿的尺寸和 28×20 重复格纹，但不读取也不改真实用户数据。"""
        page = MOD.build_item("mc_scroll")[0]
        page["name"] = "原版长页"
        page["frame"].update({"x": 312, "y": 92, "width": 1296, "height": 896})
        page["props"].update({"title": "", "subtitle": "", "content": "", "scrollY": 0,
                               "scrollbarWidth": 20, "contentOpacity": 100, "backgroundOpacity": 100})
        slot = MOD.build_item("mc_slot")[0]
        slot.update({"parentId": page["id"], "name": "原版凹槽物品格"})
        slot["frame"].update({"x": 8.926, "y": 116, "width": 1215, "height": 1701})
        slot["props"]["slotGrid"] = {"rows": 28, "cols": 20, "gap": 0, "fixedSize": True,
                                     "cellWidth": 60.75, "cellHeight": 60.75}
        label = MOD.build_item("base_label")[0]
        label.update({"parentId": page["id"], "name": "文本"})
        label["frame"].update({"x": 456, "y": 0, "width": 320, "height": 108.881})
        label["props"].update({"text": "9178", "fontSize": 65})
        doc = M.create_blank_document()
        doc["nodes"] = [page, slot, label]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([])
        self.win.inspector.set_mode("simple")
        self.pump(6)
        self.page, self.slot, self.label = page, slot, label
        self.canvas = self.win.canvas
        return page, slot, label

    def set_view(self, zoom, origin=(0, 0)):
        canvas = self.canvas
        canvas.set_zoom(zoom)
        canvas.fit_mode = False
        canvas.origin = QPointF(*origin)
        canvas._clamp_origin()
        canvas.update()
        self.pump(3)

    def wheel(self, local, *, angle_y=0, pixel_y=0, pixel_x=0, modifiers=Qt.KeyboardModifier.NoModifier,
              inverted=False, angle_x=0):
        canvas = self.canvas
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(QPointF(local).toPoint())),
                            QPoint(pixel_x, pixel_y), QPoint(angle_x, angle_y),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, inverted)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def scroll_y(self):
        return self.win.store.node(self.page["id"])["props"]["scrollY"]

    def bounds(self):
        node = self.win.store.node(self.page["id"])
        f = node["frame"]
        return DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, f["width"], f["height"]),
                                                M.scroll_children(self.win.store.doc, node["id"]))

    def pointer_inside_page(self, local_x=650.0, local_y=450.0):
        return self.canvas._scroll_widget_transform(self.win.store.node(self.page["id"])).map(QPointF(local_x, local_y))

    @staticmethod
    def best_image_shift(before, after, dy_range=range(110, 131)):
        """在整页格纹内部逐点比较：after(x,y) 应与 before(x,y+位移) 相同。"""
        samples = [(x, y) for x in range(220, 780, 9) for y in range(140, 490, 6)]
        scores = []
        for dy in dy_range:
            total = 0
            for x, y in samples:
                a, b = before.pixel(x, y + dy), after.pixel(x, y)
                total += (abs(((a >> 16) & 255) - ((b >> 16) & 255))
                          + abs(((a >> 8) & 255) - ((b >> 8) & 255))
                          + abs((a & 255) - (b & 255)))
            scores.append((total, dy))
        return min(scores)[1]

    def test_one_notch_moves_user_grid_exactly_120_screen_pixels_without_preselecting(self):
        page, slot, _label = self.load_user_page()
        canvas, store = self.canvas, self.win.store
        self.assertEqual(store.selection, [])
        self.set_view(0.521)
        pointer = self.pointer_inside_page()
        self.assertTrue(canvas.rect().contains(pointer.toPoint()))
        first_bounds = self.bounds()
        self.assertEqual((first_bounds["max_scroll"], first_bounds["offset"]), (949.0, 0.0))
        before = canvas.grab().toImage()
        child_before = canvas._child_widget_transform(slot).map(QPointF(600, 200))
        frame_before = copy.deepcopy(store.node(page["id"])["frame"])
        # 不选中任何节点：指针悬停在长页上，一格向下就是整整 120 个屏幕像素。
        self.wheel(pointer, angle_y=-120)
        expected_scroll = 120.0 / 0.521
        self.assertAlmostEqual(self.scroll_y(), expected_scroll, places=7)
        self.assertEqual(store.selection, [])
        self.assertEqual(canvas.zoom, 0.521)
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        self.assertEqual(store.past, [])
        child_after = canvas._child_widget_transform(store.node(slot["id"])).map(QPointF(600, 200))
        self.assertAlmostEqual(child_before.y() - child_after.y(), 120.0, delta=0.03)
        # 不只是 scrollY：真实窗口绘制的格纹整体上移 120px，最佳匹配位移必须正好是 120。
        after = canvas.grab().toImage()
        self.assertEqual(self.best_image_shift(before, after), 120)
        # 周期 60.75px 的格纹在 0.521 缩放下约 31.65px；120px 不是格纹周期的整数倍，
        # 不会出现“数值变了但画面看起来一模一样”的旧错觉。
        period = 60.75 * 0.521
        self.assertGreater(abs(120.0 / period - round(120.0 / period)), 0.15)
        # 同一次连续滚动仍只产出一条可撤销步骤；滑块与文本一起按真实偏移移动。
        moved = self.bounds()
        travel = first_bounds["track"].height() - first_bounds["thumb"].height()
        self.assertAlmostEqual(moved["thumb"].top() - first_bounds["thumb"].top(),
                               travel * expected_scroll / first_bounds["max_scroll"], places=2)
        self.wheel(pointer, angle_y=-120)
        self.assertAlmostEqual(self.scroll_y(), 2 * expected_scroll, places=7)
        self.assertEqual(store.past, [])
        store.finish_edit()
        self.assertEqual(len(store.past), 1)
        self.assertEqual(store.undo_label, "滚动长页内容")
        store.undo()
        self.pump(4)
        self.assertEqual(self.scroll_y(), 0.0)
        self.assertEqual(store.selection, [])
        self.assertEqual(canvas.zoom, 0.521)

    def test_wheel_hover_gate_does_not_steal_scrollbar_clicks_from_top_modules_or_handles(self):
        page, _slot, _label = self.load_user_page()
        canvas, store = self.canvas, self.win.store
        self.set_view(0.521)
        # 一张未选中的长页上方，压着另一个已选中的顶层模块；其内部与长页滚动条相交。
        overlay = MOD.build_item("base_button")[0]
        overlay["name"] = "滚动条上的已选按钮"
        overlay["frame"].update({"x": page["frame"]["x"] + 1240, "y": page["frame"]["y"] + 200,
                                 "width": 110, "height": 140})
        store.mutate(lambda doc: doc["nodes"].append(copy.deepcopy(overlay)), "添加覆盖按钮", reason="structure")
        store.set_selection([overlay["id"]])
        self.pump(4)
        bar = self.bounds()["track"]
        track = canvas._scroll_widget_transform(store.node(page["id"])).mapRect(bar)
        button = canvas.frame_to_widget(store.node(overlay["id"])["frame"])
        overlap = track.intersected(button)
        self.assertFalse(overlap.isEmpty())
        point = overlap.center().toPoint()
        self.assertEqual(canvas._hit_node(point), overlay["id"])
        # 未选中长页不能劫持覆盖物上的点击，也不能把正常拖模块变成拖滚动条。
        self.assertIsNone(canvas._scrollbar_hit(point))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        self.pump(3)
        self.assertEqual(canvas.drag and canvas.drag.get("mode"), "move")
        self.assertEqual(store.selection, [overlay["id"]])
        self.assertEqual(self.scroll_y(), 0.0)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
        self.pump(3)
        # 鼠标在未选中长页上移动时，滚动条命中必须在昂贵排版前返回（不白算整页 scroll_metrics）。
        inside = self.pointer_inside_page()
        with patch.object(DocumentRenderer, "scroll_metrics", wraps=DocumentRenderer.scroll_metrics) as metrics:
            self.assertIsNone(canvas._scrollbar_hit(inside))
            self.assertEqual(metrics.call_count, 0)
        # 滚轮本身不受影响，仍可直接滚这张未选中的长页。
        self.wheel(inside, angle_y=-120)
        self.assertAlmostEqual(self.scroll_y(), 120.0 / 0.521, places=7)
        # 选中页本身后，原滚动条拖拽入口仍在；命中逻辑与普通滚轮的宽门槛互不混用。
        store.set_selection([page["id"]])
        self.pump(3)
        self.assertIsNotNone(canvas._scrollbar_hit(point))

    def test_subnotch_angles_and_touchpad_pixels_accumulate_without_rounding_or_snapping(self):
        page, _slot, _label = self.load_user_page()
        store, canvas = self.win.store, self.canvas
        store.mutate(lambda doc: M.get_node(doc, page["id"])["props"].__setitem__("scrollY", 100.0),
                     "设置滚动测试起点", reason="property")
        self.pump(3)
        self.set_view(0.521)
        pointer = self.pointer_inside_page()
        start = 100.0
        # 五个向下、各3屏幕像素的高精度事件，总位移严格等于15px换算值，不能四舍五入到整数或两位小数。
        for index in range(1, 6):
            self.wheel(pointer, pixel_y=-3)  # 与 Qt 约定一致：负的原始 pixelDelta 是向下。
            self.assertAlmostEqual(self.scroll_y(), start + index * 3.0 / 0.521, places=8)
        for _ in range(5):
            self.wheel(pointer, pixel_y=3)
        self.assertAlmostEqual(self.scroll_y(), start, places=8)
        # 四个不到一格的 30 角度单位 = 一个完整标准格 = 120 屏幕px；途中每次都实际前进。
        previous = self.scroll_y()
        for _ in range(4):
            self.wheel(pointer, angle_y=-30)
            self.assertAlmostEqual(self.scroll_y() - previous, 30.0 / 0.521, places=8)
            previous = self.scroll_y()
        self.assertAlmostEqual(self.scroll_y(), start + 120.0 / 0.521, places=7)
        self.wheel(pointer, angle_y=120)
        self.assertAlmostEqual(self.scroll_y(), start, places=7)
        self.assertEqual(canvas.zoom, 0.521)

    def test_wheel_returns_through_same_intervals_and_never_zooms_at_ends(self):
        page, _slot, _label = self.load_user_page()
        canvas, store = self.canvas, self.win.store
        self.set_view(0.521)
        pointer = self.pointer_inside_page()
        step = 120.0 / 0.521
        # 向下四次都在真实线性位置，不提前吸附到底。
        for index in range(1, 5):
            self.wheel(pointer, angle_y=-120)
            self.assertAlmostEqual(self.scroll_y(), index * step, places=7)
        # 第五次才碰到真实底部 949；之后继续向下既不越界，也不突然缩放。
        self.wheel(pointer, angle_y=-120)
        self.assertEqual(self.scroll_y(), 949.0)
        self.assertEqual(canvas.zoom, 0.521)
        self.wheel(pointer, angle_y=-120)
        self.assertEqual(self.scroll_y(), 949.0)
        self.assertEqual(canvas.zoom, 0.521)
        # 反向第一格就从底退回同样 120 屏幕px，不跳过任何空白或模块。
        self.wheel(pointer, angle_y=120)
        self.assertAlmostEqual(self.scroll_y(), 949.0 - step, places=7)
        self.assertEqual(canvas.zoom, 0.521)
        for _ in range(8):
            self.wheel(pointer, angle_y=120)
        self.assertEqual(self.scroll_y(), 0.0)
        self.wheel(pointer, angle_y=120)
        self.assertEqual(self.scroll_y(), 0.0)
        self.assertEqual(canvas.zoom, 0.521)

    def test_layout_wheel_pans_by_exact_screen_pixels_and_ctrl_wheel_still_zooms(self):
        page, _slot, _label = self.load_user_page()
        canvas, store = self.canvas, self.win.store
        store.mutate(lambda doc: M.get_node(doc, page["id"])["props"].__setitem__("scrollY", 300.0),
                     "设置预览位置", reason="property")
        self.pump(4)
        history_before = len(store.past)
        canvas.set_scroll_edit_mode(page["id"])
        self.pump(4)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        canvas.set_zoom(0.521)
        canvas.fit_mode = False
        canvas.origin = QPointF(100, 100)
        canvas._clamp_origin()
        canvas.update()
        self.pump(3)
        before_origin, before_doc = QPointF(canvas.origin), copy.deepcopy(store.doc)
        pointer = QPointF(canvas.rect().center())
        self.wheel(pointer, angle_y=-120)
        self.assertEqual((canvas.origin.x(), canvas.origin.y()), (100, -20))
        self.assertEqual(canvas.zoom, 0.521)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(store.doc, before_doc)
        # 高精度屏幕像素同样原样平移编辑视区，不改预览位置，不进入撤销历史。
        self.wheel(pointer, pixel_y=-16)  # 原始负 pixelDelta：继续向下，内容再上移16px。
        self.assertEqual((canvas.origin.x(), canvas.origin.y()), (100, -36))
        self.wheel(pointer, pixel_y=16)
        self.assertEqual((canvas.origin.x(), canvas.origin.y()), (100, -20))
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(len(store.past), history_before)
        # 布局中的普通滚轮只平移；Ctrl+向上滚轮仍是放大并保持 scrollY/布局模式不变。
        zoom_before = canvas.zoom
        self.wheel(pointer, angle_y=120, modifiers=Qt.KeyboardModifier.ControlModifier)
        self.assertAlmostEqual(canvas.zoom, zoom_before * 1.13, places=6)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(canvas.scroll_edit_id, page["id"])

    def test_ctrl_zoom_orientation_and_outside_wheel_are_unchanged(self):
        _page, _slot, _label = self.load_user_page()
        canvas, store = self.canvas, self.win.store
        self.set_view(0.521)
        pointer = self.pointer_inside_page()
        # Ctrl+滚轮向上是放大，不是缩小；长页位置和未选中状态都不变。
        self.wheel(pointer, angle_y=120, modifiers=Qt.KeyboardModifier.ControlModifier)
        self.assertAlmostEqual(canvas.zoom, 0.521 * 1.13, places=6)
        self.assertEqual(self.scroll_y(), 0.0)
        self.assertEqual(store.selection, [])
        self.assertEqual(store.past, [])
        # Ctrl+滚轮向下缩回。普通滚轮在长页外仍是原画布缩放，不会误滚远处的页。
        self.wheel(pointer, angle_y=-120, modifiers=Qt.KeyboardModifier.ControlModifier)
        self.assertAlmostEqual(canvas.zoom, 0.521, places=6)
        outside = QPointF(20, 20)
        self.assertIsNone(canvas._scroll_node_at_widget(outside))
        self.wheel(outside, angle_y=-120)
        self.assertLess(canvas.zoom, 0.521)
        self.assertEqual(self.scroll_y(), 0.0)
        # 普通滚轮在页内才按屏幕像素滚动；自然滚动的事件方向也按同一有向像素归一。
        zoom_now = canvas.zoom
        point = QPointF(20, 300)
        if canvas._scroll_node_at_widget(point) is None:
            point = self.pointer_inside_page()
        self.wheel(point, pixel_y=20, inverted=True)  # inverted：原始正像素代表向下。
        self.assertAlmostEqual(self.scroll_y(), 20.0 / zoom_now, places=7)
        self.assertEqual(canvas.zoom, zoom_now)


if __name__ == "__main__":
    unittest.main()
