# -*- coding: utf-8 -*-
"""v1.12.0 回归：整组只画一个外框、图层面板组合清单、已有模块/组合移入长页。"""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QPushButton

from app import catalog as C
from app import model as M
from app import modules as MOD
from test_ui import GuiCase


class GroupLayoutModelV1120Tests(unittest.TestCase):
    def test_embed_group_keeps_all_members_relative_geometry_and_is_reversible(self):
        doc = M.normalise_document(M.create_blank_document("移入长页模型测试"))
        bg = C.create_node("shape", {"name": "按钮底", "frame": {"x": 310, "y": 220, "width": 150, "height": 50}})
        word = C.create_node("label", {"name": "按钮字", "frame": {"x": 345, "y": 233, "width": 80, "height": 25}})
        page = MOD.build_item("base_scroll")[0]
        page.update({"name": "任务长页"})
        page["frame"].update({"x": 560, "y": 100, "width": 340, "height": 300})
        doc["nodes"] = [page, bg, word]
        gid = M.group_nodes(doc, [bg["id"], word["id"]])
        snapshot = copy.deepcopy(doc)
        # 传组内任意一个成员也应带上完整组，不拆散、不改变原组 ID。
        self.assertTrue(M.embed_nodes(doc, [bg["id"]], page["id"], 40, 20))
        members = M.group_members(doc, gid)
        self.assertEqual([node["id"] for node in members], [bg["id"], word["id"]])
        self.assertTrue(all(node.get("parentId") == page["id"] for node in members))
        self.assertEqual([(node["frame"]["x"], node["frame"]["y"]) for node in members], [(40, 20), (75, 33)])
        self.assertEqual(doc["nodes"][0]["frame"], snapshot["nodes"][0]["frame"])
        # 长页本身、已经嵌入的模块都不能再次嵌入；失败时原数据不变。
        failed = copy.deepcopy(doc)
        self.assertFalse(M.embed_nodes(failed, [page["id"]], page["id"], 0, 0))
        self.assertFalse(M.embed_nodes(failed, [bg["id"]], page["id"], 0, 0))
        self.assertEqual(failed, doc)


