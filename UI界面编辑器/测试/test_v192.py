# -*- coding: utf-8 -*-
"""v1.9.2 真实窗口路由滚轮回归；v1.9.3 恢复「先点选，再滚轮调值」契约。

- 未点选的属性控件不带 WheelFocus：悬停滚轮只滚外层面板，不改值、不滚正文、不抢焦点。
- 已明确点选/聚焦的控件：滚轮恢复原生调值；多行文本框滚自身正文。
- 连续编辑回到起点时文档等于 before，但最后一帧仍必须重绘；不能再靠点击解锁画面。
"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
                               QPlainTextEdit, QScrollBar, QSlider, QWidget)

from app import model as M
from app import modules as MOD
from app.dialogs import ScreenDialog
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


def dispose_stale_top_levels(keep=None):
    """清掉前序 unittest 已 close 却未销毁的窗口；offscreen 可能继续记着它们的滚轮目标。"""
    for widget in QApplication.topLevelWidgets():
        if widget is not keep:
            widget.close()
            widget.deleteLater()
    for _ in range(10):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QTest.qWait(40)
    for _ in range(4):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class RoutedWheelV192Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v192_")
        self.win = MainWindow(Storage(str(Path(self._tmp.name) / "用户数据")))
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(10)
        QTest.qWait(100)
        self.pump(4)
        dispose_stale_top_levels(keep=self.win)

    def tearDown(self):
        try:
            self.win._set_preview(False)
            self.win.canvas.set_scroll_edit_mode(None)
            self.win.close()
            # offscreen 插件在关闭后若原生窗口还活着，会记住上一个滚轮目标；
            # 显式销毁本测试自己的顶层窗口，下一测试才能真正走到新 QWindow。
            self.win.deleteLater()
            self.pump(10)
            QTest.qWait(40)
            self.pump(4)
        finally:
            self._tmp.cleanup()

    def pump(self, n=3):
        for _ in range(n):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def load_page(self, select=False, mode="simple"):
        """生成一张稀疏长页，不读取或改写任何真实用户草稿。"""
        page = MOD.build_item("base_scroll")[0]
        page["name"] = "滚轮回归长页"
        page["frame"].update({"x": 296, "y": 80, "width": 1296, "height": 920})
        page["props"].update({"title": "", "subtitle": "",
                              "content": "\n".join(f"长页正文第 {i} 行，用来让多行文本框真的可以滚动。" for i in range(1, 55)),
                              "scrollY": 0, "scrollbarWidth": 8})
        shape = MOD.build_item("base_shape")[0]
        shape.update({"parentId": page["id"], "name": "长页中的形状"})
        shape["frame"].update({"x": 100, "y": 488, "width": 260, "height": 120})
        doc = M.create_blank_document()
        doc["nodes"] = [page, shape]
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        self.win.store.set_selection([page["id"]] if select else [])
        self.win.inspector.set_mode(mode)
        self.pump(8)
        QTest.qWait(60)
        self.pump(4)
        return page

    def canvas_window_point(self, page, fx=0.5, fy=0.5):
        canvas, win = self.win.canvas, self.win
        frame = page["frame"]
        local = canvas.doc_to_widget(QPointF(frame["x"] + frame["width"] * fx,
                                              frame["y"] + frame["height"] * fy))
        point = QPointF(canvas.mapTo(win, local.toPoint()))
        self.assertTrue(win.rect().contains(point.toPoint()), "测试滚轮点必须在窗口内")
        return point

    def window_wheel(self, point, angle_y=-120, pixel_y=0):
        # 前一个 unittest 可能刚关闭自己的窗口；offscreen 平台先显式恢复本窗口的活跃状态。
        self.win.activateWindow()
        self.pump(2)
        QTest.mouseMove(self.win.windowHandle(), point.toPoint())
        self.pump(2)
        QTest.wheelEvent(self.win.windowHandle(), point, QPoint(0, angle_y), QPoint(0, pixel_y),
                         Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate)
        self.pump(3)
        QTest.qWait(25)
        self.pump(2)

    @staticmethod
    def image_difference(a, b):
        """每6px采样屏幕与控件自己绘制的图像；0 表示用户看到的确实是最新一帧。"""
        if a.isNull() or b.isNull() or a.size() != b.size():
            return float("inf")
        total, count = 0, 0
        for y in range(0, a.height(), 6):
            for x in range(0, a.width(), 6):
                pa, pb = a.pixel(x, y), b.pixel(x, y)
                total += (abs(((pa >> 16) & 255) - ((pb >> 16) & 255))
                          + abs(((pa >> 8) & 255) - ((pb >> 8) & 255))
                          + abs((pa & 255) - (pb & 255)))
                count += 1
        return total / max(1, count) / 3.0

    def test_three_full_wheel_rounds_return_to_start_and_last_frame_repaints_without_click(self):
        page = self.load_page()
        store, canvas, win = self.win.store, self.win.canvas, self.win
        point = self.canvas_window_point(page)
        events = []
        store.changed.connect(events.append)
        screen = QApplication.primaryScreen()
        is_windows = QApplication.platformName() == "windows"
        self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0)
        trace = []
        for round_no in range(1, 4):
            for _ in range(5):
                self.window_wheel(point, -120)
                trace.append(round(store.node(page["id"])["props"]["scrollY"], 2))
            bottom = store.node(page["id"])["props"]["scrollY"]
            current = store.node(page["id"])
            frame = current["frame"]
            bounds = DocumentRenderer.scroll_metrics(current["props"], QRectF(0, 0, frame["width"], frame["height"]),
                                                    M.scroll_children(store.doc, current["id"]))
            self.assertEqual(bottom, bounds["max_scroll"], f"第{round_no}轮没有滚到底部，轨迹 {trace}，窗口 {win.size().toTuple()}，焦点 {type(self.app.focusWidget()).__name__ if self.app.focusWidget() else None}，活跃 {win.isActiveWindow()}/{win.windowHandle().isActive()}，可见 {win.isVisible()}/{win.windowHandle().isVisible()}，暴露 {win.windowHandle().isExposed()}")
            self.assertGreater(bottom, 0)
            before_last_up = len(events)
            for step in range(5):
                self.window_wheel(point, 120)
            self.assertEqual(store.node(page["id"])["props"]["scrollY"], 0.0,
                             f"第{round_no}轮没有沿同一路径回到起点")
            self.assertGreater(len(events), before_last_up,
                               "回到本次手势起点时没有发出重绘通知（旧版画面会停在上一格）")
            self.assertEqual(events[-1], "property")
            # 真正显示的屏幕像素必须与控件当前绘制一致；旧版这里停在上一格直到点击。
            if is_windows:
                actual = screen.grabWindow(canvas.winId()).toImage()
                painted = canvas.grab().toImage()
                self.assertEqual(self.image_difference(actual, painted), 0.0,
                                 f"第{round_no}轮回到页顶后屏幕仍是上一帧，点击才会恢复")
            # 中间位置和页底有真实画面变化，不是仅改变隐藏数值。
            self.assertGreater(len(events), 0)
            store.finish_edit()
            self.assertEqual(store.past, [], "回到手势起点不应多出一条撤销历史")
            self.assertEqual(store.selection, [])

    def value_targets(self, inspector):
        """可见属性值控件：实际滚轮投递目标、持有焦点的控件、类别。"""
        targets = []
        for edit in inspector.content.findChildren(QPlainTextEdit):
            if edit.isVisible():
                targets.append((edit.viewport(), edit, "plain-text"))
        for combo in inspector.content.findChildren(QComboBox):
            if combo.isVisible():
                targets.append((combo, combo, "combo"))
        for cls in (QAbstractSpinBox, QAbstractSlider):
            for widget in inspector.content.findChildren(cls):
                if isinstance(widget, QScrollBar) or not widget.isVisible():
                    continue
                targets.append((widget, widget, "spin" if isinstance(widget, QAbstractSpinBox) else "slider"))
        # 同一控件只测一次（viewport/内部 lineEdit 是实际路由目标，不重复计数）。
        unique, seen = [], set()
        for target, focus_target, kind in targets:
            if id(target) not in seen:
                seen.add(id(target))
                unique.append((target, focus_target, kind))
        return unique

    def test_unfocused_every_visible_property_value_control_ignores_routed_wheel(self):
        checked = {}
        for mode in ("simple", "full"):
            self.load_page(select=True, mode=mode)
            inspector, win, bar = self.win.inspector, self.win, self.win.inspector.scroll.verticalScrollBar()
            unique = self.value_targets(inspector)
            self.assertGreater(len(unique), 5)
            for target, focus_target, kind in unique:
                if kind == "combo":
                    self.assertEqual(int(target.focusPolicy()), int(Qt.FocusPolicy.StrongFocus),
                                     f"属性下拉框不能保留会抢滚轮焦点的 WheelFocus：{mode}/{target.currentText()}")
                bar.setValue(max(0, bar.maximum() // 2))
                self.pump(3)
                inspector.scroll.ensureWidgetVisible(target, 55, 85)
                self.pump(5)
                self.win.canvas.setFocus(Qt.FocusReason.MouseFocusReason)
                self.pump(3)
                self.assertFalse(focus_target.hasFocus())
                window_point = QPointF(target.mapTo(win, target.rect().center()))
                self.assertTrue(win.rect().contains(window_point.toPoint()),
                                f"{type(target).__name__} 不在窗口内，滚轮没有真正送达")
                before, before_bar = copy.deepcopy(self.win.store.doc), bar.value()
                internal = focus_target.verticalScrollBar() if kind == "plain-text" else None
                internal_before = internal.value() if internal is not None else None
                angle = 120 if before_bar >= bar.maximum() else -120
                self.window_wheel(window_point, angle)
                label = f"{mode}/{type(target).__name__}/unfocused"
                self.assertEqual(self.win.store.doc, before, f"{label} 被滚轮改了文档")
                if internal is not None:
                    self.assertEqual(internal.value(), internal_before, f"{label} 滚了文本框自身")
                self.assertNotEqual(bar.value(), before_bar, f"{label} 滚轮没有滚动外层面板")
                self.assertFalse(focus_target.hasFocus(), f"{label} 控件被滚轮抢走焦点")
                checked[kind] = checked.get(kind, 0) + 1
        self.assertGreaterEqual(checked.get("combo", 0), 2)
        self.assertGreaterEqual(checked.get("spin", 0), 2)
        self.assertGreaterEqual(checked.get("slider", 0), 2)
        self.assertGreaterEqual(checked.get("plain-text", 0), 2)

    def test_explicitly_focused_property_value_controls_take_routed_wheel_again(self):
        checked = {}
        for mode in ("simple", "full"):
            # 聚焦后调值会改文档并重建属性控件；每个控件都用全新页面，避免拿失效包装对象。
            self.load_page(select=True, mode=mode)
            target_count = len(self.value_targets(self.win.inspector))
            self.assertGreater(target_count, 5)
            for index in range(target_count):
                self.load_page(select=True, mode=mode)
                inspector, win = self.win.inspector, self.win
                bar = inspector.scroll.verticalScrollBar()
                unique = self.value_targets(inspector)
                self.assertEqual(len(unique), target_count)
                target, focus_target, kind = unique[index]
                bar.setValue(max(0, bar.maximum() // 2))
                self.pump(3)
                inspector.scroll.ensureWidgetVisible(target, 55, 85)
                self.pump(5)
                focus_target.setFocus(Qt.FocusReason.MouseFocusReason)
                self.pump(3)
                self.assertTrue(focus_target.hasFocus(), f"{mode}/{kind}/#{index} 未获得显式焦点")
                window_point = QPointF(target.mapTo(win, target.rect().center()))
                self.assertTrue(win.rect().contains(window_point.toPoint()))
                before, before_bar = copy.deepcopy(self.win.store.doc), bar.value()
                if kind == "plain-text":
                    internal = focus_target.verticalScrollBar()
                    if internal.maximum() <= 0:
                        # 单行/空文本域没有可滚正文；多行正文框才验证内部滚轮。
                        continue
                    internal_before = internal.value()
                    angle = -120 if internal_before < internal.maximum() else 120
                elif kind == "combo":
                    angle = -120 if target.currentIndex() < target.count() - 1 else 120
                elif kind == "slider":
                    angle = -120 if target.value() > target.minimum() else 120
                elif kind == "spin":
                    self.assertLess(target.minimum(), target.maximum())
                    angle = 120 if target.value() < target.maximum() else -120
                else:
                    self.fail(f"未知属性控件 {kind}")
                self.window_wheel(window_point, angle)
                label = f"{mode}/{kind}/{type(target).__name__}/#{index}"
                self.assertEqual(bar.value(), before_bar, f"{label} 已聚焦，滚轮不应再滚外层面板")
                if kind == "plain-text":
                    # 已点选的正文框：滚轮滚它自己的正文，不改文档。
                    self.assertEqual(win.store.doc, before, f"{label} 滚轮改了正文内容")
                    self.assertNotEqual(internal.value(), internal_before, f"{label} 聚焦后滚轮没有滚动正文")
                else:
                    self.assertNotEqual(win.store.doc, before, f"{label} 已聚焦，滚轮必须恢复调节属性值")
                checked[kind] = checked.get(kind, 0) + 1
        self.assertGreaterEqual(checked.get("combo", 0), 2)
        self.assertGreaterEqual(checked.get("spin", 0), 2)
        self.assertGreaterEqual(checked.get("slider", 0), 2)
        self.assertGreaterEqual(checked.get("plain-text", 0), 2)


class DialogWheelV192Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def pump(self, n=4):
        for _ in range(n):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_screen_dialog_custom_width_and_height_only_take_wheel_when_focused(self):
        for which, original in (("width", 1920), ("height", 1080)):
            for focused in (False, True):
                dispose_stale_top_levels()
                dialog = ScreenDialog(None, 1920, 1080)
                dialog.show()
                self.pump(8)
                QTest.qWait(100)
                self.pump(4)
                try:
                    panel = dialog._wheel_panel
                    bar = panel.verticalScrollBar()
                    self.assertGreater(bar.maximum(), 60)
                    box = dialog.width_input if which == "width" else dialog.height_input
                    bar.setValue(max(0, bar.maximum() // 2))
                    self.pump(3)
                    panel.ensureWidgetVisible(box, 30, 30)
                    self.pump(5)
                    if focused:
                        box.setFocus(Qt.FocusReason.MouseFocusReason)
                    else:
                        dialog.setFocus(Qt.FocusReason.MouseFocusReason)
                    self.pump(3)
                    self.assertEqual(box.hasFocus() or box.lineEdit().hasFocus(), focused)
                    point = QPointF(box.mapTo(dialog, box.rect().center()))
                    self.assertTrue(dialog.rect().contains(point.toPoint()))
                    before_bar = bar.value()
                    angle = 120 if focused or before_bar >= bar.maximum() else -120
                    QTest.wheelEvent(dialog.windowHandle(), point, QPoint(0, angle), QPoint(),
                                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate)
                    self.pump(5)
                    label = f"screen dialog {which} focused={focused}"
                    if focused:
                        # v1.9.3：明确点选尺寸框后，滚轮恢复由 Qt 原生步进调值，不再滚面板。
                        self.assertGreater(box.value(), original, label)
                        self.assertEqual(bar.value(), before_bar, label)
                    else:
                        self.assertEqual(box.value(), original, label)
                        self.assertNotEqual(bar.value(), before_bar, label)
                        self.assertFalse(box.hasFocus() or box.lineEdit().hasFocus(), label)
                finally:
                    dialog.close()
                    dialog.deleteLater()
                    self.pump(6)
                    QTest.qWait(30)
                    self.pump(3)


if __name__ == "__main__":
    unittest.main()
