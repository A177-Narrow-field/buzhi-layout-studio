# -*- coding: utf-8 -*-
"""v1.6.9：内嵌模块的左右可达边界与渲染正文列共用同一几何。"""
from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtTest import QTest

from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class EmbeddedHorizontalGeometryV169Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def test_model_column_matches_scroll_metrics_for_sides_widths_gaps_offsets_and_hidden_bar(self):
        rect = QRectF(0, 0, 380, 300)
        base = MOD.build_item("base_scroll")[0]["props"]
        for side in ("left", "right"):
            for width in (8, 24, 60):
                for gap in (0, 8, 24):
                    for offset_x in (-230, -30, 0, 80):
                        props = copy.deepcopy(base)
                        props.update({"scrollbarSide": side, "scrollbarWidth": width, "scrollbarGap": gap, "scrollbarOffsetX": offset_x})
                        m = DocumentRenderer.scroll_metrics(props, rect)
                        column = M.scroll_text_column(props, rect.width(), rect.height())
                        self.assertAlmostEqual(column[0], m["body"].left(), places=6)
                        self.assertAlmostEqual(column[1], m["body"].width(), places=6)
        props = copy.deepcopy(base)
        props["showScrollbar"] = False
        m = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual(M.scroll_text_column(props, rect.width(), rect.height()), (m["body"].left(), m["body"].width()))

    def test_legacy_embedded_x_outside_either_side_recovers_inside_body_but_top_level_x_is_not_clamped(self):
        parent = MOD.build_item("base_scroll")[0]
        left = MOD.build_item("base_button")[0]
        right = MOD.build_item("base_label")[0]
        outside = MOD.build_item("base_label")[0]
        for node in (left, right):
            node["parentId"] = parent["id"]
            node["frame"].update({"width": 156})
        left["frame"]["x"] = -999
        right["frame"]["x"] = 999
        outside["frame"]["x"] = 9999
        raw = M.create_blank_document()
        raw["nodes"] = [parent, left, right, outside]
        doc = M.normalise_document(raw)
        x_min, x_max = M.embedded_x_bounds(parent, 156)
        self.assertEqual((x_min, x_max), (0.0, 176.0))
        self.assertEqual(M.get_node(doc, left["id"])["frame"]["x"], 0.0)
        self.assertEqual(M.get_node(doc, right["id"])["frame"]["x"], 176.0)
        self.assertEqual(M.get_node(doc, outside["id"])["frame"]["x"], 9999)
        # 方向键向左到0、向右到正文右沿即停；顶层节点仍自由。
        M.nudge_nodes(doc, [left["id"], right["id"], outside["id"]], -30, 0)
        self.assertEqual(M.get_node(doc, left["id"])["frame"]["x"], 0.0)
        self.assertEqual(M.get_node(doc, right["id"])["frame"]["x"], 146.0)
        self.assertEqual(M.get_node(doc, outside["id"])["frame"]["x"], 9969.0)
        M.nudge_nodes(doc, [right["id"], outside["id"]], 300, 0)
        self.assertEqual(M.get_node(doc, right["id"])["frame"]["x"], 176.0)
        self.assertEqual(M.get_node(doc, outside["id"])["frame"]["x"], 10269.0)


class GuiHorizontalBoundaryV169Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v169_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)
        self.scroll = MOD.build_item("base_scroll")[0]
        self.scroll["frame"].update({"x": 300, "y": 160})
        self.child = MOD.build_item("base_button")[0]
        self.child.update({"parentId": self.scroll["id"], "name": "横向边界按钮"})
        self.child["frame"].update({"x": 44, "y": 30, "width": 156, "height": 44})
        doc = M.create_blank_document()
        doc["nodes"] = [self.scroll, self.child]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([self.child["id"]])
        self.win.inspector.set_mode("simple")
        QTest.qWait(140)
        self.pump(5)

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

    def binding(self, path):
        return next(b["widget"] for b in self.win.inspector.bindings if b["scope"] == "node" and b["path"] == path)

    def drag_child(self, canvas, node, screen_dx):
        center = canvas._child_widget_transform(node).map(QPointF(node["frame"]["width"] / 2, node["frame"]["height"] / 2)).toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center)
        self.pump(1)
        for k in range(1, 5):
            QTest.mouseMove(canvas, center + QPoint(round(screen_dx * k / 4), 0))
            self.pump(1)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center + QPoint(round(screen_dx), 0))
        self.pump(5)

    def test_canvas_drag_and_inspector_stop_at_both_side_limits_and_allow_dragging_back(self):
        canvas = self.win.canvas
        x_input = self.binding("frame.x")
        self.assertEqual((x_input.spin.minimum(), x_input.spin.maximum()), (0.0, 176.0))
        self.assertEqual(self.binding("frame.y").spin.minimum(), 0.0)
        # 向右拖远超正文右边界：到右沿 332 - 156 = 176 停住，父长页不动。
        self.drag_child(canvas, self.child, round(500 * canvas.zoom))
        right = self.win.store.node(self.child["id"])
        self.assertEqual((right["frame"]["x"], right["frame"]["y"]), (176.0, 30.0))
        self.assertEqual(right["parentId"], self.scroll["id"])
        self.assertEqual((self.win.store.node(self.scroll["id"])["frame"]["x"], self.win.store.node(self.scroll["id"])["frame"]["y"]), (300, 160))
        # 从右边一路向左拖：到 X=0 即停，不会出现负 X；仍可反向向右挪回。
        self.drag_child(canvas, right, -round(500 * canvas.zoom))
        left = self.win.store.node(self.child["id"])
        self.assertEqual((left["frame"]["x"], left["frame"]["y"]), (0.0, 30.0))
        self.drag_child(canvas, left, round(32 * canvas.zoom))
        back = self.win.store.node(self.child["id"])
        self.assertGreater(back["frame"]["x"], 0.0)
        self.assertLessEqual(back["frame"]["x"], 40.0)
        # 属性框的上下限随当前父长页正文宽度变化；越界输入被夹住。
        x_input = self.binding("frame.x")
        x_input.spin.setValue(999)
        self.win.store.finish_edit()
        self.pump(4)
        self.assertEqual(self.win.store.node(self.child["id"])["frame"]["x"], 176.0)
        x_input = self.binding("frame.x")
        x_input.spin.setValue(-80)
        self.win.store.finish_edit()
        self.pump(4)
        self.assertEqual(self.win.store.node(self.child["id"])["frame"]["x"], 0.0)


if __name__ == "__main__":
    unittest.main()
