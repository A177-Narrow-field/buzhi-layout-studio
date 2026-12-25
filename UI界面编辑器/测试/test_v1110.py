# -*- coding: utf-8 -*-
"""v1.11.0 组合功能回归：模型、选择、整体移动、复制粘贴与 AI 交接。"""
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
from PySide6.QtWidgets import QPushButton

from app import catalog as C
from app import model as M
from app.state import EditorStore
from test_ui import GuiCase


def _node(node_type: str, name: str, x: float, y: float, w: float = 80, h: float = 40, **props):
    overrides = {"name": name, "frame": {"x": x, "y": y, "width": w, "height": h}}
    if props:
        overrides["props"] = props
    return C.create_node(node_type, overrides)


class GroupModelV1110Tests(unittest.TestCase):
    def setUp(self):
        self.background = _node("shape", "按钮背景", 100, 100, 120, 44)
        self.text = _node("label", "按钮文字", 128, 110, 64, 24, text="点赞")
        self.other = _node("shape", "其它块", 320, 100, 50, 50)
        self.doc = M.normalise_document(M.create_blank_document("组合模型测试"))
        self.doc["nodes"] = [self.background, self.text, self.other]
        self.bg_id, self.text_id, self.other_id = (node["id"] for node in self.doc["nodes"])
        self.gid = M.group_nodes(self.doc, [self.bg_id, self.text_id])

    def test_group_is_optional_flat_persistent_metadata_and_ai_handoff(self):
        self.assertTrue(self.gid)
        self.assertEqual([n["id"] for n in M.group_members(self.doc, self.gid)], [self.bg_id, self.text_id])
        self.assertNotIn("groupId", self.other)
        again = M.normalise_document(copy.deepcopy(self.doc))
        self.assertEqual(M.get_node(again, self.bg_id).get("groupId"), self.gid)
        self.assertEqual(M.get_node(again, self.other_id).get("groupId"), None)
        # 组合不是父子层级、不改变坐标或外观。
        for old in (self.background, self.text):
            now = M.get_node(again, old["id"])
            self.assertEqual(now["frame"], old["frame"])
            self.assertNotIn("parentId", now)
            self.assertEqual(now["style"], old["style"])
        # 悬空/单成员/跨层级的 groupId 在加载时清理，不污染工程。
        for mutate in (lambda d: d["nodes"][0].__setitem__("groupId", "g_only"),
                       lambda d: d["nodes"][0].__setitem__("groupId", "bad id!")):
            dirty = copy.deepcopy(self.doc)
            for node in dirty["nodes"]:
                node.pop("groupId", None)
            mutate(dirty)
            clean = M.normalise_document(dirty)
            self.assertTrue(all("groupId" not in n for n in clean["nodes"]))
        # AI 交接：选中任一成员自动带整组；完整/精简稿都明确写出 groupId。
        compact = M.build_ai_compact(self.doc, selected_ids=[self.background["id"]])
        self.assertIn("仅选中区域（含内嵌子节点）", compact)
        import json
        rows = [json.loads(line) for line in compact.split("```jsonl\n", 1)[1].split("\n```", 1)[0].splitlines()]
        self.assertEqual([r["id"] for r in rows], [self.bg_id, self.text_id])
        self.assertTrue(all(r.get("groupId") == self.gid for r in rows))
        self.assertIn("相同 `groupId`", compact)
        index = M.build_ai_compact(self.doc)
        self.assertEqual(index.count("组:" + self.gid), 2)
        full = M.build_ai_brief(self.doc, include_json=False)
        self.assertEqual(full.count(f"所属组合：`{self.gid}`"), 2)
        self.assertIn("相同 groupId 的节点属于同一组合", full)

    def test_group_requires_two_same_level_nodes_and_existing_groups_merge_flat(self):
        for only in ([], [self.other_id], ["missing"]):
            with self.assertRaises(ValueError):
                M.group_nodes(copy.deepcopy(self.doc), only)
        self.assertIsNone(M.group_nodes(self.doc, [self.bg_id]))  # 单个成员只返回原有完整组，不新建
        self.assertIsNone(M.group_nodes(self.doc, [self.text_id]))  # 已恰好是同一个完整组合：无变化
        # 已有组 + 另一个普通元模块：合并为一个新组，旧组 ID 不再残留。
        merged = M.group_nodes(self.doc, [self.bg_id, self.other_id])
        self.assertTrue(merged and merged != self.gid)
        self.assertEqual({n.get("groupId") for n in self.doc["nodes"]}, {merged})
        self.assertTrue(M.ungroup_nodes(self.doc, [self.text_id]))  # 传任一成员就移除整组标记
        self.assertTrue(all("groupId" not in n for n in self.doc["nodes"]))
        self.assertFalse(M.ungroup_nodes(self.doc, [self.bg_id]))
        # 不能把画布顶层与长页内嵌模块混在一个组合。
        page = C.create_node("scroll")
        child = C.create_node("label", {"name": "页内字", "props": {"text": "页内"}})
        child["parentId"] = page["id"]
        mixed = M.normalise_document({"format": C.FORMAT, "version": C.FORMAT_VERSION,
                                      "meta": M.create_blank_document("x")["meta"],
                                      "screen": M.create_blank_document("x")["screen"], "nodes": [self.other, page, child]})
        with self.assertRaises(ValueError):
            M.group_nodes(mixed, [self.other["id"], child["id"]])
        self.assertTrue(all("groupId" not in n for n in mixed["nodes"]))

    def test_store_expands_group_selection_toggles_together_and_nudges_all(self):
        store = EditorStore(self.doc)
        self.assertEqual(store.set_selection([self.bg_id]), True)
        self.assertEqual(set(store.selection), {self.bg_id, self.text_id})
        store.toggle_selection(self.bg_id)
        self.assertEqual(store.selection, [])
        store.toggle_selection(self.text_id)
        self.assertEqual(set(store.selection), {self.bg_id, self.text_id})
        store.set_selection([self.other_id])
        store.toggle_selection(self.bg_id)
        self.assertEqual(set(store.selection), {self.bg_id, self.text_id, self.other_id})
        store.toggle_selection(self.other_id)
        self.assertEqual(set(store.selection), {self.bg_id, self.text_id})
        before_other = copy.deepcopy(M.get_node(store.doc, self.other_id)["frame"])
        store.finish_edit()
        self.assertTrue(store.mutate(lambda d: M.nudge_nodes(d, store.selection, 7, -3), "微调", selection=store.selection))
        self.assertEqual(M.get_node(store.doc, self.other_id)["frame"], before_other)
        self.assertEqual((M.get_node(store.doc, self.bg_id)["frame"]["x"],
                          M.get_node(store.doc, self.bg_id)["frame"]["y"]), (107, 97))
        self.assertEqual((M.get_node(store.doc, self.text_id)["frame"]["x"],
                          M.get_node(store.doc, self.text_id)["frame"]["y"]), (135, 107))
        store.undo()
        self.assertEqual((M.get_node(store.doc, self.bg_id)["frame"]["x"],
                          M.get_node(store.doc, self.bg_id)["frame"]["y"]), (100, 100))

    def test_duplicate_copy_paste_templates_remap_groups_without_collisions(self):
        before = M.snapshot(self.doc)
        duplicated = M.duplicate_nodes(self.doc, [self.bg_id])
        self.assertEqual(len(duplicated), 2)  # 传任一成员会复制整组
        copied_nodes = [M.get_node(self.doc, i) for i in duplicated]
        self.assertNotIn(self.bg_id, duplicated)
        new_gid = copied_nodes[0].get("groupId")
        self.assertTrue(new_gid and new_gid != self.gid)
        self.assertEqual(copied_nodes[1].get("groupId"), new_gid)
        self.assertEqual((copied_nodes[0]["frame"]["x"] - self.background["frame"]["x"],
                          copied_nodes[0]["frame"]["y"] - self.background["frame"]["y"]), (16, 16))
        self.assertEqual(M.get_node(self.doc, self.bg_id).get("groupId"), self.gid)
        payload = M.copy_payload(self.doc, [self.text_id])
        self.assertEqual(len(payload["nodes"]), 2)
        self.assertEqual({n.get("groupId") for n in payload["nodes"]}, {self.gid})
        pasted = M.paste_payload(self.doc, payload)
        self.assertEqual(len(pasted), 2)
        pasted_gids = {M.get_node(self.doc, i).get("groupId") for i in pasted}
        self.assertEqual(len(pasted_gids), 1)
        pasted_gid = next(iter(pasted_gids))
        self.assertNotIn(pasted_gid, {self.gid, new_gid})
        self.assertEqual(M.get_node(self.doc, self.bg_id).get("groupId"), self.gid)
        # 存模板 -> 插入回来，同样重新领一个组 ID，不覆盖原组合。
        template_nodes, bounds = M.relative_nodes(self.doc, [self.bg_id])
        self.assertEqual(len(template_nodes), 2)
        template_gids = {n.get("groupId") for n in template_nodes}
        self.assertEqual(len(template_gids), 1)
        template_gid = next(iter(template_gids))
        self.assertNotIn(template_gid, {self.gid, new_gid, pasted_gid})
        target = M.normalise_document(M.create_blank_document("模板目标"))
        instantiated = M.instantiate_nodes(template_nodes, target)
        self.assertEqual(len(instantiated), 2)
        inserted_gids = {n.get("groupId") for n in instantiated}
        self.assertEqual(len(inserted_gids), 1)
        self.assertNotIn(next(iter(inserted_gids)), {self.gid, new_gid, pasted_gid, template_gid})
        self.assertTrue(bounds["width"] > 0)
        # 删除组内一个节点时，不留下不可见的孤立组合。
        partial = copy.deepcopy(self.doc)
        M.delete_nodes(partial, [self.bg_id])
        self.assertNotIn("groupId", M.get_node(partial, self.text_id))
        self.assertTrue(all("groupId" in n for n in partial["nodes"] if n["id"] in duplicated + pasted))
        # 原工程只按预期添加了副本，没有被改坏。
        self.assertEqual(M.get_node(self.doc, self.text_id)["frame"], M.get_node(before, self.text_id)["frame"])


