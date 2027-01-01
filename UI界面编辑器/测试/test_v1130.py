# -*- coding: utf-8 -*-
"""v1.13.0 回归：Alt 拉出可保留、可调整的框，只选中被完整包住的模块/完整组合。"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from app import catalog as C
from app import model as M
from app.canvas import HANDLE_DIRS
from test_ui import GuiCase


def _node(name: str, x: float, y: float, width: float, height: float, **extra) -> dict:
    node = C.create_node("shape", {"name": name, "frame": {"x": x, "y": y, "width": width, "height": height}})
    node.update(extra)
    return node


class EnclosedSelectionModelV1130Tests(unittest.TestCase):
    def setUp(self):
        self.doc = M.normalise_document(M.create_blank_document("完整框入模型测试"))
        self.bounds = {"x": 100, "y": 100, "width": 400, "height": 300}

    def add(self, name, x, y, width, height, **extra):
        node = _node(name, x, y, width, height, **extra)
        self.doc["nodes"].append(node)
        return node

    def test_partial_edge_and_rotated_bounds_are_not_enclosed_but_exact_boundary_is(self):
        inside = self.add("完整在内", 120, 130, 80, 40)
        exact = self.add("刚好贴四边", 100, 100, 40, 40)
        right_exact = self.add("右边刚好齐平", 460, 180, 40, 40)
        partial_right = self.add("右边部分越界", 460, 250, 60, 40)
        touch_outside = self.add("仅在右边界之外相贴", 500, 300, 40, 40)
        partial_top = self.add("上边部分越界", 180, 80, 40, 30)
        rotated_inside = self.add("旋转后完整在内", 330, 155, 60, 30, rotation=45)
        rotated_partial = self.add("未旋转时在内旋转后越顶", 310, 100, 80, 40, rotation=45)
        hidden = self.add("隐藏的完整模块", 130, 200, 40, 30, visible=False)
        locked = self.add("锁定的完整模块", 150, 210, 40, 30, locked=True)
        page = C.create_node("scroll", {"name": "长页父级", "frame": {"x": 0, "y": 0, "width": 800, "height": 600}})
        self.doc["nodes"].append(page)
        child = self.add("长页内嵌子模块", 130, 130, 30, 30, parentId=page["id"])
        got = M.fully_enclosed_top_level_ids(self.doc, self.bounds)
        self.assertEqual(set(got), {inside["id"], exact["id"], right_exact["id"], rotated_inside["id"], locked["id"]})
        self.assertNotIn(hidden["id"], got)
        self.assertNotIn(child["id"], got)
        self.assertNotIn(page["id"], got)
        self.assertEqual([n["id"] for n in self.doc["nodes"] if n["id"] in got],
                         [n["id"] for n in self.doc["nodes"] if n["id"] in set(got)])
        # 不修改文档，不写 groupId/位置等字段。
        self.assertNotIn("groupId", inside)

    def test_group_is_atomic_and_requires_every_member_fully_enclosed(self):
        complete_a = self.add("完整组甲", 140, 140, 60, 30)
        complete_b = self.add("完整组乙", 260, 140, 50, 30)
        partial_a = self.add("残缺组完整成员", 300, 260, 60, 30)
        partial_b = self.add("残缺组越界成员", 480, 260, 40, 30)
        alone_inside = self.add("普通完整模块", 130, 300, 40, 30)
        g_complete = M.group_nodes(self.doc, [complete_a["id"], complete_b["id"]])
        g_partial = M.group_nodes(self.doc, [partial_a["id"], partial_b["id"]])
        got = M.fully_enclosed_top_level_ids(self.doc, self.bounds)
        self.assertEqual(set(got), {complete_a["id"], complete_b["id"], alone_inside["id"]})
        # partial_a 自己完全在内，但同组 partial_b 在外：整组不选中，不能由 store 再自动补进。
        self.assertNotIn(partial_a["id"], got)
        self.assertNotIn(partial_b["id"], got)
        self.assertNotEqual(g_complete, g_partial)
        self.assertEqual(self.doc["nodes"][0].get("groupId"), g_complete)


class PersistentSelectionFrameGuiV1130Tests(GuiCase):
    preload_example = None

    def setUp(self):
        super().setUp()
        self.replace_with_blank("Alt 保留框选择")
        self.anchor = _node("起点·按钮底", 130, 130, 60, 30)
        self.inside = _node("完整模块", 130, 200, 80, 40)
        self.group_a = _node("完整组·图标", 230, 200, 70, 30)
        self.group_b = _node("完整组·文字", 310, 200, 70, 30)
        self.partial_group_a = _node("残缺组·完整成员", 200, 280, 70, 30)
        self.partial_group_b = _node("残缺组·越界成员", 495, 280, 70, 30)
        self.background = _node("背景只碰到一部分", 160, 180, 500, 120)
        self.edge = _node("只碰到右边框", 495, 140, 60, 40)
        self.nodes = [self.anchor, self.inside, self.group_a, self.group_b, self.partial_group_a,
                      self.partial_group_b, self.background, self.edge]

        def add_and_group(doc):
            doc["nodes"].extend(self.nodes)
            M.group_nodes(doc, [self.group_a["id"], self.group_b["id"]])
            M.group_nodes(doc, [self.partial_group_a["id"], self.partial_group_b["id"]])

        self.win.store.mutate(add_and_group, "添加框选测试模块", selection=[], reason="structure")
        self.win.canvas.fit_to_view()
        self.win.canvas.set_snap_enabled(False)
        self.pump(4)
        self.cv = self.win.canvas
        self.expected_all = {self.anchor["id"], self.inside["id"], self.group_a["id"], self.group_b["id"]}

    def point(self, x, y):
        return self.cv.doc_to_widget(QPointF(x, y)).toPoint()

    def _drag_mouse(self, start, end, modifiers=Qt.KeyboardModifier.NoModifier, steps=6):
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, modifiers, start)
        self.pump(1)
        for k in range(1, steps + 1):
            QTest.mouseMove(self.cv, start + (end - start) * k / steps)
            self.pump(1)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        self.pump(3)

    def test_alt_draw_stays_after_release_and_resizing_reselects_only_complete_modules(self):
        # 先选中 anchor，再从画布空白处按住 Alt 拉框：新框从空选区开始计算。
        self.win.store.set_selection([self.anchor["id"]])
        self.pump(2)
        self.assertIn("e", self.cv._handle_centers(self.win.store.node(self.anchor["id"])))
        before = {node["id"]: copy.deepcopy(node["frame"]) for node in self.win.store.doc["nodes"]}
        start_widget = self.point(110, 110)
        # 使用精确文档点重建整数像素，避免坐标四舍五入影响边距。
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, start_widget)
        self.pump(1)
        self.assertEqual(self.cv.drag.get("mode"), "selection_frame")
        self.assertEqual(self.win.store.selection, [])
        end_widget = self.point(525, 335)
        for k in range(1, 7):
            QTest.mouseMove(self.cv, start_widget + (end_widget - start_widget) * k / 6)
            self.pump(1)
        # 拖动中已经实时只选中完整包住的：anchor/inside/完整组；部分相交背景、边缘、残缺组都不选。
        self.assertEqual(set(self.win.store.selection), self.expected_all)
        self.assertIsNotNone(self.cv.selection_frame)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end_widget)
        self.pump(4)
        self.assertIsNotNone(self.cv.selection_frame)
        self.assertEqual(set(self.win.store.selection), self.expected_all)
        self.assertEqual({id: self.win.store.node(id)["frame"] for id in before}, before)
        # 松开后画框仍在，并真的有八个可命中的缩放手柄；绘制不报错。
        centers = self.cv._selection_frame_handle_centers()
        self.assertEqual(set(centers), set(HANDLE_DIRS))
        for direction, center in centers.items():
            self.assertEqual(self.cv._selection_frame_handle_at(center), direction)
        self.assertFalse(self.cv.grab().toImage().isNull())
        region = self.cv._march_region()
        self.assertTrue(region.contains(centers["se"].toPoint()))
        # 缩小框的右边：anchor 与 inside 仍完整；完整组只留下部分成员，因此整组取消；
        # 残缺组仍不全；贴着原右边界的 edge 仍在框外。保存的框没有消失。
        east = centers["e"]
        new_right = self.cv.doc_to_widget(QPointF(220, self.cv.selection_frame.center().y())).toPoint()
        self._drag_mouse(east.toPoint(), new_right)
        self.assertIsNotNone(self.cv.selection_frame)
        self.assertAlmostEqual(self.cv.selection_frame.right(), 220, delta=2)
        self.assertEqual(set(self.win.store.selection), {self.anchor["id"], self.inside["id"]})
        # 再拉回右边：整组重新完整入框，恢复为四个完整单位成员。
        east2 = self.cv._selection_frame_handle_centers()["e"]
        back_right = self.cv.doc_to_widget(QPointF(525, self.cv.selection_frame.center().y())).toPoint()
        self._drag_mouse(east2.toPoint(), back_right)
        self.assertIsNotNone(self.cv.selection_frame)
        self.assertEqual(set(self.win.store.selection), self.expected_all)
        # Esc 退出保留框并沿用原有清空选区语义。
        QTest.keyClick(self.cv, Qt.Key.Key_Escape)
        self.pump(3)
        self.assertIsNone(self.cv.selection_frame)
        self.assertEqual(self.win.store.selection, [])

    def test_alt_click_without_drag_does_not_move_and_normal_click_can_dismiss_frame(self):
        # 在选中的 anchor 上只按 Alt 不拖：不移动、不新建框。
        self.win.store.set_selection([self.anchor["id"]])
        self.pump(2)
        original = copy.deepcopy(self.win.store.node(self.anchor["id"])["frame"])
        p = self.point(155, 145)
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, p)
        self.pump(1)
        self.assertEqual(self.cv.drag.get("mode"), "selection_frame")
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.AltModifier, p)
        self.pump(2)
        self.assertIsNone(self.cv.selection_frame)
        self.assertEqual(self.win.store.selection, [])
        self.assertEqual(self.win.store.node(self.anchor["id"])["frame"], original)
        # 正常拉出保留框后，普通左键点击空白处会退出框；不会残留旧范围。
        small_start, small_end = self.point(110, 110), self.point(390, 250)
        self._drag_mouse(small_start, small_end, Qt.KeyboardModifier.AltModifier)
        self.assertIsNotNone(self.cv.selection_frame)
        self.assertEqual(set(self.win.store.selection), {self.anchor["id"], self.inside["id"], self.group_a["id"], self.group_b["id"]})
        QTest.mouseClick(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self.point(50, 50))
        self.pump(3)
        self.assertIsNone(self.cv.selection_frame)
        self.assertIsNone(self.cv.marquee)
        self.assertEqual(self.win.store.selection, [])
        # 普通（不带 Alt）的临时框选仍是松开即消失，不会留下保留框。
        self._drag_mouse(self.point(55, 55), self.point(130, 125))
        self.assertIsNone(self.cv.marquee)
        self.assertIsNone(self.cv.selection_frame)


if __name__ == "__main__":
    unittest.main(verbosity=2)
