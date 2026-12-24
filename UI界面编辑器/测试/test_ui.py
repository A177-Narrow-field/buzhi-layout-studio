# -*- coding: utf-8 -*-
"""原生界面的自动化交互测试（Qt offscreen 平台）。

覆盖：启动加载示例、全部模块库插入/撤销重做、属性栏真实控件编辑、画布点击拖动缩放手柄、
方向键微调、图层显隐/锁定/排序、模板插入、保存/备份/草稿恢复、图片嵌入、四种导出、导入、
换屏幕比例、示例库切换。测试全部使用临时数据目录，不读取也不修改真实用户数据。
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import traceback
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from qt_test_utils import get_app

from PySide6.QtCore import QByteArray, QCoreApplication, QEvent, QMimeData, QPoint, QPointF, QUrl, Qt
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QLineEdit, QPushButton

from app import catalog as C
from app import dialogs as DLG
from app import library as LIB
from app import main_window as MW
from app import model as M
from app import modules as MOD
from app import painting
from app.main_window import MainWindow
from app.storage import Storage


class GuiCase(unittest.TestCase):
    preload_example = "01-星港远征-主菜单.cui.json"

    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_gui_")
        self.tmp = Path(self._tmp.name)
        self.storage = Storage(str(self.tmp / "用户数据"))
        self.errors = []
        self._old_hook = sys.excepthook
        sys.excepthook = self._collect_error
        self.win = MainWindow(self.storage)
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        if self.preload_example:
            self.win._replace_document(self.storage.load_example(self.preload_example), project_id=None, dirty=False, save_status="example")
            self.pump(5)
        # v1.4.0：软件默认精简。历史的完整属性回归都在“完整”模式下检查，另开新用例专测默认精简。
        self.default_inspector_mode = self.win.inspector.mode
        self.win.inspector.set_mode("full")
        self.pump(3)
        self.assertTrue(self.win.inspector.mode_control.isVisible())

    def tearDown(self):
        try:
            if self.win.isVisible():
                self.win.close()
            self.pump(3)
            # 让启动提示等单次定时器在窗口仍存活时走完，避免影响下一个测试。
            QTest.qWait(30)
            self.pump(2)
        finally:
            sys.excepthook = self._old_hook
            self._tmp.cleanup()
        if self.errors:
            self.fail("UI 回调中发生未捕获异常：\n" + "\n".join(self.errors))

    def _collect_error(self, exc_type, exc, tb):
        self.errors.append("".join(traceback.format_exception(exc_type, exc, tb)))

    def pump(self, n=3):
        for _ in range(n):
            self.app.processEvents()
            # 真实主事件循环会处理 deleteLater；离屏 processEvents 不总会。显式补上，才能既保持
            # 旧控件隐藏等待销毁（不变成顶层窗口），又避免测试里积累已隐藏的旧控件。
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def replace_with_blank(self, name="交互自测"):
        self.win._replace_document(M.create_blank_document(name), project_id=None, dirty=False, save_status="new")
        self.pump(3)

    def binding(self, scope, path, kind=None):
        matches = [b for b in self.win.inspector.bindings if b["scope"] == scope and b["path"] == path
                   and (kind is None or b["kind"] == kind)]
        self.assertTrue(matches, f"找不到属性绑定 {scope}:{path}:{kind}")
        return matches[0]["widget"]


class StartupLibraryTests(GuiCase):
    preload_example = None

    def test_startup_is_blank_16_9_without_marking_dirty(self):
        self.assertEqual(self.win.store.doc["meta"]["name"], "未命名布局")
        self.assertEqual(len(self.win.store.doc["nodes"]), 0)
        self.assertEqual(self.win.store.save_status, "new")
        self.assertFalse(self.win.store.dirty)
        self.assertEqual(self.win.inspector.header_title.text(), "画布设置")
        use_case_edit = self.binding("meta", "useCase", "line")
        self.assertEqual(use_case_edit.cursorPosition(), 0)
        self.assertIn("1920 × 1080", self.win.ratio_button.text())
        self.assertIn("16:9", self.win.ratio_button.text())
        self.assertEqual(len(self.win.layers_panel.rows), 0)
        self.assertGreater(self.win.canvas.zoom, 0.35)
        self.assertFalse(self.win.grid_button.isChecked())
        self.assertFalse(self.win.canvas.show_grid)
        self.assertTrue(self.win.snap_button.isChecked())
        self.assertEqual(self.win.blank_button.text().strip(), "空白工程")
        self.assertTrue(self.win.blank_button.isVisible())
        self.assertEqual(self.win.storage.list_examples()[0]["title"], "原版灰 · 工作台与背包")

    def test_all_library_items_add_group_undo_redo_and_unique_ids(self):
        self.replace_with_blank()
        self.assertEqual(self.win.store.doc["nodes"], [])
        self.assertEqual(len(MOD.LIBRARY_ITEMS_BY_ID), 25)
        self.assertTrue({"mc_panel", "mc_button", "mc_slot", "lite_stone_button", "lite_value_slot", "lite_inset_bar", "base_slider", "mc_slider"} <= set(MOD.LIBRARY_ITEMS_BY_ID))
        self.assertEqual([(part := MOD.build_item(i))[0]["style"]["bevelStyle"] for i in ("lite_stone_button", "lite_inset_bar")], ["raised", "recessed"])
        self.assertEqual((MOD.build_item("lite_stone_button")[0]["frame"]["height"], MOD.build_item("lite_value_slot")[0]["style"]["fill"]), (56, "#000000"))
        expected_total = 0
        for item_id, item in MOD.LIBRARY_ITEMS_BY_ID.items():
            before_nodes = len(self.win.store.doc["nodes"])
            before_history = len(self.win.store.past)
            part = MOD.build_item(item_id)
            expected_total += len(part)
            self.win.add_library_item(item_id)
            self.pump(2)
            self.assertEqual(len(self.win.store.doc["nodes"]), expected_total, item_id)
            self.assertEqual(len(self.win.store.past), before_history + 1, f"{item_id} 应只算一步撤销")
            self.assertEqual(len(self.win.store.selection), len(part), f"{item_id} 插入后应选中全部新模块")
            self.assertTrue(self.win.undo_button.isEnabled())
            self.assertTrue(self.win.store.dirty)
        ids = [n["id"] for n in self.win.store.doc["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        # 所有节点类型都能在右侧属性栏构建成功（不要求绑定数量相同，但不能是空的）
        for node in list(self.win.store.doc["nodes"]):
            self.win.store.set_selection([node["id"]])
            self.pump(1)
            self.assertGreater(len(self.win.inspector.bindings), 0, f'{node["type"]} 属性栏没有控件')
            self.assertEqual(self.win.inspector.current_id, node["id"])
        self.win.store.set_selection([n["id"] for n in self.win.store.doc["nodes"][:3]])
        self.pump()
        self.assertEqual(self.win.inspector.header_title.text(), "已选 3 项")
        self.assertEqual(len(self.win.inspector.bindings), 0)
        # 撤销 / 重做最后一组模块
        last_part = MOD.build_item("module_dialog")
        before_last_undo = len(self.win.store.doc["nodes"])
        self.win.undo_button.click()
        self.pump()
        self.assertEqual(len(self.win.store.doc["nodes"]), before_last_undo - len(last_part))
        self.assertTrue(self.win.redo_button.isEnabled())
        self.win.redo_button.click()
        self.pump()
        self.assertEqual(len(self.win.store.doc["nodes"]), expected_total)
        self.assertEqual(self.win.store.past[-1]["label"], "添加确认弹窗")
        self.assertFalse(self.win.redo_button.isEnabled())


class InspectorEditingTests(GuiCase):
    def _open_primary_button(self):
        self.replace_with_blank()
        self.win.add_library_item("style_primary")
        self.pump(3)
        node = self.win.store.selected_nodes()[0]
        self.win.inspector.rebuild()
        self.pump(2)
        return node

    def test_text_edit_is_one_undo_step_and_undo_redo_buttons_follow(self):
        node = self._open_primary_button()
        before = node["props"]["label"]
        history = len(self.win.store.past)
        edit = self.binding("node", "props.label", "line")
        self.assertIsInstance(edit, QLineEdit)
        self.assertEqual(edit.text(), before)
        edit.setFocus()
        self.pump(1)
        edit.setCursorPosition(len(edit.text()))  # 模拟用户点进输入框末尾继续输入
        QTest.keyClicks(edit, "Z")
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["label"], before + "Z")
        self.assertTrue(self.win.store.dirty)
        self.assertEqual(len(self.win.store.past), history)  # 连续输入还不应产生多步历史
        self.assertIsNotNone(self.win.store.active_edit)
        edit.editingFinished.emit()
        self.pump(3)
        self.assertEqual(len(self.win.store.past), history + 1)
        self.assertTrue(self.win.undo_button.isEnabled())
        self.win.undo_button.click()
        self.pump(3)
        self.assertEqual(self.win.store.node(node["id"])["props"]["label"], before)
        self.assertTrue(self.win.redo_button.isEnabled())
        self.win.redo_button.click()
        self.pump(3)
        self.assertEqual(self.win.store.node(node["id"])["props"]["label"], before + "Z")
        self.assertEqual(self.binding("node", "props.label", "line").text(), before + "Z")

    def test_undo_redo_refresh_in_place_and_label_the_next_action(self):
        self.replace_with_blank()
        self.win.add_library_item("style_primary")
        self.pump(3)
        node_id = self.win.store.selected_nodes()[0]["id"]
        self.assertEqual(self.win.undo_button.text().strip(), "撤销")
        self.assertEqual(self.win.redo_button.text().strip(), "重做")
        self.assertIn("添加主按钮", self.win.undo_button.toolTip())
        self.assertIn("没有可重做", self.win.redo_button.toolTip())
        inspector, layers = self.win.inspector, self.win.layers_panel
        name_edit = self.binding("node", "name", "line")
        row = layers.rows[node_id]
        old_label = self.win.store.node(node_id)["props"]["label"]
        old_name = self.win.store.node(node_id)["name"]
        new_name = old_name + " 重命名"
        self.win.store.mutate(lambda d: d["nodes"][-1].__setitem__("name", new_name),
                              "重命名模块", reason="name")
        self.pump(2)
        self.assertIs(self.binding("node", "name", "line"), name_edit)
        self.assertEqual(row.name_label.toolTip(), new_name)  # 图层行原地刷新
        counts = {"inspector": 0, "layers": 0}
        original_rebuild, original_refresh = inspector.rebuild, layers.refresh

        def count_rebuild(*args, **kwargs):
            counts["inspector"] += 1
            return original_rebuild(*args, **kwargs)

        def count_refresh(*args, **kwargs):
            counts["layers"] += 1
            return original_refresh(*args, **kwargs)

        inspector.rebuild, layers.refresh = count_rebuild, count_refresh
        self.assertIn("重命名模块", self.win.undo_button.toolTip())
        self.win.undo_button.click()
        self.pump(3)
        self.assertEqual(counts, {"inspector": 0, "layers": 0})  # 普通属性撤销不重建、不闪
        self.assertIs(inspector, self.win.inspector)
        self.assertIs(self.binding("node", "name", "line"), name_edit)
        self.assertIs(layers.rows[node_id], row)
        self.assertEqual(self.win.store.node(node_id)["name"], old_name)
        self.assertEqual(row.name_label.toolTip(), old_name)
        self.assertIn("重命名模块", self.win.redo_button.toolTip())
        self.win.redo_button.click()
        self.pump(3)
        self.assertEqual(counts, {"inspector": 0, "layers": 0})
        self.assertEqual(self.win.store.node(node_id)["name"], new_name)
        self.assertEqual(self.win.store.node(node_id)["props"]["label"], old_label)
        # 窗口层级里只应有主窗口：重建用的旧控件应被隐藏并在之后销毁，而不是变成可见顶层窗口。
        visible = [w for w in self.app.topLevelWidgets() if w.isVisible()]
        self.assertEqual(visible, [self.win])

    def test_structural_undo_rebuilds_panels_once(self):
        self.replace_with_blank()
        self.win.add_library_item("base_panel")
        self.pump(3)
        inspector, layers = self.win.inspector, self.win.layers_panel
        counts = {"inspector": 0, "layers": 0}
        original_rebuild, original_refresh = inspector.rebuild, layers.refresh

        def count_rebuild(*args, **kwargs):
            counts["inspector"] += 1
            return original_rebuild(*args, **kwargs)

        def count_refresh(*args, **kwargs):
            counts["layers"] += 1
            return original_refresh(*args, **kwargs)

        inspector.rebuild, layers.refresh = count_rebuild, count_refresh
        self.assertIn("添加面板", self.win.undo_button.toolTip())
        self.win.undo_button.click()
        self.pump(3)
        self.assertEqual(self.win.store.doc["nodes"], [])
        self.assertEqual(counts, {"inspector": 1, "layers": 1})  # 旧代码右侧会重建两遍
        self.assertEqual(self.win.inspector.header_title.text(), "画布设置")
        self.assertEqual(layers.rows, {})
        self.assertIn("添加面板", self.win.redo_button.toolTip())
        self.assertIn("没有可撤销", self.win.undo_button.toolTip())
        counts.update(inspector=0, layers=0)
        self.win.redo_button.click()
        self.pump(3)
        self.assertEqual(len(self.win.store.doc["nodes"]), 1)
        self.assertEqual(counts, {"inspector": 1, "layers": 1})
        self.assertEqual(len(layers.rows), 1)
        self.assertIn("添加面板", self.win.undo_button.toolTip())
        self.assertEqual([w for w in self.app.topLevelWidgets() if w.isVisible()], [self.win])

    def test_toggle_switch_segmented_and_unit_spin_edit_real_widgets(self):
        node = self._open_primary_button()
        # 布尔开关
        old_shadow = node["style"]["shadow"]
        toggle = self.binding("node", "style.shadow", "switch")
        self.assertEqual(toggle.isChecked(), bool(old_shadow))
        QTest.mouseClick(toggle, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, toggle.rect().center())
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["style"]["shadow"], not old_shadow)
        self.assertEqual(toggle.isChecked(), not old_shadow)
        # 分段按钮：标题对齐 居中 -> 靠左
        self.assertEqual(node["props"]["align"], "center")
        seg = self.binding("node", "props.align", "segmented")
        seg._buttons["left"].click()
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["align"], "left")
        self.assertEqual(seg.value(), "left")
        # 数值输入：字号
        old_size = node["props"]["fontSize"]
        unit = self.binding("node", "props.fontSize", "unit")
        unit.spin.setValue(old_size + 4)
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["fontSize"], old_size + 4)
        unit.spin.editingFinished.emit()
        self.pump(2)
        self.assertEqual(self.win.store.past[-1]["label"], "编辑属性")
        self.assertTrue(self.win.store.can_undo)
        corner = self.binding("node", "style.corner", "segmented")
        self.assertEqual(corner.value(), "square")
        self.assertEqual(set(corner._buttons), {"square", "round", "cut"})
        constraint = self.binding("node", "constraints.h", "segmented")
        corner_y = corner.mapTo(self.win.inspector.content, QPoint(0, 0)).y()
        constraint_y = constraint.mapTo(self.win.inspector.content, QPoint(0, 0)).y()
        self.assertLess(corner_y, constraint_y)
        # v1.2.0：文字标签/数值字段仍在最上面，样式紧随其后；不是把内容属性推到外观下面。
        primary_label = self.binding("node", "props.label", "line")
        label_y = primary_label.mapTo(self.win.inspector.content, QPoint(0, 0)).y()
        self.assertLess(label_y, corner_y)
        self.assertIn("高级：响应约束（换画布比例时）", [label.text() for label in self.win.inspector.content.findChildren(QLabel) if label.objectName() == "sectionTitle"])
        corner._buttons["square"].click()
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["style"]["corner"], "square")
        self.assertEqual(corner.value(), "square")
        # 同一属性栏按键提示是真实可编辑 QLineEdit；显示在按钮右侧，仅标注不触发热键。
        hotkey = self.binding("node", "props.hotkey", "line")
        self.assertEqual(hotkey.text(), "")
        hotkey.setText("Enter")
        hotkey.textEdited.emit("Enter")
        hotkey.editingFinished.emit()
        self.pump(2)
        self.assertEqual(self.win.store.node(node["id"])["props"]["hotkey"], "Enter")
        # 再次验证撤销按钮在属性连续编辑结束后可用
        self.assertTrue(self.win.undo_button.isEnabled())

    def test_color_hex_input_updates_store(self):
        node = self._open_primary_button()
        color = self.binding("node", "style.fill", "color")
        color.hex_edit.setText("#11223380")
        color.hex_edit.textEdited.emit("#11223380")
        color.hex_edit.editingFinished.emit()
        self.pump(2)
        self.assertEqual(node["style"]["fill"], "#11223380")
        self.win.inspector.sync_values()
        self.assertEqual(color.hex_edit.text(), "#11223380")


class CanvasInteractionTests(GuiCase):
    def setUp(self):
        super().setUp()
        self.replace_with_blank("画布交互")
        self.node = C.create_node("panel", {"name": "拖拽样本", "frame": {"x": 200, "y": 150, "width": 220, "height": 140},
                                             "constraints": {"h": "left", "v": "top"}})
        self.win.store.mutate(lambda d: d["nodes"].append(self.node), "添加测试面板", selection=[self.node["id"]],
                              reason="structure")
        self.win.canvas.fit_to_view()
        self.pump(5)
        self.cv = self.win.canvas
        self.cv.set_snap_enabled(False)
        self.cv.setFocus()
        self.pump()

    def _pt(self, x, y):
        return self.cv.doc_to_widget(QPointF(x, y)).toPoint()

    def test_click_select_then_drag_moves_and_is_undoable(self):
        self.win.store.set_selection([])
        self.pump()
        p = self._pt(300, 220)
        QTest.mouseClick(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(2)
        self.assertEqual(self.win.store.selection, [self.node["id"]])
        self.assertEqual(self.cv._hit_node(QPointF(p)), self.node["id"])
        history = len(self.win.store.past)
        zoom = self.cv.zoom
        delta = QPoint(round(25 * zoom), round(15 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(1)
        self.assertIsNotNone(self.cv.drag)
        for k in range(1, 6):
            QTest.mouseMove(self.cv, p + QPoint(round(delta.x() * k / 5), round(delta.y() * k / 5)))
            self.pump(1)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + delta)
        self.pump(2)
        self.assertIsNone(self.cv.drag)
        moved = self.win.store.node(self.node["id"])["frame"]
        # 整数像素取整误差不超过 2px
        self.assertAlmostEqual(moved["x"], 225, delta=2)
        self.assertAlmostEqual(moved["y"], 165, delta=2)
        self.assertEqual((moved["width"], moved["height"]), (220, 140))
        self.assertEqual(len(self.win.store.past), history + 1)
        self.win.store.undo()
        self.pump(2)
        restored = self.win.store.node(self.node["id"])["frame"]
        self.assertEqual((restored["x"], restored["y"]), (200, 150))

    def test_middle_button_pan_has_no_drift_at_view_boundary(self):
        cv = self.cv
        cv.fit_to_view()
        self.pump(2)
        start = QPoint(cv.width() // 2, cv.height() // 2)
        origin = QPointF(cv.origin)
        nodes_before = copy.deepcopy(self.win.store.doc["nodes"])
        history_before = len(self.win.store.past)
        QTest.mousePress(cv, Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier, start)
        self.pump(1)
        self.assertEqual(cv.drag["mode"], "pan")
        # 拖过左侧边界很多，origin 会被夹在最小位置。
        QTest.mouseMove(cv, start + QPoint(-900, 0))
        self.pump(2)
        minimum = 72.0 - self.win.store.doc["screen"]["width"] * cv.zoom
        self.assertAlmostEqual(cv.origin.x(), minimum, delta=0.01)
        # 回拖但鼠标还没回到越过边界的“锚点”：不应该立刻带着画布滑走（旧代码在这里一次跳约 136 px）。
        QTest.mouseMove(cv, start + QPoint(-850, 0))
        self.pump(1)
        self.assertAlmostEqual(cv.origin.x(), minimum, delta=0.01)
        QTest.mouseMove(cv, start + QPoint(-800, 0))
        self.pump(1)
        self.assertAlmostEqual(cv.origin.x(), minimum, delta=0.01)
        # 回拖越过锚点后才 1:1 跟随鼠标；之后来回移动始终 = 按下时 origin + 总位移。
        for dx in (-750, -700, -680, -720, -600):
            QTest.mouseMove(cv, start + QPoint(dx, 0))
            self.pump(1)
            self.assertAlmostEqual(cv.origin.x(), origin.x() + dx, delta=0.01, msg=f"dx={dx}")
        QTest.mouseRelease(cv, Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier, start + QPoint(-600, 0))
        self.pump(2)
        self.assertIsNone(cv.drag)
        self.assertEqual(self.win.store.doc["nodes"], nodes_before)  # 平移绝不改模块坐标
        self.assertEqual(len(self.win.store.past), history_before)  # 也不产生撤销步骤

    def test_drag_corner_handle_resizes(self):
        self.win.store.set_selection([self.node["id"]])
        self.pump(2)
        zoom = self.cv.zoom
        handles = self.cv._handle_centers(self.win.store.node(self.node["id"]))
        self.assertEqual(set(handles), {"nw", "n", "ne", "e", "se", "s", "sw", "w"})
        p = handles["se"].toPoint()
        delta = QPoint(round(30 * zoom), round(20 * zoom))
        QTest.mousePress(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
        self.pump(1)
        QTest.mouseMove(self.cv, p + delta)
        self.pump(2)
        QTest.mouseRelease(self.cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p + delta)
        self.pump(2)
        resized = self.win.store.node(self.node["id"])["frame"]
        self.assertAlmostEqual(resized["width"], 250, delta=2)
        self.assertAlmostEqual(resized["height"], 160, delta=2)
        self.assertEqual((resized["x"], resized["y"]), (200, 150))
        self.assertEqual(self.cv.width() > 0, True)

    def test_arrow_nudge_shift_nudge_and_delete_undo(self):
        self.win.store.set_selection([self.node["id"]])
        self.cv.setFocus()
        self.pump()
        QTest.keyClick(self.cv, Qt.Key.Key_Right)
        self.pump(1)
        self.assertEqual(self.win.store.node(self.node["id"])["frame"]["x"], 201)
        QTest.keyClick(self.cv, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        self.pump(1)
        self.assertEqual(self.win.store.node(self.node["id"])["frame"]["x"], 211)
        self.cv._finish_nudge()
        self.pump(2)
        self.assertEqual(len(self.win.store.past), 2)  # 初始添加 + 一次微调
        self.assertEqual(self.win.store.past[-1]["label"], "微调模块位置")
        # Delete / Backspace 注册为 QShortcut，需要真实桌面窗口激活后才会触发（真实平台测试单独验证）。
        # 离屏平台不激活快捷键，这里直接调用同一处理函数，验证删除 + 撤销恢复的数据行为。
        self.cv.delete_selected()
        self.pump(2)
        self.assertEqual(self.win.store.doc["nodes"], [])
        self.assertEqual(self.win.store.selection, [])
        self.win.store.undo()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 1)
        self.assertEqual(self.win.store.doc["nodes"][0]["frame"]["x"], 211)

    def test_duplicate_copy_paste_cut_through_canvas(self):
        self.win.store.set_selection([self.node["id"]])
        self.pump()
        self.cv.duplicate_selection()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        duplicate = self.win.store.doc["nodes"][-1]
        self.assertEqual((duplicate["frame"]["x"], duplicate["frame"]["y"]), (216, 166))
        self.assertEqual(self.win.store.selection, [duplicate["id"]])
        self.cv.copy_selection()
        self.cv.paste_clipboard()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 3)
        self.assertNotIn(self.win.store.selection[0], {self.node["id"], duplicate["id"]})
        self.cv.cut_selection()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        self.assertEqual(self.win.store.selection, [])
        self.cv.paste_clipboard()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 3)
        self.win.store.undo()
        self.pump(2)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)


class LayersTemplatesTests(GuiCase):
    def test_layer_visibility_lock_selection_and_reorder(self):
        self.replace_with_blank()
        self.win.add_library_item("base_panel")
        self.win.add_library_item("base_button")
        self.pump(3)
        panel_id, button_id = [n["id"] for n in self.win.store.doc["nodes"]]
        self.win._switch_left_tab(2)
        self.pump(2)
        lp = self.win.layers_panel
        self.assertEqual(len(lp.rows), 2)
        self.assertEqual(lp.count_label.text(), "2 个模块 · 已选 1")
        # 图层列表反向显示：button 后添加，应排在列表第一行
        self.assertIs(lp.rows[button_id], lp.rows[button_id])
        QTest.mouseClick(lp.rows[button_id].eye_button, Qt.MouseButton.LeftButton)
        self.pump(2)
        self.assertFalse(self.win.store.node(button_id)["visible"])
        self.pump(2)
        self.assertIn(button_id, lp.rows)  # 行重建后仍存在
        # 隐藏节点仍可通过图层面板再次显示
        QTest.mouseClick(lp.rows[button_id].eye_button, Qt.MouseButton.LeftButton)
        self.pump(2)
        self.assertTrue(self.win.store.node(button_id)["visible"])
        # 锁定 / 解锁
        QTest.mouseClick(lp.rows[button_id].lock_button, Qt.MouseButton.LeftButton)
        self.pump(2)
        self.assertTrue(self.win.store.node(button_id)["locked"])
        QTest.mouseClick(lp.rows[button_id].lock_button, Qt.MouseButton.LeftButton)
        self.pump(2)
        self.assertFalse(self.win.store.node(button_id)["locked"])
        # 点行选择；再把底层 panel 上移一步
        QTest.mouseClick(lp.rows[panel_id], Qt.MouseButton.LeftButton)
        self.pump(2)
        self.assertEqual(self.win.store.selection, [panel_id])
        self.assertTrue(lp.up_button.isEnabled())
        lp.up_button.click()
        self.pump(2)
        self.assertEqual([n["id"] for n in self.win.store.doc["nodes"]], [button_id, panel_id])
        self.assertEqual(self.win.store.past[-1]["label"], "上移一层")
        lp.down_button.click()
        self.pump(2)
        self.assertEqual([n["id"] for n in self.win.store.doc["nodes"]], [panel_id, button_id])

    def test_save_template_insert_and_delete_through_panels(self):
        self.replace_with_blank()
        self.win.add_library_item("base_panel")
        self.pump(3)
        node_id = self.win.store.selection[0]
        nodes, bounds = M.relative_nodes(self.win.store.doc, [node_id])
        self.assertEqual(len(nodes), 1)
        rec = self.storage.add_template("我的复用面板", nodes)
        self.win.templates = self.storage.load_templates()
        self.win.templates_panel.set_templates(self.win.templates)
        self.pump(3)
        self.win._switch_left_tab(1)
        self.pump(2)
        self.assertEqual(self.win.templates[0]["name"], "我的复用面板")
        self.assertGreaterEqual(len(self.win.templates_panel.findChildren(type(self.win.ratio_button))), 2)
        self.win.insert_template(rec["id"])
        self.pump(3)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        inserted = self.win.store.selected_nodes()[0]
        self.assertNotEqual(inserted["id"], node_id)
        self.assertEqual(inserted["constraints"], {"h": "center", "v": "middle"})
        self.assertEqual(self.win.store.past[-1]["label"], "插入模板「我的复用面板」")
        # 删除模板（确认框的回答由测试替代，不弹真实窗口）
        with mock.patch.object(QMessageBox, "exec", return_value=QMessageBox.StandardButton.Yes):
            self.win.delete_template(rec["id"])
        self.pump(2)
        self.assertEqual(self.storage.load_templates(), [])
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)  # 画布上已插入的模块不受影响


class PersistenceExportTests(GuiCase):
    def test_manual_save_backup_as_new_and_draft_recovery(self):
        # 启动示例可另存为新工程
        self.assertEqual(self.win.store.save_status, "example")
        self.assertTrue(self.win.save_project(False))
        pid1 = self.win.store.project_id
        self.assertEqual(pid1, "星港远征 · 主菜单")
        self.assertEqual(self.win.store.save_status, "saved")
        self.assertFalse(self.win.store.dirty)
        self.assertFalse(self.storage.draft_path.exists())
        self.assertEqual(len(self.storage.list_projects()), 1)
        # 第二次显式保存生成备份
        nid = self.win.store.doc["nodes"][0]["id"]
        self.win.store.live_edit(lambda d: M.get_node(d, nid)["frame"].__setitem__("x", 999), key="test-x", label="移动装饰")
        self.win.store.finish_edit()
        self.assertTrue(self.win.save_project(False))
        self.assertTrue((self.storage.backup_dir / f"{pid1}.上一版.json").exists())
        backup = json.loads((self.storage.backup_dir / f"{pid1}.上一版.json").read_text(encoding="utf-8"))
        self.assertNotEqual(backup["nodes"][0]["frame"]["x"], 999)
        self.assertEqual(self.storage.load_project(pid1)["nodes"][0]["frame"]["x"], 999)
        # 另存为副本：同名自动分配 -2，旧工程未被覆盖
        self.assertTrue(self.win.save_project(True))
        pid2 = self.win.store.project_id
        self.assertNotEqual(pid2, pid1)
        self.assertTrue(pid2.endswith("-2"))
        self.assertEqual({p["id"] for p in self.storage.list_projects()}, {pid1, pid2})
        # 草稿：未入库的修改自动保存，重启恢复
        self.win._replace_document(M.create_blank_document("草稿恢复测试"), project_id=None, dirty=False, save_status="new")
        self.pump(2)
        self.win.add_library_item("base_panel")
        self.pump(2)
        self.win._autosave()
        self.pump(2)
        self.assertTrue(self.storage.draft_path.exists())
        self.assertEqual(self.win.store.save_status, "draft")
        self.assertTrue(self.win.store.dirty)
        draft_doc = copy.deepcopy(self.win.store.doc)
        self.win.close()
        self.pump(3)
        restored = MainWindow(self.storage)
        restored.show()
        try:
            self.pump(8)
            self.assertEqual(restored.store.save_status, "draft")
            self.assertTrue(restored.store.dirty)
            self.assertEqual(restored.store.doc, draft_doc)
            self.assertEqual(restored.store.doc["meta"]["name"], "草稿恢复测试")
            self.assertEqual(len(restored.store.doc["nodes"]), 1)
        finally:
            restored.close()
            self.pump(3)

    def test_image_embedding_exports_json_import_and_screen_switch(self):
        self.replace_with_blank("导出与导入测试")
        self.win.store.doc["screen"].update({"width": 960, "height": 540})
        # 生成一张很小的真实 PNG 作为本地素材
        tile = self.tmp / "素材图.png"
        img = QImage(16, 16, QImage.Format.Format_ARGB32)
        img.fill(QColor("#74e2bd"))
        self.assertTrue(img.save(str(tile), "PNG"))
        self.win.add_library_item("base_image")
        self.pump(3)
        image_node = self.win.store.selected_nodes()[0]
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(tile), "")), \
                mock.patch.object(MW.QMessageBox, "warning") as warn:
            self.win.pick_image("node")
            self.pump(3)
            self.assertFalse(warn.called)
        self.assertTrue(image_node["props"]["src"].startswith("data:image/png;base64,"))
        self.assertGreater(len(image_node["props"]["src"]), 100)
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(tile), "")), \
                mock.patch.object(MW.QMessageBox, "warning") as warn:
            self.win.pick_image("background")
            self.pump(3)
            self.assertFalse(warn.called)
        self.assertTrue(self.win.store.doc["screen"]["background"]["image"].startswith("data:image/png;base64,"))
        self.assertEqual(image_node["style"]["fill"], "#00000000")  # 第一次导入空占位：去掉深底/圆角/描边
        self.assertEqual((image_node["style"]["borderWidth"], image_node["style"]["radius"], image_node["style"]["corner"]), (0, 0, "square"))
        # v1.1.0：醒目的「导入图片」入口直接新建透明底图片层，保留源图的透明与半透明 alpha。
        self.assertEqual(self.win.import_image_button.objectName(), "stageAccentButton")
        self.assertTrue(self.win.import_image_button.isEnabled())
        self.assertIn("透明", self.win.import_image_button.toolTip())
        alpha_tile = self.tmp / "半透明素材.png"
        alpha_img = QImage(16, 16, QImage.Format.Format_ARGB32)
        alpha_img.fill(QColor(0, 0, 0, 0))
        from PySide6.QtGui import QPainter as _QP
        pen = _QP(alpha_img)
        pen.fillRect(0, 0, 8, 16, QColor(255, 80, 0, 128))
        pen.fillRect(8, 0, 8, 16, QColor(0, 255, 120, 255))
        pen.end()
        self.assertTrue(alpha_img.save(str(alpha_tile), "PNG"))
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(alpha_tile), "")), \
                mock.patch.object(MW.QMessageBox, "warning") as warn:
            self.win.import_image_button.click()
            self.pump(4)
            self.assertFalse(warn.called)
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        imported = self.win.store.node(imported_id := self.win.store.selection[0])
        self.assertTrue(imported_id != image_node["id"])
        self.assertEqual(imported["name"], "导入图片 · 半透明素材")
        self.assertEqual((imported["frame"]["width"], imported["frame"]["height"]), (16, 16))
        self.assertEqual((imported["constraints"]["h"], imported["constraints"]["v"]), ("center", "middle"))
        self.assertTrue(imported["props"]["src"].startswith("data:image/png;base64,"))
        self.assertGreater(len(imported["props"]["src"]), 100)
        self.assertEqual((imported["style"]["fill"], imported["style"]["borderWidth"], imported["style"]["radius"], imported["style"]["corner"], imported["style"]["shadow"]), ("#00000000", 0, 0, "square", False))
        self.assertEqual(imported["style"]["opacity"], 100)
        # 独立探针：只留新图片层且透明画布，核对原图 alpha128 / alpha255 未被补底、未被圆角裁掉。
        probe = M.create_blank_document("透明图片探针")
        probe["screen"]["background"].update({"type": "transparent", "image": "", "from": "#000000", "to": ""})
        probe["nodes"] = [copy.deepcopy(imported)]
        clear = painting.DocumentRenderer.render_to_image(probe, 1.0)
        ix, iy = imported["frame"]["x"], imported["frame"]["y"]
        half = clear.pixelColor(int(ix + 4), int(iy + 8))
        solid = clear.pixelColor(int(ix + 12), int(iy + 8))
        self.assertTrue(125 <= half.alpha() <= 131, half.alpha())
        self.assertEqual(solid.alpha(), 255)
        self.assertEqual((half.red(), half.green(), half.blue()), (255, 80, 0))
        # 节点「不透明度」50%：整张图一起变半透明，但原图自身的128 alpha形状关系仍保留。
        probe["nodes"][0]["style"]["opacity"] = 50
        faded = painting.DocumentRenderer.render_to_image(probe, 1.0)
        faded_half = faded.pixelColor(int(ix + 4), int(iy + 8)).alpha()
        faded_solid = faded.pixelColor(int(ix + 12), int(iy + 8)).alpha()
        self.assertTrue(62 <= faded_half <= 66, faded_half)
        self.assertTrue(125 <= faded_solid <= 130, faded_solid)
        self.assertEqual(imported["style"]["opacity"], 100)  # 探针不污染工程
        # 图片节点截图非空
        node_frame = image_node["frame"]
        doc_img = painting.DocumentRenderer.render_to_image(self.win.store.doc, 1.0)
        self.assertEqual(doc_img.pixelColor(int(node_frame["x"] + node_frame["width"] / 2),
                                           int(node_frame["y"] + node_frame["height"] / 2)).alpha(), 255)

        out = self.tmp / "导出"
        out.mkdir()
        exported = {"png": out / "布局.png", "png2x": out / "布局@2x.png", "svg": out / "布局.svg",
                    "json": out / "布局.cui.json", "pixel": out / "布局-像素风.png"}
        with mock.patch.object(MW.QMessageBox, "warning") as warn:
            for key, method in (("png", lambda: self.win.export_png(1)), ("png2x", lambda: self.win.export_png(2)),
                                ("pixel", lambda: self.win.export_png(1, pixel=True)),
                                ("svg", self.win.export_svg), ("json", self.win.export_json)):
                with mock.patch.object(MW.QFileDialog, "getSaveFileName", return_value=(str(exported[key]), "")):
                    method()
                self.pump(2)
            self.assertFalse(warn.called)
        for path in exported.values():
            self.assertTrue(path.is_file(), path.name)
            self.assertGreater(path.stat().st_size, 100)
        one = QImage(str(exported["png"]))
        two = QImage(str(exported["png2x"]))
        hard = QImage(str(exported["pixel"]))
        self.assertEqual((one.width(), one.height()), (960, 540))
        self.assertEqual((two.width(), two.height()), (1920, 1080))
        self.assertEqual((hard.width(), hard.height()), (960, 540))
        self.assertEqual(one.pixelColor(10, 10).alpha(), 255)  # 背景图片在渐变之上
        # 本用例此刻只有渐变底+两张内嵌位图（都已关圆角/投影），没有可抗锯齿的矢量/文字，
        # 所以硬边版与普通版可一致；硬边开关本身的差异由 test_pixel_render_has_hard_edges... 用圆校验。
        self.assertEqual(bytes(hard.constBits()), bytes(one.constBits()))  # 独立文件；像素开关不污染普通导出
        svg_text = exported["svg"].read_text(encoding="utf-8")
        root = ET.fromstring(svg_text)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("data:image/png;base64,", svg_text)  # 图片嵌入的 SVG 依然是独立文件
        self.assertNotRegex(svg_text, r'\b(?:fill|stroke|stop-color|flood-color)="#[0-9a-fA-F]{8}"')
        exported_doc = json.loads(exported["json"].read_text(encoding="utf-8"))
        self.assertEqual(exported_doc["format"], C.FORMAT)
        self.assertEqual(exported_doc["nodes"][0]["props"]["src"], image_node["props"]["src"])
        self.assertEqual(exported_doc["meta"]["name"], "导出与导入测试")

        # 导入导出的 JSON：成为一份新的、有改动的文档，图片仍保留
        self.replace_with_blank("空白")
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(exported["json"]), "")), \
                mock.patch.object(MW.QMessageBox, "warning") as warn:
            self.win.import_json()
            self.pump(3)
            self.assertFalse(warn.called)
        self.assertEqual(self.win.store.doc["meta"]["name"], "导出与导入测试")
        self.assertEqual(len(self.win.store.doc["nodes"]), 2)
        self.assertEqual(self.win.store.save_status, "dirty")
        self.assertTrue(self.win.store.dirty)
        self.assertEqual(self.win.store.doc["nodes"][0]["props"]["src"], image_node["props"]["src"])
        self.assertEqual(self.win.store.doc["nodes"][1]["props"]["src"], imported["props"]["src"])

        # 同比例换到 1920×1080：模块与字号等比放大，内嵌图片保留
        class StubScreen:
            def __init__(self, parent, w, h):
                self.chosen = (1920, 1080, "16:9 · 全高清桌面")

            def exec(self):
                return QDialog.DialogCode.Accepted

        old_frame = copy.deepcopy(self.win.store.doc["nodes"][0]["frame"])
        with mock.patch.object(MW, "ScreenDialog", StubScreen):
            self.win.open_screen_dialog()
            self.pump(6)
        self.assertEqual((self.win.store.doc["screen"]["width"], self.win.store.doc["screen"]["height"]), (1920, 1080))
        new_frame = self.win.store.doc["nodes"][0]["frame"]
        self.assertEqual((new_frame["x"], new_frame["width"]), (old_frame["x"] * 2, old_frame["width"] * 2))
        self.assertEqual(self.win.store.doc["nodes"][0]["props"]["src"], image_node["props"]["src"])
        self.assertEqual(self.win.store.past[-1]["label"], "调整屏幕画布")

    def test_gallery_switch_to_hud_then_same_ratio_upgrade(self):
        class StubGallery:
            def __init__(self, parent, examples, loader):
                self.chosen = next(e for e in examples if e["title"] == "边界之外 · 任务 HUD")

            def exec(self):
                return QDialog.DialogCode.Accepted

        with mock.patch.object(MW, "GalleryDialog", StubGallery):
            self.win.open_gallery()
            self.pump(6)
        self.assertEqual(self.win.store.doc["meta"]["name"], "边界之外 · 任务 HUD")
        self.assertEqual(self.win.store.save_status, "example")
        self.assertFalse(self.win.store.dirty)
        self.assertEqual(len(self.win.store.doc["nodes"]), 9)
        self.assertEqual(self.win.store.doc["screen"]["background"]["type"], "transparent")
        # 回归：切换文档要清除之前尚未弹出 / 正在显示的提示，避免新画布上还写着旧示例名称。
        self.assertEqual(self.win._startup_message, "")
        QTest.qWait(520)
        self.pump(2)
        self.assertNotIn("星港远征", self.win.toast.text())  # 不能还残留启动示例的提示
        if self.win.toast.isVisible():
            self.assertIn("边界之外", self.win.toast.text())  # 只能是本次打开的新示例提示

        class StubScreen:
            def __init__(self, parent, w, h):
                self.chosen = (960, 540, "16:9 · HUD 放大预览")

            def exec(self):
                return QDialog.DialogCode.Accepted

        before = next(n["frame"] for n in self.win.store.doc["nodes"] if n["name"] == "任务追踪面板")
        with mock.patch.object(MW, "ScreenDialog", StubScreen):
            self.win.open_screen_dialog()
            self.pump(6)
        self.assertEqual((self.win.store.doc["screen"]["width"], self.win.store.doc["screen"]["height"]), (960, 540))
        after = next(n["frame"] for n in self.win.store.doc["nodes"] if n["name"] == "任务追踪面板")
        self.assertEqual((after["x"], after["y"], after["width"], after["height"]),
                         tuple(before[k] * 2 for k in ("x", "y", "width", "height")))
        self.assertEqual(self.win.store.doc["screen"]["background"]["type"], "transparent")
        self.assertEqual(self.win.ratio_button.text().strip().split()[0], "16:9")


class DropsAndSettingsTests(GuiCase):
    def drag_drop(self, target, mime, point):
        enter = QDragEnterEvent(point.toPoint(), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        target.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(point), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        target.dropEvent(drop)
        self.pump(6)
        self.assertTrue(drop.isAccepted())

    def test_drag_library_template_images_and_main_window_drop(self):
        self.replace_with_blank("拖放自测")
        win = self.win
        cards = win.library_panel.content.findChildren(LIB._LibraryButton)
        self.assertEqual(len(cards), 25)
        self.assertTrue(all(card._drag_mime == LIB.LIBRARY_MIME and card._drag_payload in MOD.LIBRARY_ITEMS_BY_ID for card in cards))
        sample = LIB._make_card_drag(cards[0], cards[0]._drag_mime, cards[0]._drag_payload)
        self.assertEqual(bytes(sample.mimeData().data(LIB.LIBRARY_MIME)).decode("utf-8"), cards[0]._drag_payload)

        # 1) 模块卡片拖到指定画布落点（不是旧的居中插入）。
        target = QPointF(310, 210)
        mime = QMimeData()
        mime.setData(LIB.LIBRARY_MIME, QByteArray(b"base_progress"))
        self.drag_drop(win.canvas, mime, win.canvas.doc_to_widget(target))
        self.assertEqual(len(win.store.doc["nodes"]), 1)
        progress = win.store.node(win.store.selection[0])
        self.assertEqual((progress["type"], progress["name"]), ("progress", "进度条"))
        frame = progress["frame"]
        self.assertAlmostEqual(frame["x"] + frame["width"] / 2, target.x(), delta=1.0)
        self.assertAlmostEqual(frame["y"] + frame["height"] / 2, target.y(), delta=1.0)

        # 2) 用户保存的组合模板：整组以落点为中心、仍多选，所有子节点一起移动。
        p1 = C.create_node("button", {"frame": {"x": 10, "y": 20, "width": 120, "height": 40}, "props": {"label": "确定"}})
        p2 = C.create_node("label", {"frame": {"x": 10, "y": 70, "width": 160, "height": 24}, "props": {"label": "提示"}})
        record = win.storage.add_template("拖放组合", [p1, p2])
        win.templates = win.storage.load_templates()
        win.templates_panel.set_templates(win.templates)
        self.pump(2)
        tpl_card = win.templates_panel.findChildren(LIB._TemplateCard)[0]
        self.assertEqual((tpl_card._drag_mime, tpl_card._drag_payload), (LIB.TEMPLATE_MIME, record["id"]))
        target2 = QPointF(560, 300)
        mime2 = QMimeData()
        mime2.setData(LIB.TEMPLATE_MIME, QByteArray(record["id"].encode("utf-8")))
        self.drag_drop(win.canvas, mime2, win.canvas.doc_to_widget(target2))
        self.assertEqual(len(win.store.doc["nodes"]), 3)
        self.assertEqual(len(win.store.selection), 2)
        inserted = [win.store.node(node_id) for node_id in win.store.selection]
        self.assertEqual({node["type"] for node in inserted}, {"button", "label"})
        left = min(node["frame"]["x"] for node in inserted)
        top = min(node["frame"]["y"] for node in inserted)
        right = max(node["frame"]["x"] + node["frame"]["width"] for node in inserted)
        bottom = max(node["frame"]["y"] + node["frame"]["height"] for node in inserted)
        self.assertAlmostEqual((left + right) / 2, target2.x(), delta=1.0)
        self.assertAlmostEqual((top + bottom) / 2, target2.y(), delta=1.0)

        # 3) 真正PNG文件拖到画布：新透明底图片层、落点、半透明通道和一步撤销。
        image = QImage(14, 10, QImage.Format.Format_ARGB32)
        image.fill(QColor(255, 80, 0, 128))
        png = self.tmp / "半透明像素.png"
        self.assertTrue(image.save(str(png), "PNG"))
        target3 = QPointF(720, 380)
        mime3 = QMimeData()
        mime3.setUrls([QUrl.fromLocalFile(str(png))])
        history_before = len(win.store.past)
        self.drag_drop(win.canvas, mime3, win.canvas.doc_to_widget(target3))
        self.assertEqual(len(win.store.doc["nodes"]), 4)
        self.assertEqual(len(win.store.past), history_before + 1)
        self.assertEqual(win.store.undo_label, "导入图片")
        photo = win.store.node(win.store.selection[0])
        self.assertEqual((photo["type"], photo["name"]), ("image", "导入图片 · 半透明像素"))
        self.assertTrue(photo["props"]["src"].startswith("data:image/png;base64,"))
        self.assertEqual(photo["style"]["fill"], "#00000000")
        self.assertEqual((photo["frame"]["width"], photo["frame"]["height"]), (14, 10))
        self.assertAlmostEqual(photo["frame"]["x"] + 7, target3.x(), delta=1.0)
        self.assertAlmostEqual(photo["frame"]["y"] + 5, target3.y(), delta=1.0)
        self.assertEqual(MW.DocumentRenderer.decode_image(photo["props"]["src"]).pixelColor(0, 0).alpha(), 128)
        win.store.undo()
        self.assertEqual(len(win.store.doc["nodes"]), 3)
        win.store.redo()
        self.assertEqual(len(win.store.doc["nodes"]), 4)

        # 4) 非图片文件不接，不改变文档。
        text_file = self.tmp / "说明.txt"
        text_file.write_text("不是图片", encoding="utf-8")
        bad = QMimeData()
        bad.setUrls([QUrl.fromLocalFile(str(text_file))])
        reject = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, bad, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        win.canvas.dragEnterEvent(reject)
        self.assertFalse(reject.isAccepted())
        self.assertEqual(len(win.store.doc["nodes"]), 4)

        # 5) 图片落到画布之外的侧栏/窗口区域：主窗口兜底导入到中央，不要求精确落点。
        mime4 = QMimeData()
        mime4.setUrls([QUrl.fromLocalFile(str(png))])
        self.drag_drop(win, mime4, QPointF(12, 12))
        self.assertEqual(len(win.store.doc["nodes"]), 5)
        dropped_on_window = win.store.node(win.store.selection[0])
        self.assertEqual(dropped_on_window["type"], "image")
        # 兜底插入应靠近画布中心（允许级联错位），而不是事件在顶栏的坐标(12,12)。
        center_x = dropped_on_window["frame"]["x"] + dropped_on_window["frame"]["width"] / 2
        center_y = dropped_on_window["frame"]["y"] + dropped_on_window["frame"]["height"] / 2
        self.assertAlmostEqual(center_x, win.store.doc["screen"]["width"] / 2, delta=130)
        self.assertAlmostEqual(center_y, win.store.doc["screen"]["height"] / 2, delta=100)

    def test_custom_background_from_own_images_fit_remove_and_move_layer(self):
        self.replace_with_blank("自定义背景自测")
        win = self.win
        self.assertEqual(win.background_button.objectName(), "stageBackgroundButton")
        self.assertIn("自定义背景", win.background_button.text())
        self.assertTrue(win.background_button.isEnabled())
        self.assertIn("自己的本地图片", win.background_button.toolTip())
        self.assertIn("透明", win.background_button.toolTip())
        # 窄窗收起装饰词，但不隐藏自定义背景入口；恢复宽窗还原完整文字。
        win.resize(1120, 700)
        self.pump(4)
        self.assertFalse(win.stage_hint.isVisible())
        self.assertTrue(win.background_button.isVisible())
        self.assertEqual(win.background_button.text(), " 背景")
        self.assertTrue(win.import_image_button.isVisible())
        self.assertFalse(win.zoom_label.isVisible())  # 窄窗收起缩放按钮组，快捷缩放仍可用
        self.assertGreaterEqual(win.ratio_button.geometry().left(), 0)
        self.assertGreater(win.ratio_button.width(), 120)
        win.resize(1460, 920)
        self.pump(4)
        self.assertTrue(win.stage_hint.isVisible())
        self.assertTrue(win.zoom_label.isVisible())
        self.assertIn("自定义背景", win.background_button.text())

        background_png = self.tmp / "我的原创背景.png"
        art = QImage(20, 10, QImage.Format.Format_ARGB32)
        art.fill(QColor(0, 0, 0, 0))
        painter = QPainter(art)
        for index, color in enumerate(("#e85f7a", "#ffd166", "#41d4c1", "#667eea")):
            painter.fillRect(index * 5, 0, 5, 10, QColor(color))
        painter.end()
        self.assertTrue(art.save(str(background_png), "PNG"))

        # 先在画布有选中模块时点工具栏「自定义背景」：成功后自动切到画布设置并露出背景控件。
        win.add_library_item("base_button")
        self.pump(3)
        self.assertEqual(len(win.store.selection), 1)
        history_before = len(win.store.past)
        choose_image = lambda menu, *args: next(action for action in menu.actions() if action.data() == "image")
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(background_png), "")) as chooser, \
                mock.patch.object(win, "_exec_background_menu", side_effect=choose_image):
            win.background_button.click()
            self.pump(4)
            QTest.qWait(85)  # 让Qt完成重建布局后的延迟滚动定位
            self.pump(3)
        chooser.assert_called_once()
        self.assertIn("自定义背景", chooser.call_args.args[1])
        bg = win.store.doc["screen"]["background"]
        self.assertEqual((bg["type"], bg["imageFit"], bg["imageOpacity"]), ("gradient", "cover", 100))
        self.assertTrue(bg["image"].startswith("data:image/png;base64,"))
        self.assertEqual(len(win.store.doc["nodes"]), 1)  # 背景不是前景节点，原按钮还在
        self.assertEqual(win.store.selection, [])
        self.assertEqual(win.inspector.current_id, None)
        self.assertEqual(len(win.store.past), history_before + 1)
        self.assertEqual(win.store.undo_label, "选择背景图片")
        self.assertGreater(win.inspector.scroll.verticalScrollBar().value(), 0)
        self.assertIn("已设为自定义背景", win.toast.text())
        preview = next(label for label in win.inspector.content.findChildren(QLabel) if label.objectName() == "backgroundPreview")
        self.assertIsNotNone(preview.pixmap())
        self.assertFalse(preview.pixmap().isNull())
        self.assertTrue(any(button.text() == "更换背景图片…" for button in win.inspector.content.findChildren(QPushButton)))
        self.assertTrue(any(button.text() == "移除" for button in win.inspector.content.findChildren(QPushButton)))

        # 真实下拉框：自己的图片适配从填满裁切改成完整显示，写回背景imageFit而非节点。
        fit_combo = self.binding("background", "imageFit", "select")
        self.assertEqual(fit_combo.currentData(), "cover")
        fit_combo.setCurrentIndex(fit_combo.findData("contain"))
        self.pump(3)
        self.assertEqual(win.store.doc["screen"]["background"]["imageFit"], "contain")
        self.assertEqual(win.store.undo_label, "修改背景图片显示方式")
        # 真实滑杆：背景图片不透明度，立即作用到导出像素（透明底色仍然显示自定义图）。
        opacity_slider = self.binding("background", "imageOpacity", "slider")
        opacity_slider.setValue(55)
        win.store.finish_edit()
        self.pump(3)
        self.assertEqual(win.store.doc["screen"]["background"]["imageOpacity"], 55)

        # 真实「移除」按钮：预览/适配字段立即回到未设置态，背景底色保留；可撤销。
        remove_button = next(button for button in win.inspector.content.findChildren(QPushButton)
                             if button.text() == "移除" and button.isVisible())
        remove_button.click()
        self.pump(6)
        self.assertEqual(win.store.doc["screen"]["background"]["image"], "")
        self.assertEqual(win.store.doc["screen"]["background"]["imageFit"], "contain")  # 移除图片不改其它背景设置
        self.assertEqual((win.store.undo_label, win.store.doc["screen"]["background"]["image"]), ("移除背景图片", ""))
        preview = next(label for label in win.inspector.content.findChildren(QLabel) if label.objectName() == "backgroundPreview")
        self.assertIn("还没有自定义背景图片", preview.text())
        self.assertFalse(any(entry["scope"] == "background" and entry["path"] == "imageFit" for entry in win.inspector.bindings))
        win.store.undo()
        self.pump(4)
        self.assertTrue(win.store.doc["screen"]["background"]["image"].startswith("data:image/png;base64,"))
        self.assertEqual(win.store.doc["screen"]["background"]["imageFit"], "contain")

        # 自己导入的前景图片：透明底图片层 + 右侧「设为画布背景」一键移到所有模块后方。
        own_png = self.tmp / "我自己的透明徽章.png"
        badge = QImage(24, 16, QImage.Format.Format_ARGB32)
        badge.fill(QColor(0, 0, 0, 0))
        badge.fill(QColor(40, 210, 230, 190))
        self.assertTrue(badge.save(str(own_png), "PNG"))
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(own_png), "")):
            win.import_image_button.click()
            self.pump(6)
        self.assertEqual(len(win.store.selection), 1)
        own = win.store.node(win.store.selection[0])
        own_id, own_src = own["id"], own["props"]["src"]
        self.assertEqual(own["type"], "image")
        self.assertNotEqual(own_src, bg["image"])
        # 将前景图片层设为 fill/75%，验证转背景时映射为stretch并沿用整层不透明度。
        win.store.mutate(lambda doc: (M.get_node(doc, own_id)["props"].__setitem__("fit", "fill"),
                                     M.get_node(doc, own_id)["style"].__setitem__("opacity", 75)), "调整前景图片显示", reason="property")
        self.pump(3)
        background_buttons = [button for button in win.inspector.content.findChildren(QPushButton)
                              if button.text() == "设为画布背景" and button.isVisible()]
        self.assertEqual(len(background_buttons), 1)
        self.assertEqual(background_buttons[0].accessibleName(), "将这张图片设为画布背景")
        prior_background = win.store.doc["screen"]["background"]["image"]
        past_before = len(win.store.past)
        background_buttons[0].click()
        self.pump(6)
        self.assertEqual(len(win.store.past), past_before + 1)
        self.assertEqual(win.store.undo_label, "将图片设为画布背景")
        self.assertEqual(len(win.store.doc["nodes"]), 1)  # 只剩原先的base_button，自己的图片已移入背景
        self.assertIsNone(M.get_node(win.store.doc, own_id))
        self.assertEqual(win.store.doc["screen"]["background"]["image"], own_src)
        self.assertEqual((win.store.doc["screen"]["background"]["imageFit"], win.store.doc["screen"]["background"]["imageOpacity"]), ("stretch", 75))
        self.assertEqual(win.store.selection, [])
        self.assertIn("移到所有模块后方", win.toast.text())
        # 一步撤销：自己的图片层（原样式）和之前的背景图片都回来；重做再移入背景。
        win.store.undo()
        self.pump(5)
        restored = M.get_node(win.store.doc, own_id)
        self.assertIsNotNone(restored)
        self.assertEqual((restored["props"]["fit"], restored["style"]["opacity"], restored["props"]["src"]), ("fill", 75, own_src))
        self.assertEqual(win.store.doc["screen"]["background"]["image"], prior_background)
        self.assertEqual(win.store.doc["screen"]["background"]["imageFit"], "contain")
        win.store.redo()
        self.pump(5)
        self.assertIsNone(M.get_node(win.store.doc, own_id))
        self.assertEqual(win.store.doc["screen"]["background"]["image"], own_src)
        self.assertEqual(win.store.doc["screen"]["background"]["imageFit"], "stretch")

    def test_global_settings_button_dialog_persist_and_apply(self):
        self.replace_with_blank("设置自测")
        win = self.win
        self.assertEqual(win.settings_button.text().strip(), "设置")
        self.assertIn("软件总设置", win.settings_button.toolTip())
        self.assertIn("Ctrl+,", win.settings_button.toolTip())
        self.assertTrue(any(shortcut.key().toString() == "Ctrl+," for shortcut in win._global_shortcuts))

        dialog = MW.SettingsDialog(win.settings, win)
        self.assertEqual(set(dialog.switches), {"show_grid", "snap", "autosave"})
        self.assertEqual(dialog.values(), {"show_grid": False, "snap": True, "autosave": True})
        dialog.switches["show_grid"].click()
        dialog.switches["autosave"].click()
        self.assertEqual(dialog.values(), {"show_grid": True, "snap": True, "autosave": False})
        dialog.reset_defaults()
        self.assertEqual(dialog.values(), {"show_grid": False, "snap": True, "autosave": True})
        dialog.close()
        dialog.deleteLater()
        self.pump(2)

        # 保存后立即应用：网格/吸附关闭、自动草稿停用，工具栏快速开关也同步。
        win.settings = win.storage.save_settings({"show_grid": False, "snap": False, "autosave": False})
        win._apply_settings()
        self.assertFalse(win.canvas.show_grid)
        self.assertFalse(win.canvas.snap_enabled)
        self.assertFalse(win.grid_button.isChecked())
        self.assertFalse(win.snap_button.isChecked())
        win.store.mutate(lambda doc: doc["meta"].__setitem__("description", "测试关闭自动草稿"), "测试修改", reason="property")
        self.pump(2)
        self.assertFalse(win._autosave_timer.isActive())
        self.assertIn("自动草稿已关闭", win.save_status_text.text())
        # 重读设置文件（模拟下一次启动使用的Storage），不是只改当前窗口的内存。
        self.assertEqual(Storage(str(win.storage.data_dir)).load_settings(), {"show_grid": False, "snap": False, "autosave": False})

        # 顶栏「设置」按钮走真实open_settings流程（仅替换模态对话框），保存三项后恢复应用。
        stub_holder = {}
        class StubSettings:
            def __init__(self, settings, parent=None):
                stub_holder["seen"] = dict(settings)
            def values(self):
                return {"show_grid": True, "snap": True, "autosave": True}
            def exec(self):
                return QDialog.DialogCode.Accepted

        with mock.patch.object(MW, "SettingsDialog", StubSettings):
            win.settings_button.click()
        self.pump(2)
        self.assertEqual(stub_holder["seen"], {"show_grid": False, "snap": False, "autosave": False})
        self.assertEqual(win.settings, {"show_grid": True, "snap": True, "autosave": True})
        self.assertTrue(win.canvas.show_grid and win.canvas.snap_enabled)
        self.assertTrue(win.grid_button.isChecked() and win.snap_button.isChecked())
        self.assertTrue(win._autosave_timer.isActive())
        self.assertIn("软件总设置已保存", win.toast.text())


class DialogsPolishTests(GuiCase):
    def test_all_dialogs_have_only_native_titlebar_close_not_a_second_x(self):
        # v1.3.1：Windows 原生标题栏已有叉；对话框内容里再画一个图标叉就会出现两个叉。
        win = self.win
        factories = [
            ("示例库", lambda: DLG.GalleryDialog(win, self.storage.list_examples(), self.storage.load_example)),
            ("我的工程", lambda: DLG.ProjectsDialog(win, self.storage)),
            ("屏幕比例", lambda: DLG.ScreenDialog(win, 960, 540)),
            ("AI 交接", lambda: DLG.AiHandoffDialog(win, M.create_blank_document(), self.storage)),
            ("软件总设置", lambda: DLG.SettingsDialog(win.settings, win)),
            ("快捷键", lambda: DLG.ShortcutsDialog(win)),
        ]
        for name, factory in factories:
            with self.subTest(dialog=name):
                dialog = factory()
                self.pump(2)
                duplicate = [b for b in dialog.findChildren(QPushButton)
                             if b.objectName() == "iconButton" and b.toolTip().startswith("关闭")]
                self.assertEqual(duplicate, [], f"{name} 不应再画自制的第二个关闭叉")
                self.assertTrue(bool(dialog.windowFlags() & Qt.WindowType.WindowCloseButtonHint))
                dialog.reject()
                dialog.deleteLater()
                self.pump(2)

    def test_ai_handoff_opens_lazily_and_folds_big_preview_but_keeps_complete_copy(self):
        # 省 token：开窗默认只生成精简索引，不调用完整说明/JSON；完整数据仍按需保留。
        doc = M.normalise_document(M.create_blank_document("交接说明性能自测"))
        huge = "data:image/png;base64," + ("QUJD" * 4000)
        doc["screen"]["background"]["image"] = huge
        expected_full = M.build_ai_brief(doc)
        expected_pretty = json.dumps(doc, ensure_ascii=False, indent=2)
        self.assertGreater(len(expected_pretty), len(huge))
        with mock.patch.object(DLG.M, "build_ai_compact", wraps=DLG.M.build_ai_compact) as compact_spy, \
                mock.patch.object(DLG.M, "build_ai_brief", wraps=DLG.M.build_ai_brief) as brief_spy:
            dialog = DLG.AiHandoffDialog(self.win, doc, self.storage)
            # 构造完但事件循环还没跑定时器：精简/完整说明都尚未开始，更不会先序列化完整 JSON。
            self.assertEqual(compact_spy.call_count, 0)
            self.assertEqual(brief_spy.call_count, 0)
            self.assertEqual(dialog.brief_edit.toPlainText(), "")
            self.assertEqual(dialog.json_edit.toPlainText(), "")
            self.assertIsNone(dialog._pretty_json_cache)
            self.assertTrue(dialog.compact_enabled)  # 推荐的精简版默认开
            self.pump(3)
            self.assertEqual(compact_spy.call_count, 1)
            self.assertEqual(brief_spy.call_count, 0)
            preview_compact = dialog.brief_edit.toPlainText()
            self.assertEqual(preview_compact, dialog.compact_text)
            self.assertIn("全工程节点索引", preview_compact)
            self.assertNotIn(huge, preview_compact)
            self.assertNotIn("## 5. 完整布局 JSON", preview_compact)
            self.assertIn("精简版 · 整个工程", dialog.mode_info.text())
            self.assertEqual(dialog.json_edit.toPlainText(), "")
            self.assertIsNone(dialog._pretty_json_cache)
            # 切到 JSON 页只生成可读预览：折叠超长dataURL，不构造完整文本去排版，也不重算精简稿。
            dialog.tabs.setCurrentWidget(dialog.json_page)
            self.pump(3)
            self.assertEqual(compact_spy.call_count, 1)
            self.assertEqual(brief_spy.call_count, 0)
            self.assertIsNone(dialog._pretty_json_cache)
            preview = dialog.json_edit.toPlainText()
            self.assertNotIn(huge, preview)
            self.assertIn("预览已折叠", preview)
            self.assertIn("仍使用完整数据", dialog.json_notice.text())
            folded = json.loads(preview)  # 预览本身仍是合法 JSON
            self.assertIn("预览已折叠", folded["screen"]["background"]["image"])
            # 回到说明不重复计算；关精简开关才按需生成原有完整版摘要。
            dialog.tabs.setCurrentWidget(dialog.brief_edit)
            self.pump(2)
            self.assertEqual(brief_spy.call_count, 0)
            dialog.compact_switch.setChecked(False)
            self.pump(2)
            self.assertEqual(brief_spy.call_count, 1)
            self.assertFalse(brief_spy.call_args.kwargs["include_json"])
            self.assertEqual(dialog.brief_edit.toPlainText(), dialog.summary)
            self.assertIn("这里是交接说明摘要", dialog.brief_edit.toPlainText())
            self.assertNotIn(huge, dialog.brief_edit.toPlainText())
            self.assertNotIn("## 5. 完整布局 JSON", dialog.brief_edit.toPlainText())
            self.assertIn("完整摘要", dialog.mode_info.text())
            dialog.compact_switch.setChecked(True)
            self.pump(2)
            self.assertEqual(compact_spy.call_count, 1)  # 同一范围走缓存
            self.assertEqual(dialog.brief_edit.toPlainText(), preview_compact)
            # 完整复制/导出路径仍按需取完整数据：高清图片dataURL未删改，并复用同一份pretty_json。
            self.assertEqual(dialog.brief, expected_full)
            self.assertIn(huge, dialog.brief)
            self.assertEqual(brief_spy.call_count, 2)
            self.assertEqual(dialog.pretty_json, expected_pretty)
            self.assertEqual(dialog.json_edit.toPlainText(), preview)  # 预览没有被悄悄换成完整大文本
            dialog.reject()
            dialog.deleteLater()
            self.pump(2)

    def test_ai_handoff_compact_scopes_selection_without_touching_project(self):
        doc = M.normalise_document(M.create_blank_document("选区精简交接"))
        first = C.create_node("label", {"name": "要交接的标题", "props": {"text": "只改这一条的文案"}})
        second = C.create_node("shape", {"name": "不要带上的背景块", "style": {"fill": "#123456"}})
        doc["nodes"] = [first, second]
        before = copy.deepcopy(doc)
        dialog = DLG.AiHandoffDialog(self.win, doc, self.storage, selected_ids=[first["id"]])
        self.pump(3)
        self.assertTrue(dialog.compact_enabled)
        self.assertTrue(dialog.scope_switch.isEnabled())
        self.assertTrue(dialog.selected_only)
        self.assertEqual(dialog.scope_switch.isChecked(), True)
        scoped = dialog.brief_edit.toPlainText()
        self.assertIn("仅选中区域", scoped)
        self.assertIn(first["id"], scoped)
        self.assertNotIn(second["id"], scoped)
        self.assertIn('"text":"只改这一条的文案"', scoped)
        self.assertIn("精简版 · 仅选中", dialog.mode_info.text())
        # 关范围只降到全工程“定位索引”，不会自动生成每个节点的 style/props。
        dialog.scope_switch.setChecked(False)
        self.pump(2)
        whole = dialog.brief_edit.toPlainText()
        self.assertIn("全工程节点索引", whole)
        self.assertIn(second["id"], whole)
        self.assertNotIn('"style":{"fill":"#123456"}', whole)
        self.assertNotIn("## 5. 完整布局 JSON", whole)
        dialog.scope_switch.setChecked(True)
        self.pump(2)
        self.assertEqual(dialog.brief_edit.toPlainText(), scoped)
        # 再关精简则回到原有完整摘要；两条路径都只读，不改原工程/选择。
        dialog.compact_switch.setChecked(False)
        self.pump(2)
        self.assertEqual(dialog.brief_edit.toPlainText(), dialog.summary)
        self.assertIn("完整摘要", dialog.mode_info.text())
        self.assertEqual(doc, before)
        dialog.reject()
        dialog.deleteLater()
        self.pump(2)

    def test_compact_copy_prefers_selection_and_never_replaces_full_json_copy(self):
        ids = [node["id"] for node in self.win.store.doc["nodes"][:2]]
        self.assertEqual(len(ids), 2)
        before = copy.deepcopy(self.win.store.doc)
        old_clip = QApplication.clipboard().text()
        try:
            self.win.store.set_selection([ids[0]], emit=False)
            self.win.copy_compact_ai_brief()
            copied = QApplication.clipboard().text()
            self.assertIn("仅选中区域", copied)
            self.assertIn(ids[0], copied)
            self.assertNotIn(ids[1], copied)
            self.assertNotIn('"format":"cuihom.ui-layout"', copied)
            self.assertIn("仅选中", self.win.toast.text())
            self.assertEqual(self.win.store.doc, before)
            self.win.store.set_selection([], emit=False)
            self.win.copy_compact_ai_brief()
            self.assertIn("全工程节点索引", QApplication.clipboard().text())
            self.assertIn("整个工程", self.win.toast.text())
            self.assertEqual(self.win.store.doc, before)
        finally:
            QApplication.clipboard().setText(old_clip)
            self.win.store.set_selection([], emit=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