class GroupGuiV1110Tests(GuiCase):
    preload_example = None

    def setUp(self):
        super().setUp()
        self.replace_with_blank("组合交互")
        self.bg = C.create_node("shape", {"name": "按钮底", "frame": {"x": 310, "y": 220, "width": 150, "height": 50},
                                           "style": {"fill": "#123456"}})
        self.word = C.create_node("label", {"name": "按钮字", "frame": {"x": 345, "y": 233, "width": 80, "height": 25},
                                             "props": {"text": "点赞"}})
        self.other = C.create_node("shape", {"name": "其它块", "frame": {"x": 600, "y": 220, "width": 70, "height": 50},
                                              "style": {"fill": "#654321"}})
        self.win.store.mutate(lambda d: d["nodes"].extend([self.bg, self.word, self.other]), "添加按钮元素",
                              selection=[self.bg["id"], self.word["id"]], reason="structure")
        self.win.canvas.fit_to_view()
        self.win.canvas.set_snap_enabled(False)
        self.pump(5)
        self.cv = self.win.canvas
        self.cv.setFocus()
        self.pump(2)

    def _visible_buttons(self):
        return [b.text() for b in self.win.inspector.findChildren(QPushButton) if b.isVisible()]

    def test_group_button_drag_copy_undo_and_ungroup_in_real_window(self):
        # 画布快捷键已绑定 Ctrl+G / Ctrl+Shift+G；右侧多选面板也提供显式组合入口。
        registered = {shortcut.key() for shortcut in self.cv.findChildren(QShortcut)}
        self.assertIn(QKeySequence("Ctrl+G"), registered)
        self.assertIn(QKeySequence("Ctrl+Shift+G"), registered)
        self.assertIn("组合为整体", self._visible_buttons())
        group_btn = next(b for b in self.win.inspector.findChildren(QPushButton) if b.text() == "组合为整体")
        group_btn.click()
        self.pump(5)
        gid = self.win.store.node(self.bg["id"]).get("groupId")
        self.assertTrue(gid)
        self.assertEqual(self.win.store.node(self.word["id"]).get("groupId"), gid)
        self.assertNotIn("groupId", self.win.store.node(self.other["id"]))
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        self.assertEqual(self.win.inspector.header_title.text(), "组合 · 2 项")
        self.assertEqual(self.win.inspector.header_badge.text(), "组合")
        self.assertIn("取消组合", self._visible_buttons())
        # 点任意成员会整组选中；实际鼠标拖动时两个元素一起移动，未组合元素不动。
        self.win.store.set_selection([])
        self.pump(2)
        p = self.cv.doc_to_widget(QPointF(385, 245)).toPoint()
        self.assertIn(self.cv._hit_node(QPointF(p)), {self.bg["id"], self.word["id"]})
        QTest.mouseClick(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(2)
        self.assertEqual(set(self.win.store.selection), {self.bg["id"], self.word["id"]})
        before = {n["id"]: copy.deepcopy(n["frame"]) for n in self.win.store.doc["nodes"]}
        other_before = copy.deepcopy(self.win.store.node(self.other["id"])["frame"])
        zoom = self.cv.zoom
        delta = QPoint(round(28 * zoom), round(18 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(1)
        self.assertEqual(self.cv.drag["mode"], "move")
        for k in range(1, 6):
            QTest.mouseMove(self.cv, p + QPoint(round(delta.x() * k / 5), round(delta.y() * k / 5)))
            self.pump(1)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + delta)
        self.pump(3)
        for node in (self.bg, self.word):
            moved = self.win.store.node(node["id"])["frame"]
            self.assertAlmostEqual(moved["x"] - before[node["id"]]["x"], 28, delta=2)
            self.assertAlmostEqual(moved["y"] - before[node["id"]]["y"], 18, delta=2)
        self.assertEqual(self.win.store.node(self.other["id"])["frame"], other_before)
        # 一次撤销恢复整组，不只撤回其中一个。
        self.win.store.undo()
        self.pump(3)
        for node in (self.bg, self.word):
            self.assertEqual(self.win.store.node(node["id"])["frame"], before[node["id"]])
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), gid)
        # Ctrl+C / Ctrl+V 生成的副本仍成组，且不占用原组 ID。
        self.win.store.set_selection([self.bg["id"]])
        self.cv.copy_selection()
        self.cv.paste_clipboard()
        self.pump(4)
        self.assertEqual(len(self.win.store.selection), 2)
        self.assertTrue(set(self.win.store.selection).isdisjoint({self.bg["id"], self.word["id"]}))
        copies = self.win.store.selected_nodes()
        self.assertTrue(copies[0].get("groupId"))
        self.assertEqual(copies[0].get("groupId"), copies[1].get("groupId"))
        self.assertNotEqual(copies[0]["groupId"], gid)
        self.assertEqual(self.win.store.node(self.bg["id"]).get("groupId"), gid)
        # 取消组合只移除成员关系，节点仍在且选择保持；可立刻单独选中。
        self.win.store.set_selection([self.bg["id"]])
        self.cv.ungroup_selection()
        self.pump(4)
        self.assertTrue(all("groupId" not in self.win.store.node(i) for i in (self.bg["id"], self.word["id"])))
        self.win.store.set_selection([self.word["id"]])
        self.assertEqual(self.win.store.selection, [self.word["id"]])
        self.assertNotEqual(self.win.inspector.header_badge.text(), "组合")


if __name__ == "__main__":
    unittest.main(verbosity=2)