class GroupLayoutGuiV1120Tests(GuiCase):
    preload_example = None

    def setUp(self):
        super().setUp()
        self.replace_with_blank("组合外框与长页")
        self.bg = C.create_node("shape", {"name": "按钮底", "frame": {"x": 210, "y": 220, "width": 150, "height": 50},
                                           "style": {"fill": "#123456"}})
        self.word = C.create_node("label", {"name": "按钮字", "frame": {"x": 245, "y": 233, "width": 80, "height": 25},
                                             "props": {"text": "开始任务"}})
        self.other = C.create_node("shape", {"name": "其它块", "frame": {"x": 210, "y": 350, "width": 70, "height": 36},
                                              "style": {"fill": "#654321"}})
        page = MOD.build_item("base_scroll")[0]
        page.update({"name": "任务长页"})
        page["frame"].update({"x": 590, "y": 110, "width": 330, "height": 280})
        page["props"]["scrollY"] = 40
        self.page_id = page["id"]
        self.win.store.mutate(lambda d: d["nodes"].extend([page, self.bg, self.word, self.other]), "添加相关模块",
                             selection=[self.bg["id"], self.word["id"]], reason="structure")
        self.win.canvas.fit_to_view()
        self.win.canvas.set_snap_enabled(False)
        self.pump(5)
        self.cv = self.win.canvas

    def _group(self):
        self.cv.group_selection()
        self.pump(4)
        gid = self.win.store.node(self.bg["id"]).get("groupId")
        self.assertTrue(gid)
        return gid

    def test_group_paints_one_outer_frame_and_layers_panel_lists_it(self):
        gid = self._group()
        nodes = self.win.store.selected_nodes()
        self.assertEqual(self.cv._selection_units(nodes), [(gid, nodes)])
        outer = self.cv._group_widget_rect(nodes)
        expected = self.cv.frame_to_widget(nodes[0]["frame"]).united(self.cv.frame_to_widget(nodes[1]["frame"]))
        self.assertEqual(outer, expected)
        self.assertTrue(outer.contains(self.cv.frame_to_widget(nodes[1]["frame"])))
        # 真正走一次绘制：整组只请求一个外接框，不画各成员手柄。
        rect_calls, handle_calls = [], []
        original_rect, original_handles = self.cv._group_widget_rect, self.cv._paint_handles
        self.cv._group_widget_rect = lambda group: (rect_calls.append([n["id"] for n in group]), original_rect(group))[1]
        self.cv._paint_handles = lambda painter, node: handle_calls.append(node["id"])
        try:
            image = self.cv.grab().toImage()
        finally:
            del self.cv._group_widget_rect
            del self.cv._paint_handles
        self.assertFalse(image.isNull())
        self.assertEqual(rect_calls, [[self.bg["id"], self.word["id"]]])
        self.assertEqual(handle_calls, [])
        # 图层面板顶部常驻组合清单；成员 tooltip 也标明所属组合。
        panel = self.win.layers_panel
        self.assertIn(gid, panel.group_buttons)
        self.assertEqual(panel.group_buttons[gid].text(), "▣ 按钮字 · 2 项")
        self.assertIn("按钮字、按钮底", panel.group_buttons[gid].toolTip())
        self.assertIn(gid, panel.group_buttons[gid].toolTip())
        self.assertIn(gid, panel.rows[self.bg["id"]].name_label.toolTip())
        self.assertIn("整组", panel.rows[self.bg["id"]].name_label.toolTip())
        self.assertEqual(panel.rows[self.bg["id"]].group_badge.text(), "组")
        self.assertEqual(panel.rows[self.word["id"]].group_badge.text(), "组")
        self.assertIsNone(panel.rows[self.other["id"]].group_badge)
        # 不必先点画布：清空选区后点清单条目仍能整组选中，Shift 点成员也能整组切换。
        self.win.store.set_selection([self.other["id"]])
        panel.group_buttons[gid].click()
        self.pump(2)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.win.store.set_selection([self.other["id"]])
        self.win.store.toggle_selection(self.bg["id"])
        self.assertEqual(self.win.store.selection, [self.other["id"], self.bg["id"], self.word["id"]])
        # 取消组合后清单立即消失。
        self.win.store.set_selection([self.bg["id"]])
        self.cv.ungroup_selection()
        self.pump(3)
        self.assertEqual(panel.group_buttons, {})

    def test_move_existing_group_into_long_page_from_context_menu_and_undo(self):
        gid = self._group()
        before = {node_id: copy.deepcopy(self.win.store.node(node_id)["frame"])
                  for node_id in (self.bg["id"], self.word["id"])}
        self.assertTrue(self.cv._can_embed_selection())
        self.assertIn("移入长页…", [b.text() for b in self.win.inspector.findChildren(QPushButton) if b.isVisible()])
        point = self.cv.doc_to_widget(QPointF(285, 245))
        menu = self.cv._make_context_menu(point)
        embed_action = next(action for action in menu.actions() if action.text().startswith("移入长页"))
        submenu = embed_action.menu()
        self.assertIsNotNone(submenu)
        self.assertEqual(len(submenu.actions()), 1)
        self.assertIn("任务长页", submenu.actions()[0].text())
        page_before = copy.deepcopy(self.win.store.node(self.page_id))
        center = self.cv.scroll_center_content_point(self.win.store.node(self.page_id))
        submenu.actions()[0].trigger()
        self.pump(5)
        doc = self.win.store.doc
        bg, word = M.group_members(doc, gid)
        self.assertEqual(set(self.win.store.selection), {bg["id"], word["id"]})
        self.assertTrue(all(node.get("parentId") == self.page_id for node in (bg, word)))
        self.assertEqual(M.group_members(doc, gid), [bg, word])
        self.assertEqual(word["frame"]["x"] - bg["frame"]["x"], before[self.word["id"]]["x"] - before[self.bg["id"]]["x"])
        self.assertEqual(word["frame"]["y"] - bg["frame"]["y"], before[self.word["id"]]["y"] - before[self.bg["id"]]["y"])
        # 整组填入当前可见正文中心（按两成员的最大外沿计算包围盒）；页面本身位置、尺寸、滚动值不变。
        bbox = (min(bg["frame"]["x"], word["frame"]["x"]), min(bg["frame"]["y"], word["frame"]["y"]),
                max(bg["frame"]["x"] + bg["frame"]["width"], word["frame"]["x"] + word["frame"]["width"]),
                max(bg["frame"]["y"] + bg["frame"]["height"], word["frame"]["y"] + word["frame"]["height"]))
        self.assertAlmostEqual((bbox[0] + bbox[2]) / 2, center.x(), delta=1)
        self.assertAlmostEqual((bbox[1] + bbox[3]) / 2, center.y(), delta=1)
        page_after = self.win.store.node(self.page_id)
        self.assertEqual(page_after["frame"], page_before["frame"])
        self.assertEqual(page_after["props"]["scrollY"], page_before["props"]["scrollY"])
        self.assertEqual({n["id"] for n in M.scroll_children(doc, self.page_id)}, {bg["id"], word["id"]})
        # 嵌入后的完整组合仍只画一个外接框，并随长页正文坐标一起绘制。
        self.assertEqual(len(self.cv._selection_units(self.win.store.selected_nodes())), 1)
        outer = self.cv._group_widget_rect(self.win.store.selected_nodes())
        self.assertTrue(outer.isValid())
        self.assertGreater(outer.width(), 0)
        self.assertGreater(outer.height(), 0)
        self.assertFalse(self.cv.grab().toImage().isNull())
        # 已在长页里的成员不能再移入，也不能把长页塞进长页。
        self.assertFalse(self.cv._can_embed_selection())
        self.win.store.set_selection([self.page_id])
        self.assertFalse(self.cv._can_embed_selection())
        # 一次撤销回到原来的顶层坐标与原组合。
        self.win.store.set_selection([bg["id"]])
        self.win.store.undo()
        self.pump(4)
        for node_id in (self.bg["id"], self.word["id"]):
            node = self.win.store.node(node_id)
            self.assertNotIn("parentId", node)
            self.assertEqual(node["frame"], before[node_id])
            self.assertEqual(node.get("groupId"), gid)
        self.assertEqual(M.scroll_children(self.win.store.doc, self.page_id), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
