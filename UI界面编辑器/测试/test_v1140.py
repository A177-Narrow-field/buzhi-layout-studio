# -*- coding: utf-8 -*-
"""v1.14.0 回归：组内成员单独编辑（不拆组）与图层面板搜索/自动定位。"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QPushButton

from app import catalog as C
from app import model as M
from app import modules as MOD
from app.state import EditorStore
from test_ui import GuiCase


def _shape(name, x, y, width, height, fill="#123456"):
    return C.create_node("shape", {"name": name, "frame": {"x": x, "y": y, "width": width, "height": height},
                                   "style": {"fill": fill}})


def _label(name, x, y, width, height, text):
    return C.create_node("label", {"name": name, "frame": {"x": x, "y": y, "width": width, "height": height},
                                   "props": {"text": text}})


class SoloGroupMemberStoreV1140Tests(unittest.TestCase):
    def setUp(self):
        self.bg = _shape("按钮底", 100, 100, 150, 50)
        self.word = _label("按钮字", 135, 113, 80, 25, "开始")
        self.other = _shape("其它块", 400, 100, 60, 40)
        self.doc = M.normalise_document(M.create_blank_document("单独编辑状态测试"))
        self.doc["nodes"] = [self.bg, self.word, self.other]
        self.gid = M.group_nodes(self.doc, [self.bg["id"], self.word["id"]])
        self.store = EditorStore(self.doc)

    def test_solo_member_is_single_selection_keeps_group_and_exits_to_whole_group(self):
        # 默认整组行为不变。
        self.store.set_selection([self.bg["id"]])
        self.assertEqual(set(self.store.selection), {self.bg["id"], self.word["id"]})
        self.assertIsNone(self.store.solo_group_member)
        # 进入单独编辑：只选一个成员，不移动、不拆组、不改任何数据。
        before = copy.deepcopy(self.store.doc)
        self.assertTrue(self.store.edit_group_member(self.word["id"]))
        self.assertEqual(self.store.solo_group_member, self.word["id"])
        self.assertEqual(self.store.selection, [self.word["id"]])
        self.assertEqual([n["id"] for n in self.store.selected_nodes()], [self.word["id"]])
        self.assertEqual(self.store.doc, before)
        self.assertEqual([n.get("groupId") for n in M.group_members(self.store.doc, self.gid)], [self.gid, self.gid])
        self.assertFalse(self.store.edit_group_member(self.word["id"]))
        self.assertFalse(self.store.edit_group_member(self.other["id"]))
        self.assertEqual(self.store.solo_group_member, self.word["id"])
        # 在单独编辑里改属性/移动只改这个成员；退出后仍是同一个完整组合。
        self.store.live_edit(lambda doc: M.get_node(doc, self.word["id"])["props"].update({"text": "单独改了"}), reason="property")
        self.store.live_edit(lambda doc: M.nudge_nodes(doc, list(self.store.selection), 7, 3), reason="geometry")
        self.store.finish_edit()
        self.assertEqual(self.store.node(self.word["id"])["props"]["text"], "单独改了")
        self.assertEqual(self.store.node(self.word["id"])["frame"]["x"], self.word["frame"]["x"] + 7)
        self.assertEqual(self.store.node(self.bg["id"])["frame"], before["nodes"][0]["frame"])
        self.assertEqual(self.store.node(self.bg["id"]).get("groupId"), self.gid)
        self.assertTrue(self.store.exit_group_member_edit())
        self.assertIsNone(self.store.solo_group_member)
        self.assertEqual(set(self.store.selection), {self.bg["id"], self.word["id"]})
        self.assertEqual(set(n["id"] for n in M.group_members(self.store.doc, self.gid)), {self.bg["id"], self.word["id"]})
        # 普通 set_selection / 清空 / load 都会退出单独模式；正常点任一成员仍是整组。
        self.store.edit_group_member(self.bg["id"])
        self.store.set_selection([self.other["id"]])
        self.assertIsNone(self.store.solo_group_member)
        self.assertEqual(self.store.selection, [self.other["id"]])
        self.store.set_selection([self.bg["id"]])
        self.assertEqual(set(self.store.selection), {self.bg["id"], self.word["id"]})
        self.store.edit_group_member(self.word["id"])
        self.store.set_selection([])
        self.assertIsNone(self.store.solo_group_member)
        self.assertEqual(self.store.selection, [])

    def test_undo_of_solo_edit_restores_member_and_returns_selection_to_group(self):
        self.store.edit_group_member(self.word["id"])
        self.store.live_edit(lambda doc: M.get_node(doc, self.word["id"])["props"].update({"text": "临时"}), reason="property")
        self.store.finish_edit()
        self.assertEqual(self.store.node(self.word["id"])["props"]["text"], "临时")
        self.assertTrue(self.store.undo())
        self.assertIsNone(self.store.solo_group_member)
        self.assertEqual(set(self.store.selection), {self.bg["id"], self.word["id"]})
        self.assertEqual(self.store.node(self.word["id"])["props"]["text"], "开始")
        self.assertEqual(self.store.node(self.bg["id"]).get("groupId"), self.gid)
        self.assertTrue(self.store.redo())
        self.assertIsNone(self.store.solo_group_member)
        self.assertEqual(self.store.node(self.word["id"])["props"]["text"], "临时")
        self.assertEqual(self.store.node(self.bg["id"]).get("groupId"), self.gid)


class SoloAndLayerSearchGuiV1140Tests(GuiCase):
    preload_example = None

    def setUp(self):
        super().setUp()
        self.replace_with_blank("组内单独编辑与图层搜索")
        self.bg = _shape("按钮底", 200, 230, 170, 50, "#123456")
        self.word = _label("按钮文字", 240, 243, 90, 26, "开始任务")
        self.other = _shape("其它块", 200, 360, 70, 36, "#654321")
        page = MOD.build_item("base_scroll")[0]
        page.update({"name": "任务长页"})
        page["frame"].update({"x": 600, "y": 110, "width": 320, "height": 230})
        self.page_id = page["id"]
        self.child = MOD.build_item("base_button")[0]
        self.child.update({"name": "页内确认按钮", "parentId": self.page_id})
        self.child["frame"].update({"x": 36, "y": 84, "width": 150, "height": 40})
        self.child["props"]["label"] = "确认"
        self.child_id = self.child["id"]

        def add(doc):
            doc["nodes"].extend([self.bg, self.word, self.other, page, self.child])
            M.group_nodes(doc, [self.bg["id"], self.word["id"]])

        self.win.store.mutate(add, "添加单独编辑与搜索测试模块", selection=[], reason="structure")
        self.group_id = self.win.store.node(self.bg["id"]).get("groupId")
        self.assertTrue(self.group_id)
        self.assertEqual(self.win.store.node(self.word["id"]).get("groupId"), self.group_id)
        self.win.canvas.fit_to_view()
        self.win.canvas.set_snap_enabled(False)
        self.pump(5)
        self.cv = self.win.canvas
        self.panel = self.win.layers_panel

    def _center(self, node_id):
        node = self.win.store.node(node_id)
        f = node["frame"]
        return self.cv.doc_to_widget(QPointF(f["x"] + f["width"] / 2, f["y"] + f["height"] / 2)).toPoint()

    def _visible_buttons(self):
        return [b.text() for b in self.win.inspector.findChildren(QPushButton) if b.isVisible()]

    def _member_buttons(self):
        return [b for b in self.win.inspector.findChildren(QPushButton) if b.property("groupMemberId")]

    def test_three_entry_points_enter_solo_and_inspector_can_return_to_whole_group(self):
        self.win.store.set_selection([self.bg["id"]])
        self.pump(3)
        self.assertEqual(self.win.inspector.header_title.text(), "组合 · 2 项")
        # 入口一：右侧组合面板直接列出可单独编辑的成员按钮。
        member_buttons = self._member_buttons()
        self.assertEqual({b.property("groupMemberId") for b in member_buttons}, {self.bg["id"], self.word["id"]})
        word_button = next(b for b in member_buttons if b.property("groupMemberId") == self.word["id"])
        self.assertIn("按钮文字", word_button.text())
        word_button.click()
        self.pump(3)
        self.assertEqual(self.win.store.solo_group_member, self.word["id"])
        self.assertEqual(self.win.store.selection, [self.word["id"]])
        self.assertEqual(self.win.inspector.current_id, self.word["id"])
        self.assertEqual(self.win.inspector.header_title.text(), "单独编辑")
        self.assertEqual(self.win.inspector.header_badge.text(), "组内成员")
        self.assertIn("完成单独编辑 · 返回整组", self._visible_buttons())
        # 返回按钮命令（完整/精简里都有）选回整组，groupId 不变。
        return_btn = next(b for b in self.win.inspector.findChildren(QPushButton) if b.text() == "完成单独编辑 · 返回整组")
        return_btn.click()
        self.pump(3)
        self.assertIsNone(self.win.store.solo_group_member)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.assertEqual(self.win.inspector.header_title.text(), "组合 · 2 项")
        # 入口二：画布右键命中的成员 → 单独编辑此成员（保留组合）。
        bg_only_point = self.cv.doc_to_widget(QPointF(self.bg["frame"]["x"] + 15, self.bg["frame"]["y"] + self.bg["frame"]["height"] / 2))
        menu = self.cv._make_context_menu(bg_only_point)
        edit_action = next(a for a in menu.actions() if a.text() == "单独编辑此成员（保留组合）")
        edit_action.trigger()
        self.pump(3)
        self.assertEqual(self.win.store.solo_group_member, self.bg["id"])
        self.assertEqual(self.win.store.selection, [self.bg["id"]])
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), self.group_id)
        # Esc 从单独编辑回到整组（不是直接清空）。
        QTest.keyClick(self.cv, Qt.Key.Key_Escape)
        self.pump(3)
        self.assertIsNone(self.win.store.solo_group_member)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.assertIsNotNone(self.win.store.node(self.bg["id"]).get("groupId"))
        # 入口三：真实双击成员进入单独编辑。
        QTest.mouseDClick(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self._center(self.word["id"]))
        self.pump(4)
        self.assertEqual(self.win.store.solo_group_member, self.word["id"])
        self.assertEqual(self.win.inspector.current_id, self.word["id"])

    def test_solo_member_can_be_edited_and_dragged_without_moving_other_member_or_breaking_group(self):
        before = {node_id: copy.deepcopy(self.win.store.node(node_id)["frame"])
                  for node_id in (self.bg["id"], self.word["id"], self.other["id"])}
        self.win.store.edit_group_member(self.word["id"])
        self.pump(4)
        self.assertEqual(self.win.inspector.current_id, self.word["id"])
        # 真实右侧属性编辑：只改这个 label 的正文，搭档模块和样式都不受影响。
        text_edit = next(b["widget"] for b in self.win.inspector.bindings if b["path"] == "props.text")
        text_edit.setPlainText("单独改字")
        text_edit.editingFinished.emit()
        self.pump(3)
        self.assertEqual(self.win.store.node(self.word["id"])["props"]["text"], "单独改字")
        self.assertEqual(self.win.store.node(self.bg["id"])["props"].get("label", ""), "")
        self.assertEqual(self.win.store.node(self.word["id"]).get("groupId"), self.group_id)
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), self.group_id)
        self.assertEqual(self.win.store.solo_group_member, self.word["id"])
        # 返整组后再单独编辑背景块；用面积更大的背景测试真实鼠标拖动。
        QTest.keyClick(self.cv, Qt.Key.Key_Escape)
        self.pump(3)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.win.store.edit_group_member(self.bg["id"])
        self.pump(4)
        self.assertEqual(self.win.inspector.current_id, self.bg["id"])
        # 拖动只移动当前成员；它的组合搭档与旁边其它模块都留在原处。
        start = self.cv.doc_to_widget(QPointF(self.bg["frame"]["x"] + 30, self.bg["frame"]["y"] + self.bg["frame"]["height"] / 2)).toPoint()
        zoom = self.cv.zoom
        delta = QPoint(round(24 * zoom), round(16 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        self.pump(1)
        self.assertEqual(self.cv.drag.get("mode"), "move")
        for k in range(1, 6):
            QTest.mouseMove(self.cv, start + QPoint(round(delta.x() * k / 5), round(delta.y() * k / 5)))
            self.pump(1)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + delta)
        self.pump(4)
        moved = self.win.store.node(self.bg["id"])["frame"]
        self.assertAlmostEqual(moved["x"] - before[self.bg["id"]]["x"], 24, delta=2)
        self.assertAlmostEqual(moved["y"] - before[self.bg["id"]]["y"], 16, delta=2)
        self.assertEqual(self.win.store.node(self.word["id"])["frame"], before[self.word["id"]])
        self.assertEqual(self.win.store.node(self.other["id"])["frame"], before[self.other["id"]])
        self.assertEqual(self.win.store.solo_group_member, self.bg["id"])
        self.assertEqual(self.win.inspector.current_id, self.bg["id"])
        self.assertEqual(self.win.store.node(self.word["id"]).get("groupId"), self.group_id)
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), self.group_id)
        # 撤销这次成员拖动：只恢复背景块并退出单独模式回整组；之前的文字编辑仍保留。
        self.win.store.undo()
        self.pump(4)
        self.assertEqual(self.win.store.node(self.bg["id"])["frame"], before[self.bg["id"]])
        self.assertEqual(self.win.store.node(self.word["id"])["frame"], before[self.word["id"]])
        self.assertEqual(self.win.store.node(self.word["id"])["props"]["text"], "单独改字")
        self.assertIsNone(self.win.store.solo_group_member)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), self.group_id)
        self.assertEqual(self.win.store.node(self.word["id"]).get("groupId"), self.group_id)
        # 再撤销一次才回退成员的文字修改；组合关系始终不受影响。
        self.win.store.undo()
        self.pump(3)
        self.assertEqual(self.win.store.node(self.word["id"])["props"]["text"], "开始任务")
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), self.group_id)

    def test_layer_search_filters_by_name_type_group_parent_and_recovers_cleanly(self):
        self.win._switch_left_tab(2)
        self.pump(4)
        self.assertEqual(self.panel.rows[self.bg["id"]].group_badge.text(), "组")
        self.assertIn(self.group_id, self.panel.group_buttons)
        self.panel.search_input.setText("按钮")
        self.pump(3)
        self.assertEqual(set(self.panel.rows), {self.bg["id"], self.word["id"], self.child_id})
        self.assertEqual(self.panel.group_buttons, {})
        self.assertIn("找到 3 / 5", self.panel.count_label.text())
        # 组合 ID 可搜到整组成员，成员行永远有「组」徽章。
        self.panel.search_input.setText(self.group_id)
        self.pump(2)
        self.assertEqual(set(self.panel.rows), {self.bg["id"], self.word["id"]})
        self.assertEqual(self.panel.rows[self.bg["id"]].group_badge.text(), "组")
        # 类型（英文内部类型与中文类型名均可），空格多个词按同时满足处理。
        self.panel.search_input.setText("shape")
        self.pump(2)
        self.assertEqual(set(self.panel.rows), {self.bg["id"], self.other["id"]})
        self.panel.search_input.setText("按钮 页内")
        self.pump(2)
        self.assertEqual(set(self.panel.rows), {self.child_id})
        # 搜父长页名称时，长页本体和它的内嵌子模块都能定位。
        self.panel.search_input.setText("任务")
        self.pump(2)
        self.assertEqual(set(self.panel.rows), {self.page_id, self.child_id})
        # 无结果有明确空态和计数。
        self.panel.search_input.setText("完全不存在的关键词")
        self.pump(2)
        self.assertEqual(self.panel.rows, {})
        self.assertIn("找到 0 / 5", self.panel.count_label.text())
        self.assertTrue(any("没有匹配的图层" in label.text() for label in self.panel.content.findChildren(QLabel)))
        # 清空搜索恢复全部图层和顶部组合清单。
        self.panel.search_input.clear()
        self.pump(3)
        self.assertEqual(len(self.panel.rows), 5)
        self.assertIn(self.group_id, self.panel.group_buttons)
        self.assertIn("5 个模块", self.panel.count_label.text())

    def test_solo_copy_and_delete_still_operate_on_the_whole_group(self):
        self.win.store.edit_group_member(self.word["id"])
        self.pump(3)
        self.cv.copy_selection()
        self.assertEqual({n["id"] for n in self.cv.clipboard["nodes"]}, {self.bg["id"], self.word["id"]})
        self.cv.paste_clipboard()
        self.pump(4)
        self.assertEqual(len(self.win.store.selection), 2)
        self.assertTrue(set(self.win.store.selection).isdisjoint({self.bg["id"], self.word["id"]}))
        copies = self.win.store.selected_nodes()
        self.assertTrue(copies[0].get("groupId"))
        self.assertEqual(copies[0].get("groupId"), copies[1].get("groupId"))
        self.assertNotEqual(copies[0]["groupId"], self.group_id)
        self.assertIsNone(self.win.store.solo_group_member)
        self.assertEqual({n["id"] for n in M.group_members(self.win.store.doc, self.group_id)}, {self.bg["id"], self.word["id"]})
        # 再次单独编辑原组，按 Delete：整组一起删除、不会留下半个按钮；一次撤销整组恢复。
        self.win.store.edit_group_member(self.word["id"])
        self.pump(3)
        self.cv.delete_selected()
        self.pump(4)
        self.assertIsNone(self.win.store.node(self.bg["id"]))
        self.assertIsNone(self.win.store.node(self.word["id"]))
        self.assertIsNotNone(self.win.store.node(self.other["id"]))
        self.assertIsNone(self.win.store.solo_group_member)
        self.assertTrue(self.win.store.undo())
        self.pump(4)
        self.assertEqual({n["id"] for n in M.group_members(self.win.store.doc, self.group_id)}, {self.bg["id"], self.word["id"]})
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.assertIsNone(self.win.store.solo_group_member)

    def test_ctrl_f_auto_clear_search_and_scroll_to_selection(self):
        self.assertIn(QKeySequence("Ctrl+F"), {shortcut.key() for shortcut in self.cv.findChildren(QShortcut)})
        self.cv.setFocus()
        self.pump(2)
        QTest.keyClick(self.cv, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.pump(3)
        self.assertEqual(self.win.left_stack.currentIndex(), 2)
        self.assertTrue(self.panel.search_input.hasFocus())
        # 搜索隐藏了当前要选的其它模块：从画布/外部换选后自动清掉搜索把该行找出来。
        self.panel.search_input.setText("按钮底")
        self.pump(2)
        self.assertEqual(set(self.panel.rows), {self.bg["id"]})
        self.win.store.set_selection([self.other["id"]])
        self.pump(4)
        self.assertEqual(self.panel.search_input.text(), "")
        self.assertIn(self.other["id"], self.panel.rows)
        # 大量图层时，选中一个位于列表靠下的模块会自动滚到它所在的行。
        extras = [_shape(f"批量测试图层 {i:02d}", 50 + i * 12, 500 + (i % 5) * 20, 44, 16, f"#{100000 + i:06x}") for i in range(34)]
        self.win.store.mutate(lambda doc: doc["nodes"].extend(extras), "添加大量图层用于滚动测试", selection=[], reason="structure")
        self.pump(4)
        self.panel.scroll.verticalScrollBar().setValue(0)
        self.pump(2)
        # 先把选择切到靠顶的新图层，再选回列表底部的“按钮底”（它属于组合，会带完整组）。
        self.win.store.set_selection([extras[-1]["id"]])
        self.pump(4)
        self.win.store.set_selection([self.bg["id"]])
        self.pump(6)
        self.assertGreater(self.panel.scroll.verticalScrollBar().value(), 0)
        self.assertEqual(set(self.panel.rows.keys()) & {self.bg["id"], self.word["id"]}, {self.bg["id"], self.word["id"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
