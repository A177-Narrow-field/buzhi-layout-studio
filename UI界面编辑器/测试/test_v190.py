# -*- coding: utf-8 -*-
"""v1.9.0：长页拆成「整页布局」与「滚动预览」，完整内容可编辑且不污染文档/导出。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qt_test_utils import get_app

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QCoreApplication, QByteArray, QMimeData
from PySide6.QtGui import QWheelEvent, QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage
from app import model as M
from app import modules as MOD
from app import library as LIB


class LongPageWorkspaceV190Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v190_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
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

    def load_long_page(self):
        # 与用户最新草稿相同的关键尺寸：固定窗口很大，但下方的长格阵更高。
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
        other = MOD.build_item("base_panel")[0]
        other["name"] = "无关面板"
        other["frame"].update({"x": 32, "y": 40, "width": 180, "height": 140})
        doc = M.create_blank_document()
        doc["nodes"] = [page, slot, label, other]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([page["id"]])
        self.win.inspector.set_mode("simple")
        self.pump(6)
        return page, slot, label, other

    def bounds(self, page):
        current = self.win.store.node(page["id"])
        f = current["frame"]
        return DocumentRenderer.scroll_metrics(current["props"], QRectF(0, 0, f["width"], f["height"]),
                                               M.scroll_children(self.win.store.doc, page["id"]))

    def enter_layout(self, page):
        self.win.canvas.set_scroll_edit_mode(page["id"])
        self.pump(4)
        self.assertEqual(self.win.canvas.scroll_edit_id, page["id"])

    def test_workspace_shows_length_and_layout_mode_is_a_non_destructive_full_projection(self):
        page, slot, label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        before = self.bounds(page)
        self.assertEqual(before["auto_max_scroll"], 949.0)
        self.assertTrue(self.win.long_page_bar.isVisible())
        self.assertEqual(self.win.long_size_label.text(), "窗口 1296×896")
        self.assertEqual(self.win.long_content_label.text(), "内容 1817px")
        self.assertEqual(self.win.long_range_label.text(), "可滚 949px")
        self.assertEqual(self.win.long_position_label.text(), "位置 0/949")
        self.assertTrue(self.win.long_preview_button.isChecked())
        doc_before = __import__("copy").deepcopy(store.doc)
        png_before = DocumentRenderer.render_to_image(store.doc, 0.25)
        svg_before = DocumentRenderer.export_svg(store.doc)

        self.win.long_layout_button.click()
        self.pump(4)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.assertTrue(self.win.long_layout_button.isChecked())
        self.assertFalse(self.win.long_preview_button.isChecked())
        projected = M.get_node(canvas._view_doc(), page["id"])
        # 只有绘制副本变高：1845 = 固定窗口896 + 超出可滚949；原件和滚动位置完全未动。
        self.assertAlmostEqual(projected["frame"]["height"], 1845.0, places=3)
        # 投影副本不只把颜色设透明，还显式中和凸起滑块样式，绝不残留没有命中区的假滚动条。
        self.assertEqual(projected["props"]["scrollbarThumbStyle"], "flat")
        self.assertEqual(projected["props"]["scrollbarBorderWidth"], 0)
        current = store.node(page["id"])
        self.assertEqual(current["frame"]["height"], 896.0)
        self.assertEqual(current["props"]["scrollY"], 0)
        self.assertEqual(store.doc, doc_before)
        self.assertEqual(len(store.past), 0)
        self.assertEqual(DocumentRenderer.render_to_image(store.doc, 0.25), png_before)
        self.assertEqual(DocumentRenderer.export_svg(store.doc), svg_before)
        # 从库点击插入时，整页布局的默认落点是完整内容中心；预览仍是当前窗口中心。
        center = canvas.scroll_center_content_point(store.node(page["id"]))
        self.assertAlmostEqual(center.y(), 908.5, places=3)
        # 原视口以下的格阵现在真实命中且可见，不是仅仅把整页缩小后仍裁在896里。
        self.assertEqual(canvas._view_doc()["screen"]["height"], 1981.0)
        below = canvas._child_widget_transform(store.node(slot["id"])).map(QPointF(600, 1550))
        self.assertTrue(canvas.rect().contains(below.toPoint()))
        self.assertEqual(canvas._hit_node(below), slot["id"])
        self.assertFalse(canvas.grab().isNull())

        self.win.long_preview_button.click()
        self.pump(4)
        self.assertIsNone(canvas.scroll_edit_id)
        self.assertTrue(self.win.long_preview_button.isChecked())
        self.assertEqual(store.node(page["id"])["frame"]["height"], 896.0)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0)
        self.assertEqual(len(store.past), 0)
        self.assertAlmostEqual(canvas.scroll_center_content_point(store.node(page["id"])).y(), 434.0, places=3)

    def test_off_viewport_embedded_module_can_be_selected_and_dragged_in_layout_mode(self):
        page, slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        self.enter_layout(page)
        before_y = store.node(slot["id"])["frame"]["y"]
        frame_before = dict(store.node(page["id"])["frame"])
        start = canvas._child_widget_transform(store.node(slot["id"])).map(QPointF(600, 1550)).toPoint()
        self.assertEqual(canvas._hit_node(start), slot["id"])
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        self.pump(3)
        self.assertEqual(canvas.drag.get("mode"), "move")
        self.assertEqual(store.selection, [slot["id"]])
        end = start - QPoint(0, 16)
        QTest.mouseMove(canvas, end, 16)
        self.pump(4)
        frame = store.node(slot["id"])["frame"]
        self.assertLess(frame["y"], before_y)
        self.assertGreater(frame["y"], 0.0)
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        self.pump(4)
        self.assertEqual(len(store.past), 1)
        self.assertEqual(store.undo_label, "移动模块")
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        # 撤销只还原内容位置，不退出整页布局、不移动长页外壳。
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        store.undo()
        self.pump(5)
        self.assertEqual(store.node(slot["id"])["frame"]["y"], before_y)
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        self.assertEqual(canvas.scroll_edit_id, page["id"])

    def test_drop_below_original_viewport_embeds_new_module_at_visible_content_coordinate(self):
        page, slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        self.enter_layout(page)
        frame_before = dict(store.node(page["id"])["frame"])
        # 该点在设计坐标的页面底部之外，却处于整页投影中真实可见的正文中段。
        drop_doc = QPointF(312 + 14 + 300, 92 + 14 + 1000)
        context = canvas.scroll_drop_context(drop_doc)
        self.assertIsNotNone(context)
        self.assertEqual(context["parent"]["id"], page["id"])
        self.assertAlmostEqual(context["point"].x(), 300.0, places=3)
        self.assertAlmostEqual(context["point"].y(), 1000.0, places=3)
        # 真实拖放事件（库卡片的 MIME）也必须在该视口外落点嵌入，而不是成为顶层节点。
        widget_point = canvas.doc_to_widget(drop_doc)
        mime = QMimeData()
        mime.setData(LIB.LIBRARY_MIME, QByteArray(b"base_progress"))
        enter = QDragEnterEvent(widget_point.toPoint(), Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        canvas.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(widget_point), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        canvas.dropEvent(drop)
        self.pump(6)
        self.assertTrue(drop.isAccepted())
        progress = next(n for n in store.doc["nodes"] if n.get("parentId") == page["id"] and n.get("type") == "progress")
        self.assertAlmostEqual(progress["frame"]["y"] + progress["frame"]["height"] / 2, 1000.0, delta=1)
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.win.add_library_item("base_button", drop_point=drop_doc)
        self.pump(5)
        added = next(n for n in store.doc["nodes"] if n.get("parentId") == page["id"] and n.get("type") == "button")
        self.assertEqual(added["parentId"], page["id"])
        self.assertAlmostEqual(added["frame"]["x"] + added["frame"]["width"] / 2, 300.0, delta=1)
        self.assertAlmostEqual(added["frame"]["y"] + added["frame"]["height"] / 2, 1000.0, delta=1)
        self.assertEqual(store.node(page["id"])["frame"], frame_before)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        center = canvas._child_widget_transform(added).map(QPointF(added["frame"]["width"] / 2, added["frame"]["height"] / 2))
        self.assertTrue(canvas.rect().contains(center.toPoint()))
        self.assertEqual(canvas._hit_node(center), added["id"])

    def test_wheel_pans_only_the_editing_view_in_layout_and_ctrl_wheel_still_zooms(self):
        page, _slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        store.live_edit(lambda doc: M.get_node(doc, page["id"])["props"].__setitem__("scrollY", 300.0),
                        key="test:scroll", label="设置预览位置", reason="property")
        store.finish_edit()
        self.pump(4)
        self.enter_layout(page)
        self.assertEqual(M.get_node(canvas._view_doc(), page["id"])["props"]["scrollY"], 0.0)
        origin_before, zoom_before = QPointF(canvas.origin), canvas.zoom
        pos = QPointF(canvas.rect().center())
        event = QWheelEvent(pos, QPointF(canvas.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, -120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)
        self.assertLess(canvas.origin.y(), origin_before.y())
        self.assertEqual(canvas.zoom, zoom_before)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        zoom_after_pan = canvas.zoom
        event = QWheelEvent(pos, QPointF(canvas.mapToGlobal(pos.toPoint())), QPoint(), QPoint(0, 120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)
        self.assertGreater(canvas.zoom, zoom_after_pan)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.win.long_preview_button.click()
        self.pump(4)
        self.assertIsNone(canvas.scroll_edit_id)
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(self.win.long_position_label.text(), "位置 300/949")

    def test_projection_freezes_original_effective_padding_so_text_never_reflows_or_clips(self):
        page = MOD.build_item("mc_scroll")[0]
        page["frame"].update({"x": 100, "y": 100, "width": 400, "height": 100})
        page["props"].update({"title": "", "subtitle": "", "content": "", "scrollY": 0,
                               "contentPadding": 100, "scrollbarWidth": 20, "showScrollbar": True})
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": page["id"], "name": "底端按钮"})
        child["frame"].update({"x": 20, "y": 400, "width": 160, "height": 100})
        doc = M.create_blank_document()
        doc["nodes"] = [page, child]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([page["id"]])
        self.pump(5)
        canvas, store = self.win.canvas, self.win.store
        original = self.bounds(page)
        # 原视口很矮：有效内边距被夹到49；直接把视图加高但保留原始padding=100会错误重排成100。
        self.assertEqual(original["pad"], 49.0)
        self.assertEqual(original["auto_max_scroll"], 498.0)
        self.enter_layout(page)
        projected = M.get_node(canvas._view_doc(), page["id"])
        self.assertEqual(projected["frame"]["height"], 598.0)
        self.assertEqual(projected["props"]["contentPadding"], 49.0)
        self.assertEqual(store.node(page["id"])["props"]["contentPadding"], 100)
        shown = DocumentRenderer.scroll_metrics(projected["props"], QRectF(0, 0, 400, 598),
                                                 M.scroll_children(store.doc, page["id"]))
        self.assertEqual(shown["pad"], original["pad"])
        self.assertEqual(shown["body"].left(), original["body"].left())
        self.assertEqual(shown["body"].width(), original["body"].width())
        self.assertAlmostEqual(shown["child_bottom"], 500.0, places=3)
        self.assertAlmostEqual(shown["max_scroll"], 0.0, places=3)
        self.assertLessEqual(shown["child_bottom"], shown["body"].bottom() + 0.001)
        self.assertAlmostEqual(projected["frame"]["height"] - projected["props"]["contentPadding"], 549.0, places=3)

    def test_layout_window_resize_and_nonzero_scroll_restore_current_preview_view(self):
        page, _slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        store.live_edit(lambda doc: M.get_node(doc, page["id"])["props"].__setitem__("scrollY", 300.0),
                        key="test:scroll", label="设置预览位置", reason="property")
        store.finish_edit()
        self.pump(4)
        self.assertEqual(self.win.long_position_label.text(), "位置 300/949")
        old_width = canvas.width()
        self.enter_layout(page)
        saved = (canvas.zoom, QPointF(canvas.origin))
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(M.get_node(canvas._view_doc(), page["id"])["props"]["scrollY"], 0.0)
        self.win.resize(1120, 780)
        self.pump(10)
        QTest.qWait(100)
        self.pump(6)
        self.assertLess(canvas.width(), old_width)
        self.assertTrue(canvas.fit_mode)
        expected_edit = min(2.0, (canvas.width() - 96.0) / 1296.0, (canvas.height() - 134.0) / 1845.0)
        self.assertAlmostEqual(canvas.zoom, expected_edit, places=3)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.win.long_preview_button.click()
        self.pump(5)
        self.assertIsNone(canvas.scroll_edit_id)
        self.assertTrue(canvas.fit_mode)
        # 退出后适配的是现在1120宽窗口的普通文档画布，不是进入前1460宽窗口的旧数值。
        expected_preview = min(4.0, max(0.1, min((canvas.width() - 104.0) / 1920.0,
                                                          (canvas.height() - 104.0) / 1080.0)))
        self.assertAlmostEqual(canvas.zoom, expected_preview, places=3)
        self.assertNotAlmostEqual(canvas.zoom, saved[0], places=3)
        self.assertTrue(QRectF(canvas.rect()).contains(canvas.frame_to_widget(store.node(page["id"])["frame"])))
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 300.0)
        self.assertEqual(self.win.long_position_label.text(), "位置 300/949")

    def test_resizing_viewport_changes_scroll_range_not_full_content_height(self):
        page, slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        self.enter_layout(page)
        before = self.bounds(page)
        full_h = M.get_node(canvas._view_doc(), page["id"])["frame"]["height"]
        store.mutate(lambda doc: M.get_node(doc, page["id"])["frame"].__setitem__("height", 600.0),
                     "改小长页可见窗口", reason="geometry")
        self.pump(5)
        after = self.bounds(page)
        self.assertEqual(store.node(page["id"])["frame"]["height"], 600.0)
        self.assertGreater(after["auto_max_scroll"], before["auto_max_scroll"])
        self.assertAlmostEqual(M.get_node(canvas._view_doc(), page["id"])["frame"]["height"], full_h, places=3)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.assertEqual(self.win.long_size_label.text(), "窗口 1296×600")
        # 内容总高只由文字和模块决定，改可见窗口高度不会改变它；改变的是可滚动范围。
        self.assertEqual(self.win.long_content_label.text(), "内容 1817px")
        self.assertEqual(self.win.long_range_label.text(), f"可滚 {round(after['auto_max_scroll']):g}px")
        # 下方模块仍能被抓到；改的是可见窗口，不是把内容一起改短。
        point = canvas._child_widget_transform(store.node(slot["id"])).map(QPointF(600, 1550)).toPoint()
        self.assertEqual(canvas._hit_node(point), slot["id"])
        store.undo()
        self.pump(5)
        self.assertEqual(store.node(page["id"])["frame"]["height"], 896.0)
        self.assertEqual(self.win.long_range_label.text(), "可滚 949px")
        self.assertEqual(canvas.scroll_edit_id, page["id"])

    def test_simple_mode_exposes_embedded_label_typography_and_page_position_hints(self):
        page, _slot, label, _other = self.load_long_page()
        self.win.store.set_selection([label["id"]])
        self.pump(4)
        self.assertEqual(self.win.inspector.mode, "simple")
        # 选中内嵌模块时长页工作区仍属于它的父长页，能直接切整页或预览。
        self.assertTrue(self.win.long_page_bar.isVisible())
        paths = {b["path"]: b["widget"] for b in self.win.inspector.bindings if b["scope"] == "node"}
        for path in ("props.text", "props.fontFamily", "props.fontWeight", "props.fontSize", "props.lineHeight", "props.align",
                     "frame.x", "frame.y", "frame.width", "frame.height"):
            self.assertIn(path, paths)
        paths["props.fontSize"].spin.setValue(72)
        self.pump(3)
        self.assertEqual(self.win.store.node(label["id"])["props"]["fontSize"], 72)
        self.win.store.finish_edit()
        # 外层长页同样在精简里给出字体/字号/行高/间距，而不是藏到完整属性才可改。
        self.win.store.set_selection([page["id"]])
        self.pump(5)
        props = {b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"}
        for path in ("props.fontFamily", "props.titleSize", "props.subtitleSize", "props.fontSize", "props.lineHeight",
                     "props.letterSpacing", "props.itemGap", "props.contentPadding", "frame.height"):
            self.assertIn(path, props)
        labels = [x.text() for x in self.win.inspector.content.findChildren(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel)]
        self.assertTrue(any("长页可见窗口" in s and "不是总长度" in s for s in labels))
        h_binding = next(b for b in self.win.inspector.bindings if b["scope"] == "node" and b["path"] == "frame.height")
        self.assertIn("不是内容总长度", h_binding["widget"].toolTip())

    def test_rotated_page_preview_stays_available_without_misleading_full_layout_projection(self):
        page, _slot, _label, _other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        normal_tip = self.win.long_layout_button.toolTip()
        store.mutate(lambda doc: M.get_node(doc, page["id"]).__setitem__("rotation", 17.0), "旋转长页", reason="geometry")
        self.pump(5)
        self.assertTrue(self.win.long_page_bar.isVisible())
        self.assertFalse(self.win.long_layout_button.isEnabled())
        self.assertTrue(self.win.long_preview_button.isChecked())
        self.assertIn("旋转", self.win.long_layout_button.toolTip())
        self.win._set_long_page_layout(True)
        self.pump(3)
        self.assertIsNone(canvas.scroll_edit_id)
        store.mutate(lambda doc: M.get_node(doc, page["id"]).__setitem__("rotation", 0.0), "转正长页", reason="geometry")
        self.pump(5)
        self.assertTrue(self.win.long_layout_button.isEnabled())
        # 警告提示不能粘住：恢复可布局后必须回到常态说明。
        self.assertEqual(self.win.long_layout_button.toolTip(), normal_tip)
        self.win._set_long_page_layout(True)
        self.pump(3)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        # 用一个原本会命中的角外旋转条位置验证：布局中该页旋转热区被禁用，避免拖到一半被强制退出。
        corners = canvas._handle_centers(store.node(page["id"]))
        center = canvas._node_center_widget(store.node(page["id"]))
        vector = corners["se"] - center
        length = (vector.x() ** 2 + vector.y() ** 2) ** 0.5
        probe = corners["se"] + QPointF(vector.x() / length * 12.0, vector.y() / length * 12.0)
        self.assertIsNone(canvas._rotate_handle_at(probe))
        # 布局进行中通过属性旋转：自动退出投影并还原进入前视图，不留旋转中的假展开。
        store.mutate(lambda doc: M.get_node(doc, page["id"]).__setitem__("rotation", 12.0), "布局中转长页", reason="geometry")
        self.pump(5)
        self.assertIsNone(canvas.scroll_edit_id)
        self.assertTrue(canvas.fit_mode)  # 进入前为适应窗口，退出仍为自动适配。
        self.assertTrue(self.win.long_preview_button.isChecked())
        self.assertFalse(self.win.long_layout_button.isEnabled())

    def test_selection_changes_and_global_preview_never_leave_a_stale_layout_overlay(self):
        page, _slot, label, other = self.load_long_page()
        canvas, store = self.win.canvas, self.win.store
        self.enter_layout(page)
        store.set_selection([label["id"]])
        self.pump(4)
        self.assertEqual(canvas.scroll_edit_id, page["id"])
        self.assertTrue(self.win.long_page_bar.isVisible())
        store.set_selection([other["id"]])
        self.pump(4)
        self.assertIsNone(canvas.scroll_edit_id)
        # 条带保留固定高度并显示如何进入，避免收起时画布突然变高重拟合；模式按钮不适用于普通节点。
        self.assertTrue(self.win.long_page_bar.isVisible())
        self.assertFalse(self.win.long_layout_button.isVisible())
        self.assertFalse(self.win.long_preview_button.isVisible())
        self.assertIn("选中长页", self.win.long_size_label.text())
        self.assertNotIn("可见窗口", self.win.status_left.text())
        store.set_selection([page["id"]])
        self.pump(4)
        self.assertTrue(self.win.long_page_bar.isVisible())
        self.enter_layout(page)
        self.win._set_preview(True)
        self.pump(5)
        self.assertIsNone(canvas.scroll_edit_id)
        self.assertFalse(self.win.long_page_bar.isVisible())
        self.win._set_preview(False)
        self.pump(5)
        self.assertTrue(self.win.long_page_bar.isVisible())
        self.assertTrue(self.win.long_preview_button.isChecked())


if __name__ == "__main__":
    unittest.main()
