# -*- coding: utf-8 -*-
"""右侧检查器：根据当前选择（画布 / 单个模块 / 多选）动态生成本地 Qt 属性表单。

输入框、取色器、分段按钮、开关、下拉框都是原生 QWidget；修改通过 EditorStore 记录，
因此工具栏按钮、快捷键和属性面板的修改共用同一套撤销 / 重做历史。
"""
from __future__ import annotations

import copy
import math

from PySide6.QtCore import QByteArray, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractSlider, QAbstractSpinBox, QApplication, QButtonGroup, QComboBox,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QScrollBar, QSizePolicy, QSlider, QVBoxLayout, QWidget)

from . import catalog as C
from . import icons
from . import model as M
from . import modules as MOD
from . import pixel_art
from . import theme
from .painting import DocumentRenderer
from .state import EditorStore
from .widgets import (ColorInput, CommitTextEdit, NullableCountInput, SegmentedControl, ToggleSwitch,
                      UnitInput, clear_layout, divider_line, icon_button, make_field)

ALIGN_ICON = {
    "left": ("align-left", "靠左"), "hcenter": ("align-hcenter", "水平居中"), "right": ("align-right", "靠右"),
    "top": ("align-top", "靠上"), "vcenter": ("align-vcenter", "垂直居中"), "bottom": ("align-bottom", "靠下"),
    "distribute_h": ("distribute-h", "水平等距（至少 3 个）"),
    "distribute_v": ("distribute-v", "垂直等距（至少 3 个）"),
}


def _elide(text: str, max_chars: int = 26) -> str:
    text = str(text or "")
    return text if len(text) <= max_chars else text[:max_chars - 1] + "…"


class Inspector(QWidget):
    screenDialogRequested = Signal()
    pickImageRequested = Signal(str)          # node / background
    commandRequested = Signal(str)            # save_template / duplicate / delete / copy_brief / copy_json / open_ai / background_from_node
    toastRequested = Signal(str)

    def __init__(self, store: EditorStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.setObjectName("rightPanel")
        self.setFixedWidth(320)
        self.bindings: list[dict] = []
        self.current_id: str | None = None
        self._built_selection: list[str] = []
        self._built_grid_present = False
        self._updating = False
        self.mode = "simple"  # v1.4.0：软件每次启动默认精简；完整模式显示全部高级项。界面显示偏好，不写工程。

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = QFrame(self)
        self.header.setObjectName("inspectorHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(16, 13, 16, 12)
        header_layout.setSpacing(8)
        self.header_title = QLabel("属性", self.header)
        self.header_title.setObjectName("inspectorHeaderTitle")
        self.header_badge = QLabel("", self.header)
        self.header_badge.setObjectName("badge")
        header_layout.addWidget(self.header_title)
        header_layout.addWidget(self.header_badge)
        header_layout.addStretch(1)
        outer.addWidget(self.header)

        # 属性显示模式放在独立一条栏，避免挤占“模块属性/徽章”的宽度；控件常驻，换选择不丢。
        self.mode_bar = QFrame(self)
        self.mode_bar.setObjectName("inspectorModeBar")
        mode_layout = QHBoxLayout(self.mode_bar)
        mode_layout.setContentsMargins(16, 6, 16, 7)
        mode_layout.setSpacing(8)
        mode_label = QLabel("属性显示", self.mode_bar)
        mode_label.setObjectName("inspectorModeLabel")
        mode_layout.addWidget(mode_label)
        mode_layout.addStretch(1)
        # v1.4.1：一个二态开关（关=精简，开=完整），不再是“两个选项”的分段按钮。
        self.mode_value_label = QLabel("完整" if self.mode == "full" else "精简", self.mode_bar)
        self.mode_value_label.setObjectName("inspectorModeValue")
        self.mode_value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        mode_layout.addWidget(self.mode_value_label)
        self.mode_control = ToggleSwitch(self.mode == "full", self.mode_bar)
        self.mode_control.setObjectName("inspectorModeSwitch")
        self.mode_control.setAccessibleName("完整属性模式")
        mode_tip = ("关（默认精简）：只留常用文字、颜色、位置尺寸与快捷操作。\n开（完整）：展开全部外观、标注、备注、层信息与响应约束。\n切换只影响界面显示，不会改工程内容。")
        self.mode_control.setToolTip(mode_tip)
        self.mode_value_label.setToolTip(mode_tip)
        self.mode_control.toggled.connect(self._on_mode_switch)
        mode_layout.addWidget(self.mode_control)
        outer.addWidget(self.mode_bar)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("inspectorContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(16, 12, 16, 22)
        self.content_layout.setSpacing(9)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)

        self.store.changed.connect(self._on_store_changed)
        self.store.selectionChanged.connect(self._on_selection_changed)
        self.rebuild()

    # ------------------------------------------------------------------ 通用刷新
    def _on_selection_changed(self) -> None:
        # changed("restore"/"structure") 可能已经重建过面板；只有选择真的不同才再重建。
        if list(self.store.selection) != self._built_selection:
            self.rebuild()

    def _on_store_changed(self, reason: str) -> None:
        current = list(self.store.selection)
        if reason == "restore":
            if current == self._built_selection:
                if current:
                    # 格阵的开/关会增删整组条件控件，撤销/重做后必须重建；其它普通属性原地刷新。
                    grid_present = False
                    if len(current) == 1:
                        current_node = self.store.node(current[0])
                        grid_present = bool(current_node and M.get_slot_grid(current_node))
                    if grid_present != self._built_grid_present:
                        self.rebuild()
                    else:
                        # 撤销/重做普通属性、位置或颜色：只刷新现有控件，不销毁重建、不闪屏。
                        self.sync_values()
                else:
                    # 画布设置含「渐变/纯色/透明」等条件区域，背景类型可能被撤销改变，需重建。
                    self.rebuild()
            # 选择变化时由紧接着的 selectionChanged 只重建一次。
            return
        if reason in ("load", "all", "layer", "structure"):
            # structure 也可能不改变选区（例如把已选模块组合/取消组合）：仍须重建右侧面板。
            self.rebuild()
        elif current == self._built_selection:
            node = self.store.node(current[0]) if len(current) == 1 else None
            if bool(node and M.get_slot_grid(node)) != self._built_grid_present:
                self.rebuild()  # 右键等外部入口开启/还原格阵时，条件控件也要即时出现/消失
            else:
                self.sync_values()
        # 选择已变则跳过中间态 sync，等 selectionChanged 一次性重建，避免旧控件闪一下。

    def _on_mode_switch(self, checked: bool) -> None:
        self.set_mode("full" if checked else "simple")

    def set_mode(self, mode: str) -> None:
        """切换属性栏的精简/完整显示；不影响任何节点数据或撤销历史。"""
        if mode not in ("simple", "full"):
            return
        is_full = mode == "full"
        if self.mode_control.isChecked() != is_full:
            self.mode_control.blockSignals(True)
            self.mode_control.setChecked(is_full)
            self.mode_control.blockSignals(False)
        self.mode_value_label.setText("完整" if is_full else "精简")
        if mode == self.mode:
            return
        self.mode = mode
        self.rebuild()
        self.reset_text_cursors()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(0))

    def rebuild(self) -> None:
        clear_layout(self.content_layout)
        self.bindings = []
        self._built_grid_present = False
        self._slot_grid_status: QLabel | None = None
        self._updating = True
        try:
            self.current_id = None
            selection = self.store.selection
            if not selection:
                self._build_canvas()
            elif len(selection) == 1:
                node = self.store.node(selection[0])
                if node is None:
                    self._build_canvas()
                else:
                    self.current_id = node["id"]
                    self._build_single(node)
            else:
                self._build_multi(self.store.selected_nodes())
            self.content_layout.addStretch(1)
        finally:
            self._updating = False
            self._built_selection = list(self.store.selection)
            current_node = self.store.node(self.current_id) if self.current_id else None
            self._built_grid_present = bool(current_node and M.get_slot_grid(current_node))
        self._install_wheel_guards()

    def _install_wheel_guards(self) -> None:
        """v1.9.3：未点选的属性控件只让滚轮滚面板；明确点选/聚焦后才可调值。

        v1.9.1 的分支本身没错，漏掉的是 QComboBox 默认带 WheelFocus：Qt 会在滚轮
        到达过滤器前先自动聚焦它，hasFocus() 于是把“悬停经过”误当成“用户已点选”。
        现在下拉框只保留点击/键盘聚焦，下面的焦点判断才可信；v1.9.2 的一刀切封锁
        则会让已选控件也无法用滚轮调节，已撤回。
        """
        self._wheel_controls = {}

        def guard(target, kind, owner) -> None:
            if target is not None and target not in self._wheel_controls:
                target.installEventFilter(self)
                self._wheel_controls[target] = (kind, owner)

        for widget in self.content.findChildren(CommitTextEdit):
            for target in (widget, widget.viewport(), widget.verticalScrollBar(), widget.horizontalScrollBar()):
                guard(target, "text", widget)
        for widget in self.content.findChildren(QWidget):
            if isinstance(widget, QScrollBar):
                continue
            if isinstance(widget, QAbstractSpinBox):
                guard(widget, "spin", widget)
                if widget.lineEdit() is not None:
                    guard(widget.lineEdit(), "spin", widget)
            elif isinstance(widget, QAbstractSlider):
                guard(widget, "slider", widget)
            elif isinstance(widget, QComboBox):
                guard(widget, "combo", widget)
                view = widget.view()
                for target in (view, view.viewport(), view.verticalScrollBar(), view.horizontalScrollBar()):
                    guard(target, "popup", view)

    def _focused_control_can_take_wheel(self, watched, kind, owner) -> bool:
        """只看真实的点选/键盘焦点；悬停不会让 StrongFocus 控件获得焦点。"""
        if kind == "text":
            # 多行正文实际把滚轮投给 viewport，焦点可能在 edit 或它的子控件上。
            focus = QApplication.focusWidget()
            return owner.hasFocus() or (focus is not None and (focus is owner or owner.isAncestorOf(focus)))
        if kind == "spin":
            edit = owner.lineEdit()
            return owner.hasFocus() or (edit is not None and edit.hasFocus())
        if kind in ("slider", "combo"):
            return owner.hasFocus()
        if kind == "popup":
            return owner.isVisible()
        return False

    def eventFilter(self, watched, event):
        rule = getattr(self, "_wheel_controls", {}).get(watched)
        if event.type() == QEvent.Type.Wheel and rule is not None:
            kind, owner = rule
            if self._focused_control_can_take_wheel(watched, kind, owner):
                if kind == "spin" and watched is not owner:
                    # 数字输入区收到滚轮时转交整个 QSpinBox，由 Qt 原生步进调值。
                    QApplication.sendEvent(owner, event)
                    return True
                return super().eventFilter(watched, event)
            # 未点选：不改变任何属性、不滚正文内部、不抢焦点；只滚外层属性面板。
            angle, pixels = event.angleDelta(), event.pixelDelta()
            if pixels.y() or pixels.x():
                delta = float(pixels.y() or pixels.x())
            elif angle.y() or angle.x():
                lines = max(1, QApplication.wheelScrollLines())
                delta = (angle.y() or angle.x()) / 120.0 * lines * max(1, self.scroll.verticalScrollBar().singleStep())
            else:
                delta = 0.0
            bar = self.scroll.verticalScrollBar()
            if delta:
                bar.setValue(bar.value() - round(delta))
            event.accept()
            return True
        return super().eventFilter(watched, event)

    def _section(self, title: str) -> None:
        self.content_layout.addSpacing(4)
        label = QLabel(title, self.content)
        label.setObjectName("sectionTitle")
        self.content_layout.addWidget(label)

    def _hint(self, text: str) -> QLabel:
        label = QLabel(text, self.content)
        label.setObjectName("hintText")
        label.setWordWrap(True)
        self.content_layout.addWidget(label)
        return label

    def _add(self, widget: QWidget) -> QWidget:
        self.content_layout.addWidget(widget)
        return widget

    def _row(self, widgets: list[QWidget], weights=None, spacing=8) -> QWidget:
        wrapper = QWidget(self.content)
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing)
        for i, widget in enumerate(widgets):
            layout.addWidget(widget, weights[i] if weights else 1)
        return wrapper

    def _pair(self, label_a: str, control_a: QWidget, label_b: str, control_b: QWidget) -> QWidget:
        fa = make_field(label_a, control_a, self.content)
        fb = make_field(label_b, control_b, self.content)
        row = self._row([fa, fb])
        self.content_layout.addWidget(row)
        return row

    # ------------------------------------------------------------------ 路径 / 绑定
    def _resolve_scope(self, scope: str):
        doc = self.store.doc
        if scope == "node":
            return M.get_node(doc, self.current_id) if self.current_id else None
        if scope == "meta":
            return doc["meta"]
        if scope == "screen":
            return doc["screen"]
        if scope == "background":
            return doc["screen"]["background"]
        return None

    def _get_value(self, scope: str, path: str):
        target = self._resolve_scope(scope)
        if target is None:
            return None
        for part in path.split("."):
            if not isinstance(target, dict) or part not in target:
                return None
            target = target[part]
        return target

    def _key(self, scope: str, path: str) -> str:
        prefix = f"node:{self.current_id}" if scope == "node" else scope
        return f"inspector:{prefix}:{path}"

    def _make_mutator(self, scope: str, path: str, value):
        store = self.store
        node_id = self.current_id

        def apply(doc):
            if scope == "node":
                target = M.get_node(doc, node_id)
                if target is None:
                    return
                def settle_embedded():
                    # v1.7.0：改旋转/W/H/X/Y 后按旋转外接框自动收位；普通顶层模块不参与。
                    parent = M.get_node(doc, M.node_parent_id(target) or "")
                    if parent is not None:
                        M.clamp_embedded_frame(target, parent)
                grid = M.get_slot_grid(target)
                if path in ("frame.width", "frame.height") and grid and grid["fixedSize"]:
                    # 固定单格大小时，改W/H也按整列/整行吸附，不能把格子偷偷拉扁。
                    if path == "frame.width":
                        M.stretch_slot_grid_to_frame(target, width=float(value))
                    else:
                        M.stretch_slot_grid_to_frame(target, height=float(value))
                    settle_embedded()
                    return
                if path == "frame.width":
                    try:
                        ratio = float(target["frame"]["width"]) / float(target["frame"]["height"])
                    except (ZeroDivisionError, TypeError, ValueError):
                        ratio = 1.0
                    new_w = M.clean_number(value, 8, 20000, False, target["frame"]["width"])
                    target["frame"]["width"] = new_w
                    if target.get("lockAspect"):
                        target["frame"]["height"] = M.clean_number(max(8.0, new_w / ratio), 8, 20000, False, target["frame"]["height"])
                    settle_embedded()
                    return
                if path == "frame.height":
                    try:
                        ratio = float(target["frame"]["width"]) / float(target["frame"]["height"])
                    except (ZeroDivisionError, TypeError, ValueError):
                        ratio = 1.0
                    new_h = M.clean_number(value, 8, 20000, False, target["frame"]["height"])
                    target["frame"]["height"] = new_h
                    if target.get("lockAspect"):
                        target["frame"]["width"] = M.clean_number(max(8.0, new_h * ratio), 8, 20000, False, target["frame"]["width"])
                    settle_embedded()
                    return
            else:
                target = {"meta": doc["meta"], "screen": doc["screen"], "background": doc["screen"]["background"]}.get(scope)
                if target is None:
                    return
            parts = path.split(".")
            holder = target
            for part in parts[:-1]:
                if not isinstance(holder, dict) or part not in holder:
                    return
                holder = holder[part]
            if not isinstance(holder, dict):
                return
            stored_value = value
            if scope == "node" and parts[0] in ("frame", "style", "props", "rotation"):
                # 这些值交给控件保证范围；这里只处理整数 / 浮点转换与清空。
                previous = holder.get(parts[-1])
                if stored_value is None and parts[-1] == "count":
                    holder[parts[-1]] = None
                    return
                if isinstance(previous, (int, float)) and not isinstance(previous, bool) and isinstance(stored_value, (int, float)) and not isinstance(stored_value, bool):
                    stored_value = M.clean_number(stored_value, None, None, False, previous)
            holder[parts[-1]] = stored_value
            if scope == "node" and parts[0] in ("frame", "rotation"):
                settle_embedded()

        return apply

    def _live(self, scope: str, path: str, value, *, reason: str = "property", label: str = "编辑属性") -> None:
        if self._updating:
            return
        self.store.live_edit(self._make_mutator(scope, path, value), key=self._key(scope, path), label=label, reason=reason)

    def _bind(self, widget: QWidget, scope: str, path: str, kind: str, extra=None) -> None:
        self.bindings.append({"widget": widget, "scope": scope, "path": path, "kind": kind, "extra": extra})

    def sync_values(self) -> None:
        if self._updating:
            return
        self._updating = True
        try:
            for entry in self.bindings:
                widget = entry["widget"]
                value = self._get_value(entry["scope"], entry["path"])
                if value is None and entry["kind"] not in ("nullable",):
                    continue
                try:
                    widget.blockSignals(True)
                    kind = entry["kind"]
                    if kind == "line":
                        if not widget.hasFocus():
                            widget.setText("" if value is None else str(value))
                            widget.setCursorPosition(0)  # 未编辑时从开头显示，长用途说明不会被滚到末尾
                            widget.deselect()
                    elif kind == "plain":
                        if not widget.hasFocus() and widget.toPlainText() != str(value):
                            widget.setPlainText("" if value is None else str(value))
                    elif kind == "unit":
                        if entry["scope"] == "node" and entry["path"] in ("frame.x", "frame.y"):
                            # v1.7.0：旋转/W/H 改变外接框后原地刷新 X/Y 范围与旋转一致，不重建整张属性表。
                            current = self.store.node(self.current_id)
                            parent = self.store.node(current.get("parentId")) if current and current.get("parentId") else None
                            if parent is not None:
                                if entry["path"] == "frame.x":
                                    lo, hi = M.embedded_x_bounds(parent, current["frame"]["width"], current["frame"]["height"], current.get("rotation", 0))
                                    if getattr(widget, "decimals", 0) == 0:
                                        lo, hi = math.ceil(lo - 1e-9), math.floor(hi + 1e-9)
                                    widget.spin.setRange(lo, hi)
                                else:
                                    lo = M.embedded_y_minimum(current)
                                    if getattr(widget, "decimals", 0) == 0:
                                        lo = math.ceil(lo - 1e-9)
                                    widget.spin.setRange(lo, widget.spin.maximum())
                        widget.set_value(value)
                    elif kind == "color":
                        widget.set_value(str(value))
                    elif kind == "select":
                        idx = widget.findData(value)
                        if idx >= 0:
                            widget.setCurrentIndex(idx)
                    elif kind == "switch":
                        widget.setChecked(bool(value))
                    elif kind == "segmented":
                        widget.set_value(value)
                    elif kind == "nullable":
                        widget.set_value(value)
                    elif kind == "slider":
                        if not widget.hasFocus():
                            widget.setValue(int(round(float(value))))
                        out_label, suffix = entry["extra"]
                        out_label.setText(f"{int(round(float(value)))}{suffix}")
                except (RuntimeError, TypeError, ValueError):
                    pass
                finally:
                    try:
                        widget.blockSignals(False)
                    except RuntimeError:
                        pass
        finally:
            self._updating = False
        # 画布拖手柄只发 property/geometry；状态文字旁路绑定，需随控件一起刷新（否则显示旧行列）。
        self._refresh_slot_grid_status()

    def reset_text_cursors(self) -> None:
        """让未编辑的单行输入框从开头显示。

        窗口首次显示时，Qt 的焦点链可能把某个 QLineEdit 的光标挪到末尾；即使随后把焦点
        交给画布，光标位置仍保留，长用途说明会只显示结尾。启动完成后统一回到开头。
        正在输入（有焦点或正在更新）的输入框绝不改动。
        """
        if self._updating:
            return
        for entry in self.bindings:
            if entry["kind"] != "line":
                continue
            widget = entry["widget"]
            try:
                if not widget.hasFocus() and widget.cursorPosition() != 0:
                    widget.setCursorPosition(0)
                    widget.deselect()
            except RuntimeError:
                pass

    # ------------------------------------------------------------------ 基础控件工厂
    def _line(self, scope: str, path: str, placeholder: str = "", *, reason: str = "property",
              label: str | None = None, max_length: int | None = None) -> QLineEdit:
        edit = QLineEdit(self.content)
        value = self._get_value(scope, path)
        edit.setText("" if value is None else str(value))
        edit.setCursorPosition(0)
        edit.setPlaceholderText(placeholder)
        if max_length:
            edit.setMaxLength(max_length)
        edit.textEdited.connect(lambda text: self._live(scope, path, text, reason=reason, label=label or "编辑属性"))
        edit.editingFinished.connect(self.store.finish_edit)
        self._bind(edit, scope, path, "line")
        return edit

    def _textarea(self, scope: str, path: str, height: int = 66, placeholder: str = "") -> CommitTextEdit:
        edit = CommitTextEdit(self.content)
        value = self._get_value(scope, path)
        edit.setPlainText("" if value is None else str(value))
        edit.setPlaceholderText(placeholder)
        edit.setFixedHeight(height)
        edit.textChanged.connect(lambda: self._live(scope, path, edit.toPlainText(), label="编辑文本") if not self._updating and not edit.signalsBlocked() else None)
        edit.editingFinished.connect(self.store.finish_edit)
        self._bind(edit, scope, path, "plain")
        return edit

    def _number(self, scope: str, path: str, minimum: float, maximum: float, step: float = 1,
                decimals: int = 0, prefix: str = "", suffix: str = "", width: int | None = None) -> UnitInput:
        value = self._get_value(scope, path)
        try:
            value = float(value if value is not None else 0)
        except (TypeError, ValueError):
            value = 0.0
        unit = UnitInput(prefix, value, minimum, maximum, step, decimals, suffix, self.content)
        if width:
            unit.setFixedWidth(width)
        unit.valueChanged.connect(lambda v: self._live(scope, path, v, label="编辑属性"))
        unit.editingDone.connect(self.store.finish_edit)
        self._bind(unit, scope, path, "unit")
        return unit

    def _color(self, scope: str, path: str) -> ColorInput:
        value = self._get_value(scope, path)
        control = ColorInput(str(value or "#ffffff"), self.content)
        control.valueEdited.connect(lambda v: self._live(scope, path, v, label="编辑颜色"))
        control.committed.connect(self.store.finish_edit)
        self._bind(control, scope, path, "color")
        return control

    def _select(self, scope: str, path: str, choices: list[tuple], label: str = "编辑选项") -> QComboBox:
        combo = QComboBox(self.content)
        value = self._get_value(scope, path)
        for val, text in choices:
            combo.addItem(str(text), val)
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.currentIndexChanged.connect(
            lambda _: self.store.mutate(self._make_mutator(scope, path, combo.currentData()), label, reason="property"))
        self._bind(combo, scope, path, "select")
        combo.setCursor(Qt.CursorShape.PointingHandCursor)
        # QComboBox 默认是 WheelFocus：滚轮会让它抢焦点并闪绿边，看起来像“被选中”。
        # 必须去掉 WheelFocus，只让真实点击/键盘 Tab 聚焦；聚焦之后才允许滚轮调值。
        combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        return combo

    def _toggle_row(self, label_text: str, scope: str, path: str, tooltip: str = "") -> QWidget:
        wrapper = QWidget(self.content)
        layout = QHBoxLayout(wrapper)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)
        label = QLabel(label_text, wrapper)
        label.setObjectName("toggleLabel")
        if tooltip:
            label.setToolTip(tooltip)
        toggle = ToggleSwitch(bool(self._get_value(scope, path)), wrapper)
        if tooltip:
            toggle.setToolTip(tooltip)
        toggle.toggled.connect(lambda checked: self.store.mutate(
            self._make_mutator(scope, path, bool(checked)), "修改开关", reason="property"))
        layout.addWidget(label)
        layout.addStretch(1)
        layout.addWidget(toggle)
        self._bind(toggle, scope, path, "switch")
        return wrapper

    def _segmented(self, scope: str, path: str, choices: list[tuple[str, str]], *,
                   label: str = "修改选项", on_changed=None) -> SegmentedControl:
        current = self._get_value(scope, path)
        control = SegmentedControl(choices, current, self.content)
        if on_changed is not None:
            control.changed.connect(on_changed)
        else:
            control.changed.connect(lambda value: self.store.mutate(
                self._make_mutator(scope, path, value), label, reason="property"))
        self._bind(control, scope, path, "segmented")
        return control

    def _range_field(self, label_text: str, scope: str, path: str, minimum: int = 0, maximum: int = 100,
                     suffix: str = "%", default: int | None = None) -> QWidget:
        wrapper = QWidget(self.content)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        head = QHBoxLayout()
        label = QLabel(label_text, wrapper)
        label.setObjectName("fieldLabel")
        out_label = QLabel("", wrapper)
        out_label.setObjectName("fieldLabel")
        out_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        out_label.setFixedWidth(44)
        head.addWidget(label)
        head.addStretch(1)
        head.addWidget(out_label)
        layout.addLayout(head)
        slider = QSlider(Qt.Orientation.Horizontal, wrapper)
        slider.setRange(minimum, maximum)
        value = self._get_value(scope, path)
        try:
            # 缺省不写入模型的可选属性（如长页独立透明度）用右侧默认值显示，而不是误显示成 0%。
            fallback = minimum if default is None else default
            slider.setValue(int(round(float(value if value is not None else fallback))))
        except (TypeError, ValueError):
            slider.setValue(minimum)
        slider.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        slider.setCursor(Qt.CursorShape.PointingHandCursor)
        out_label.setText(f"{slider.value()}{suffix}")
        slider.valueChanged.connect(lambda v: self._slider_changed(slider, scope, path, v, out_label, suffix))
        slider.sliderReleased.connect(self.store.finish_edit)
        self._bind(slider, scope, path, "slider", (out_label, suffix))
        layout.addWidget(slider)
        return wrapper

    def _slider_changed(self, slider: QSlider, scope: str, path: str, value: int, out_label: QLabel, suffix: str) -> None:
        out_label.setText(f"{value}{suffix}")
        if self._updating or slider.signalsBlocked():
            return
        self._live(scope, path, value, label="调整数值")

    def _action_buttons(self, commands: list[tuple[str, str, str]]) -> QWidget:
        row = QWidget(self.content)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(7)
        for command, text, style_name in commands:
            button = QPushButton(text, row)
            button.setObjectName(style_name)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, c=command: self.commandRequested.emit(c))
            layout.addWidget(button, 1)
        return row

    # ------------------------------------------------------------------ 画布设置（未选中）
    def _build_canvas(self) -> None:
        full = self.mode == "full"
        self.header_title.setText("画布设置")
        w, h = self.store.doc["screen"]["width"], self.store.doc["screen"]["height"]
        self.header_badge.setText(f"{C.ratio_label(w, h)} · {w}×{h}")
        self._section("工程名称" if not full else "工程信息")
        self._add(make_field("工程名称" if not full else "工程名称", self._line("meta", "name", "给布局起个名字", reason="meta-name", label="修改工程名称", max_length=120), self.content))
        if full:
            self._add(make_field("用途（给 AI 看的一句话）", self._line("meta", "useCase", "例如：Minecraft 1.20.1 行囊界面 / 主菜单", label="修改用途", max_length=500), self.content))
            self._add(make_field("简介", self._textarea("meta", "description", 68, "这个界面是什么、适合放在哪里、想让用户先看到什么……"), self.content))
            self._add(make_field("作者 / 署名", self._line("meta", "author", "可留空", label="修改作者", max_length=80), self.content))

        self._section("屏幕比例")
        card = QFrame(self.content)
        card.setObjectName("sectionCard")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(13, 11, 11, 11)
        card_layout.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(1)
        ratio = QLabel(C.ratio_label(w, h), card)
        ratio.setObjectName("ratioHero")
        size = QLabel(f"{w} × {h} px", card)
        size.setObjectName("ratioSize")
        screen_name = QLabel(self.store.doc["screen"].get("name", "画布"), card)
        screen_name.setObjectName("hintText")
        left.addWidget(ratio)
        left.addWidget(size)
        left.addWidget(screen_name)
        card_layout.addLayout(left, 1)
        change = QPushButton("更换…", card)
        change.setObjectName("miniButton")
        change.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        change.setCursor(Qt.CursorShape.PointingHandCursor)
        change.setToolTip("切换屏幕比例 / 分辨率 / Minecraft GUI 缩放预设")
        change.clicked.connect(self.screenDialogRequested.emit)
        card_layout.addWidget(change, 0, Qt.AlignmentFlag.AlignVCenter)
        self._add(card)
        if full:
            self._hint("相同比例换分辨率会整体等比缩放；换比例时各模块按「响应约束」自动归位或拉伸。")

        self._section("画布背景（底色 + 自定义图片）")
        bg = self.store.doc["screen"]["background"]
        bg_type = bg.get("type", "gradient")
        type_control = SegmentedControl(C.BG_CHOICES, bg_type, self.content)
        type_control.changed.connect(self._background_type_changed)
        self._add(type_control)
        from_control = self._color("background", "from")
        color_label = {"solid": "自定义纯色（点色块打开取色器）", "gradient": "渐变起始颜色", "transparent": "透明底的备用主色"}.get(bg_type, "主颜色") if full else ("纯色" if bg_type == "solid" else "主颜色")
        from_field = make_field(color_label, from_control, self.content)
        from_field.setEnabled(bg_type != "transparent")
        self.content_layout.addWidget(from_field)
        if full:
            to_control = self._color("background", "to")
            angle_control = self._number("background", "angle", 0, 360, 1, 0, "", "°")
            to_field = make_field("渐变结束色", to_control, self.content)
            angle_field = make_field("渐变方向（0°→右，90°→下）", angle_control, self.content)
            self.content_layout.addWidget(to_field)
            self.content_layout.addWidget(angle_field)
            to_field.setEnabled(bg_type == "gradient")
            angle_field.setEnabled(bg_type == "gradient")
        if bg_type == "transparent":
            self._hint("透明底色：不铺渐变/纯色，导出时无内容处保留透明通道；仍可叠加自定义背景图片，图片的透明/半透明区域也会保留。")

        # v1.3.0：自定义背景图片不再藏在透明画布禁用状态里；任何底色都能叠加、适配、调不透明度。
        image_box = self._build_background_image_controls(bg)
        self._add(image_box)
        if full:
            self._add(self._range_field("背景图片不透明度", "background", "imageOpacity", 0, 100, "%"))

            self._section("参考网格")
            grid_field = make_field("网格尺寸（px）", self._number("screen", "grid", 1, 128, 1, 0, "", " px"), self.content)
            self._add(grid_field)
            self._hint("网格仅作为编辑参考与吸附单位，不会出现在导出图片里。可在画布上方工具栏切换显示 / 吸附。")

            self._section("AI 交接")
            notice = QLabel("布局保存为结构化 JSON：每个模块有名称、用途说明、坐标、约束、颜色与文案。AI 可以直接读懂，也可以按格式修改后再导入。", self.content)
            notice.setObjectName("aiNotice")
            notice.setWordWrap(True)
            self._add(notice)
            self._add(self._action_buttons([
                ("open_ai", "打开交接说明", "subtleButton"),
                ("copy_json", "复制 JSON", "subtleButton"),
            ]))

    def _background_type_changed(self, value: str) -> None:
        self.store.finish_edit()
        self.store.mutate(self._make_mutator("background", "type", value), "修改背景类型", reason="property")
        QTimer.singleShot(0, self.rebuild)

    def _build_background_image_controls(self, bg: dict) -> QWidget:
        wrapper = QWidget(self.content)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        label = QLabel("自定义背景图片（自己的本地图片，画在所有模块后面）", wrapper)
        label.setObjectName("fieldLabel")
        label.setWordWrap(True)
        layout.addWidget(label)
        src = bg.get("image", "")
        preview = QLabel(wrapper)
        preview.setObjectName("backgroundPreview")
        preview.setAccessibleName("自定义背景图片预览")
        preview.setFixedHeight(112)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setStyleSheet("background-color:#0a1017; border:1px solid #1f2d3a; border-radius:7px;")
        image = DocumentRenderer.decode_image(src)
        if image is not None and not image.isNull():
            pixmap = QPixmap.fromImage(image).scaled(264, 102, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            preview.setPixmap(pixmap)
        else:
            preview.setText("还没有自定义背景图片\n点下方选择本地图片，或把已导入的图片层设为背景" if not src else "图片无法解析")
            preview.setWordWrap(True)
            preview.setStyleSheet("background-color:#0a1017; border:1px dashed #2a3c4a; border-radius:7px; color:#657d88; font-size:12px;")
        layout.addWidget(preview)
        row = QHBoxLayout()
        row.setSpacing(7)
        pick = QPushButton("选择背景图片…" if not src else "更换背景图片…", wrapper)
        pick.setObjectName("miniButton")
        pick.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.setToolTip("从本地选择自己的图片作为整张画布的背景；PNG/JPG/WebP/BMP/GIF首帧，单张≤6MB，自动嵌入工程。")
        pick.clicked.connect(lambda: self.pickImageRequested.emit("background"))
        row.addWidget(pick)
        if src:
            remove = QPushButton("移除", wrapper)
            remove.setObjectName("miniButton")
            remove.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.setToolTip("移除自定义背景图片；底色（渐变/纯色/透明）不变，可撤销。")
            remove.clicked.connect(self._remove_background_image)
            row.addWidget(remove)
        row.addStretch(1)
        layout.addLayout(row)
        if src:
            fit_combo = self._select("background", "imageFit", C.BG_IMAGE_FIT_CHOICES, label="修改背景图片显示方式")
            fit_field = make_field("背景图片显示方式", fit_combo, wrapper)
            fit_field.setToolTip("填满裁切：等比铺满画布，超出部分居中裁掉；完整显示：整张图可见，空白处露出底色；拉伸填满：改变比例铺满。")
            layout.addWidget(fit_field)
        return wrapper

    def _remove_background_image(self) -> None:
        """移除后重建，使预览/按钮/显示方式字段立即消失；store.mutate 仍只记一步历史。"""
        if self.store.mutate(self._make_mutator("background", "image", ""), "移除背景图片", reason="property"):
            QTimer.singleShot(0, self.rebuild)

    def reveal_background_controls(self) -> None:
        """滚动到自定义背景图片/适配控件，导入后用户能立即看到自己图片的预览与选项。"""
        target = next((entry["widget"] for entry in self.bindings
                       if entry["scope"] == "background" and entry["path"] in ("imageFit", "imageOpacity")), None)
        if target is None:
            return
        # 重建后Qt的滚动范围要等布局激活；直接按控件在content里的实际Y定位，比ensureWidgetVisible更可靠。
        layout = self.content.layout()
        if layout is not None:
            layout.activate()
        self.content.adjustSize()
        top = target.mapTo(self.content, target.rect().topLeft()).y()
        bar = self.scroll.verticalScrollBar()
        bar.setValue(max(bar.minimum(), min(bar.maximum(), top - 150)))

    # ------------------------------------------------------------------ 单个模块
    def _build_single(self, node: dict) -> None:
        solo = self.store.solo_group_member == node["id"]
        if solo:
            self._add(self._action_buttons([("exit_solo", "完成单独编辑 · 返回整组", "subtleButton")]))
            self._hint("正在单独编辑组合成员：这里的文字、颜色、样式、尺寸和位置只改这个成员，组合关系保留。复制、删除、层级/显隐/锁定等整组操作仍按整组执行；按 Esc 也可返回整组。")
        if self.mode == "full":
            self._build_single_full(node)
        else:
            self._build_single_simple(node)
        if solo:
            self.header_title.setText("单独编辑")
            self.header_badge.setText("组内成员")

    def _simple_actions(self) -> None:
        """精简模式把最常用的复制/删除放到顶部，不用滚到长表单底部。"""
        self._add(self._action_buttons([
            ("duplicate", "复制一份", "subtleButton"),
            ("delete", "删除", "dangerButton"),
        ]))

    def _build_geometry_compact(self, node: dict) -> None:
        """精简模式只留一行 X/Y/W/H；不夹带对齐图标、锁定比例和长篇说明。"""
        f = node["frame"]
        units = []
        embedded_parent = self.store.node(node.get("parentId")) if node.get("parentId") else None
        if embedded_parent is not None:
            x_min, x_max = M.embedded_x_bounds(embedded_parent, f["width"], f["height"], node.get("rotation", 0))
            y_min = M.embedded_y_minimum(node)
        else:
            x_min, x_max, y_min = -100000, 100000, -100000
        for prefix, key, minimum, maximum, tip in (
            ("X", "x", x_min, x_max, "X：页面在屏幕画布上的位置（不是滚动位置）" if node.get("type") == "scroll" else ("X：父长页正文视口内，按当前旋转外接框可放置的 frame.x 范围（随滚动移动）" if embedded_parent else "X：模块左边缘到画布左边的距离")),
            ("Y", "y", y_min, 100000, "Y：页面在屏幕画布上的位置（不是滚动位置）" if node.get("type") == "scroll" else ("Y：旋转后外接框上沿不能越过正文顶部；范围按当前旋转计算，随滚动移动" if embedded_parent else "Y：模块上边缘到画布上边的距离")),
            ("W", "width", 8, 20000, "W：长页固定可见窗口的宽度；不是内容总宽度或屏幕分辨率" if node.get("type") == "scroll" else "W：模块宽度（设计像素）"),
            ("H", "height", 8, 20000, "H：长页固定可见窗口的高度；不是内容总长度。内容总高与可滚动距离请看画布上方长页工作区" if node.get("type") == "scroll" else "H：模块高度（设计像素）"),
        ):
            unit = UnitInput(prefix, f[key], minimum, maximum, 1, 0, parent=self.content)
            unit.setToolTip(tip)
            unit.valueChanged.connect(lambda val, p=f"frame.{key}": self._live("node", p, float(val), reason="geometry", label="调整位置尺寸") if not self._updating else None)
            unit.editingDone.connect(self.store.finish_edit)
            self._bind(unit, "node", f"frame.{key}", "unit")
            units.append(unit)
        self._add(self._row(units, spacing=5))
        rotation = UnitInput("旋转", node.get("rotation", 0), -360, 360, 1, 0, parent=self.content)
        rotation.setToolTip("旋转角度（度）：正数顺时针，负数逆时针；也可在画布上沿四个角向外的对角线拖动窄条旋转区")
        rotation.valueChanged.connect(lambda val: self._live("node", "rotation", float(val), reason="geometry", label="旋转模块") if not self._updating else None)
        rotation.editingDone.connect(self.store.finish_edit)
        self._bind(rotation, "node", "rotation", "unit")
        self._add(self._row([rotation], spacing=5))

    def _shape_field(self):
        """精简/完整共用的形状字段，名称和选项只在这里拼装。"""
        return make_field(C.SHAPE_LABEL, self._select("node", "props.shape", C.SHAPE_CHOICES), self.content)

    def _font_family_fields(self):
        """各类型的完整属性共用字体/字重下拉，避免重复拼装同一组字段。"""
        return [
            make_field("字体", self._select("node", "props.fontFamily", C.FONT_CHOICES), self.content),
            make_field("字重", self._select("node", "props.fontWeight", [(w, str(w)) for w in C.FONT_WEIGHTS]), self.content),
        ]

    def _build_single_simple(self, node: dict) -> None:
        """v1.4.0 默认精简：只显示常用、能直接改的内容，所有高级项在完整模式。"""
        node_type = node["type"]
        solo = self.store.solo_group_member == node["id"]
        meta = C.TYPE_META[node_type]
        embedded_parent = self.store.node(node.get("parentId")) if node.get("parentId") else None
        if embedded_parent:
            self._hint(f'内嵌在长页「{embedded_parent["name"]}」的正文里，和页面一起滚动。下面的 X / Y 是页面内容坐标，不是在屏幕画布上的坐标。')
        # 已有格阵的物品格最常用的是拉伸/行列/固定格子大小，放最上面；其它模块先给复制/删除。
        if node_type != "slot":
            self.header_title.setText("模块属性")
            self.header_badge.setText(meta["label"])
            if not solo:
                self._simple_actions()
        if node_type == "panel":
            self._section("标题与文字")
            self._add(make_field("标题", self._line("node", "props.title", "例如：旅者行囊", max_length=80), self.content))
            self._add(make_field("副标题", self._line("node", "props.subtitle", "可选：一句简短说明", max_length=140), self.content))
            self._section("常用外观")
            self._add(make_field("底色填充", self._color("node", "style.fill"), self.content))
        elif node_type == "button":
            self._section("按钮文字")
            self._add(make_field("按钮文字", self._line("node", "props.label", "按钮上显示的文字", max_length=60), self.content))
            self._add(self._row([
                make_field("字号", self._number("node", "props.fontSize", 6, 300, 1, 0), self.content),
                make_field("文字颜色", self._color("node", "props.textColor"), self.content),
            ]))
            self._section("常用外观")
            self._add(make_field("按钮底色", self._color("node", "style.fill"), self.content))
        elif node_type == "label":
            self._section("文本内容与字体")
            self._hint("这是独立的文本模块：下面的字体、字号、框大小和 X/Y 只改这块文字，不影响外层长页的自带文字。")
            self._add(make_field("文字内容（支持换行）", self._textarea("node", "props.text", 78, "在这里输入文字…"), self.content))
            self._add(self._row(self._font_family_fields()))
            self._add(self._row([
                make_field("字号", self._number("node", "props.fontSize", 6, 300, 1, 0), self.content),
                make_field("行高（倍）", self._number("node", "props.lineHeight", 0.6, 4, 0.05, 2), self.content),
            ]))
            self._add(self._row([
                make_field("水平对齐", self._segmented("node", "props.align", C.ALIGN_CHOICES["label"], label="修改水平对齐"), self.content),
                make_field("文字颜色", self._color("node", "props.color"), self.content),
            ]))
        elif node_type == "slot":
            self.header_title.setText("模块属性")
            self.header_badge.setText(meta["label"])
            self._section("物品格阵列（拉伸）")
            self._build_slot_grid(node)
            self._section("格子内容")
            self._add(make_field("物品图标（选择后优先于字符）", self._asset_palette(str(node["props"].get("assetId", ""))), self.content))
            self._add(self._row([
                make_field("备用字符（未选图标时显示）", self._line("node", "props.glyph", "例如：★", max_length=4), self.content),
                make_field("数量角标（留空不显示）", self._count_input(node["props"].get("count")), self.content),
            ]))
        elif node_type == "image":
            self._section("图片")
            self._build_node_image_controls(node, compact=True)
            self._add(self._row([
                make_field("显示方式", self._select("node", "props.fit", C.IMAGE_FIT_CHOICES), self.content),
                make_field("裁剪形状", self._select("node", "props.shape", C.SHAPE_CHOICES), self.content),
            ]))
        elif node_type in ("progress", "slider"):
            self._section("滑块" if node_type == "slider" else "进度")
            self._add(make_field("标签文字（可留空）", self._line("node", "props.label", "例如：音量、灵敏度", max_length=40), self.content))
            self._add(self._range_field("滑块数值" if node_type == "slider" else "进度数值", "node", "props.value", 0, 100, "%"))
            if node_type == "slider":
                self._add(make_field("滑块柄样式", self._segmented("node", "style.knobStyle", C.THUMB_STYLE_CHOICES,
                                                                 label="修改滑块柄质感"), self.content))
        elif node_type == "scroll":
            self._build_scroll_controls(node, compact=True)
        elif node_type == "shape":
            self._section("形状与颜色")
            self._add(self._shape_field())
            self._add(make_field("填充色", self._color("node", "style.fill"), self.content))
        self._build_embedded_text_layout(node, compact=True)
        self._section("长页可见窗口（W / H，不是总长度）" if node_type == "scroll" else "位置与尺寸")
        self._build_geometry_compact(node)
        if node_type == "slot" and not solo:
            self._simple_actions()

    def _build_single_full(self, node: dict) -> None:
        node_type = node["type"]
        meta = C.TYPE_META[node_type]
        self.header_title.setText("模块属性")
        self.header_badge.setText(meta["label"])

        # v1.2.0：恢复“内容与文字”在最前——进度条的标签/数值、按钮的文字等是首要属性，
        # 不能为了先看样式把它们推到下面。外观紧随内容，几何/图层/备注随后，响应约束仍在底部高级区。
        embedded_parent = self.store.node(node.get("parentId")) if node.get("parentId") else None
        if embedded_parent:
            self._hint(f'内嵌在长页「{embedded_parent["name"]}」的正文里。可像普通模块一样改样式/文字，在画布或图层中选中后拖动；X / Y 是正文内容坐标，页面滚动时随父长页一起移动。')
        else:
            self._hint("先改文字与内容、外观样式，再微调位置；底部「响应约束」只影响以后更换画布比例时的归位。")
        self._section("长页内容与滚动" if node_type == "scroll" else "内容与文字")
        self._build_content(node)
        self._build_embedded_text_layout(node, compact=False)
        if node_type == "slot":
            self._section("物品格阵列（拉伸）")
            self._build_slot_grid(node)

        self._section("外观样式（颜色 / 边框 / 边角）")
        self._build_style(node)

        self._section("位置与尺寸")
        self._build_geometry(node)

        self._section("图层信息")
        name_field = make_field("模块名称（图层面板里显示）", self._line("node", "name", "给这个模块起个名字", reason="name", label="修改模块名称", max_length=80), self.content)
        self._add(name_field)

        self._section("备注")
        note = self._textarea("node", "note", 68, "这个模块是做什么的？点了会发生什么？给 AI / 协作者留一句话…")
        self._add(make_field("设计 / 交互说明（会写进 AI 交接文档）", note, self.content))

        if embedded_parent is None:
            self._section("高级：响应约束（换画布比例时）")
            self._build_constraints([node["id"]], node["constraints"].get("h"), node["constraints"].get("v"))

        self.content_layout.addSpacing(6)
        if self.store.solo_group_member == node["id"]:
            self._add(self._action_buttons([("exit_solo", "完成单独编辑 · 返回整组", "subtleButton")]))
        else:
            self._add(self._action_buttons([
                ("save_template", "存为模板", "subtleButton"),
                ("duplicate", "复制模块", "subtleButton"),
                ("delete", "删除", "dangerButton"),
            ]))

    def _build_content(self, node: dict) -> None:
        node_type = node["type"]
        props = node["props"]
        if node_type == "panel":
            self._add(make_field("标题", self._line("node", "props.title", "例如：旅者行囊", max_length=80), self.content))
            self._add(make_field("副标题", self._line("node", "props.subtitle", "可选：一句简短说明 / 英文小字", max_length=140), self.content))
            self._add(make_field("小符号（可留空）", self._line("node", "props.icon", "★  ◆  !", max_length=12), self.content))
            self._add(self._row(self._font_family_fields()))
            self._add(make_field("标题 / 副标题字号", self._row([
                self._number("node", "props.titleSize", 6, 300, 1, 0),
                self._number("node", "props.subtitleSize", 6, 200, 1, 0),
            ], spacing=4), self.content))
            self._add(make_field("标题对齐", self._segmented("node", "props.align", C.ALIGN_CHOICES["panel"], label="修改标题对齐"), self.content))
            self._add(make_field("标题颜色", self._color("node", "props.titleColor"), self.content))
            self._add(make_field("副标题颜色", self._color("node", "props.subtitleColor"), self.content))
            self._add(self._toggle_row("显示标题区", "node", "props.showHeader"))
            self._add(self._toggle_row("标题下方画分隔线", "node", "props.divider"))
            self._add(make_field("分隔线颜色", self._color("node", "props.dividerColor"), self.content))

        elif node_type == "button":
            self._add(make_field("按钮文字", self._line("node", "props.label", "按钮上显示的文字", max_length=60), self.content))
            self._add(make_field("图标符号（可留空）", self._line("node", "props.icon", "→  ▶  ★", max_length=12), self.content))
            self._add(make_field("按键提示（右侧键帽；只做标注，可留空）", self._line("node", "props.hotkey", "例如：E / Enter / Esc", max_length=24, label="修改按键提示"), self.content))
            self._add(self._row(self._font_family_fields()))
            self._add(self._row([
                make_field("字号", self._number("node", "props.fontSize", 6, 300, 1, 0), self.content),
                make_field("字距", self._number("node", "props.letterSpacing", -10, 100, 0.5, 1), self.content),
            ]))
            self._add(make_field("文字对齐", self._segmented("node", "props.align", C.ALIGN_CHOICES["button"], label="修改文字对齐"), self.content))
            self._add(make_field("文字颜色", self._color("node", "props.textColor"), self.content))
            self._add(make_field("动作 / 命令名（给程序看；本工具不执行）", self._line("node", "props.action", "例如：save_point / open_settings", max_length=80, label="修改动作语义"), self.content))
            self._add(make_field("悬停提示 / 补充说明", self._line("node", "props.tooltip", "可留空", max_length=200), self.content))

        elif node_type == "label":
            self._add(make_field("文字内容（支持换行）", self._textarea("node", "props.text", 78, "在这里输入文字…"), self.content))
            self._add(self._row(self._font_family_fields()))
            self._add(self._row([
                make_field("字号", self._number("node", "props.fontSize", 6, 300, 1, 0), self.content),
                make_field("行高（倍）", self._number("node", "props.lineHeight", 0.6, 4, 0.05, 2), self.content),
            ]))
            self._add(make_field("字距", self._number("node", "props.letterSpacing", -10, 100, 0.5, 1), self.content))
            self._add(self._toggle_row("斜体", "node", "props.italic"))
            self._add(make_field("水平对齐", self._segmented("node", "props.align", C.ALIGN_CHOICES["label"], label="修改水平对齐"), self.content))
            self._add(make_field("垂直对齐", self._segmented("node", "props.valign", C.VALIGN_CHOICES, label="修改垂直对齐"), self.content))
            self._add(make_field("文字颜色", self._color("node", "props.color"), self.content))

        elif node_type == "slot":
            self._add(make_field("物品图标（选择后优先于字符）", self._asset_palette(str(props.get("assetId", ""))), self.content))
            self._add(self._row([
                make_field("备用字符（未选图标时显示）", self._line("node", "props.glyph", "例如：★", max_length=4), self.content),
                make_field("数量角标（留空不显示）", self._count_input(props.get("count")), self.content),
            ]))
            self._add(make_field("字符颜色", self._color("node", "props.glyphColor"), self.content))

        elif node_type == "image":
            self._build_node_image_controls(node)
            self._add(make_field("图片说明（alt / 给 AI 看）", self._line("node", "props.alt", "例如：主角立绘、场景背景…", max_length=200), self.content))
            self._add(self._row([
                make_field("显示方式", self._select("node", "props.fit", C.IMAGE_FIT_CHOICES), self.content),
                make_field("裁剪形状", self._select("node", "props.shape", C.SHAPE_CHOICES), self.content),
            ]))

        elif node_type in ("progress", "slider"):
            is_slider = node_type == "slider"
            self._add(make_field("标签文字（可留空）", self._line("node", "props.label", "例如：音量、灵敏度、生命、经验", max_length=40), self.content))
            self._add(self._range_field("滑块数值" if is_slider else "进度数值", "node", "props.value", 0, 100, "%"))
            self._add(self._row([
                make_field("数值后缀", self._line("node", "props.suffix", "%", max_length=8), self.content),
                make_field("标签字号", self._number("node", "props.labelSize", 6, 200, 1, 0), self.content),
            ]))
            if is_slider:
                self._add(self._row(self._font_family_fields()))
            self._add(make_field("标签 / 数值颜色", self._color("node", "props.labelColor"), self.content))
            self._add(self._toggle_row("显示标签", "node", "props.showLabel"))
            self._add(self._toggle_row("显示数值", "node", "props.showValue"))

        elif node_type == "shape":
            self._add(self._shape_field())
            self._hint("矩形、圆角/切角可继续调整；椭圆、三角形、菱形、多边形、星形、心形、箭头及其它矢量形状使用固定轮廓。")

        elif node_type == "scroll":
            self._build_scroll_controls(node, compact=False)

    def _build_embedded_text_layout(self, node: dict, *, compact: bool) -> None:
        """模块内嵌文字的位置与独立字号；坐标是相对默认位置的像素偏移，可负可正。"""
        node_type, props = node["type"], node["props"]

        def pair(title, key_a, key_b, tip):
            row = self._row([
                self._number("node", f"props.{key_a}", -20000, 20000, 1, 0, "X", " px"),
                self._number("node", f"props.{key_b}", -20000, 20000, 1, 0, "Y", " px"),
            ], spacing=4)
            field = make_field(title, row, self.content)
            field.setToolTip(tip)
            self._add(field)

        if node_type == "panel":
            self._section("内嵌文字：位置与大小")
            self._hint("标题、副标题是面板的内容文字，不拆成独立图层也能移动和缩放。偏移相对原排版位置，正数向右/下，负数向左/上；文字仍裁切在面板内。")
            if compact:
                self._add(make_field("标题 / 副标题字号", self._row([
                    self._number("node", "props.titleSize", 6, 300, 1, 0),
                    self._number("node", "props.subtitleSize", 6, 200, 1, 0),
                ], spacing=4), self.content))
            pair("标题偏移（X / Y）", "titleOffsetX", "titleOffsetY", "移动面板标题；字号见上/下方，可在完整属性里改字体、字重、颜色。")
            pair("副标题偏移（X / Y）", "subtitleOffsetX", "subtitleOffsetY", "单独移动副标题，不改变标题和底板。")
        elif node_type == "button":
            self._section("内嵌文字：位置微调")
            self._hint("按钮文字的字号、字体、字重、颜色和字距可调；这里再给文字（连同左侧图标）一个 X/Y 偏移。按键提示键帽独立留在右侧。")
            pair("文字偏移（X / Y）", "textOffsetX", "textOffsetY", "相对按钮原文字位置的像素偏移；正数右/下，负数左/上。")
        elif node_type in ("progress", "slider"):
            self._section("内嵌文字：位置与大小")
            is_slider = node_type == "slider"
            if compact:
                label = self._number("node", "props.labelSize", 6, 200, 1, 0)
                field = make_field("标签 / 数值字号", label, self.content)
                self._add(field)
            if is_slider:
                self._hint("滑块的标签和数值可以一起移动；字号用「标签字号」（完整属性里还可改字体、字重）。")
                pair("文字偏移（X / Y）", "labelOffsetX", "labelOffsetY", "移动滑块上方标签/数值；默认仍在顶部居中。")
            else:
                self._hint("进度条上方的标签、数值可分别移动；字号用「标签字号」。")
                pair("标签偏移（X / Y）", "labelOffsetX", "labelOffsetY", "只移动左侧进度标签。")
                pair("数值偏移（X / Y）", "valueOffsetX", "valueOffsetY", "只移动右侧数值/百分比。")
        elif node_type == "slot":
            self._section("内嵌文字：位置与大小")
            self._hint("备用字符与数量角标都能单独调坐标和字号；0 字号表示沿用随格子大小自动缩放。")
            self._add(self._row([
                make_field("备用字符字号（0=自动）", self._number("node", "props.glyphSize", 0, 1000, 1, 0), self.content),
                make_field("角标字号（0=自动）", self._number("node", "props.countSize", 0, 1000, 1, 0), self.content),
            ], spacing=6))
            pair("备用字符偏移（X / Y）", "glyphOffsetX", "glyphOffsetY", "相对格子中心的字符偏移；正数右/下，负数左/上。")
            pair("数量角标偏移（X / Y）", "countOffsetX", "countOffsetY", "相对右下角默认角标位置的偏移；正数右/下，负数左/上。")

    def _build_scroll_controls(self, node: dict, *, compact: bool) -> None:
        props = node["props"]
        self._section("长页自带文字")
        self._hint("这里改的是外层长页自己的标题、副标题、正文。画布上单独放置的「文本」、按钮、滑块等是内嵌模块，要选中那个模块改它自己的字体和 X/Y。")
        self._add(make_field("顶部固定标题（可留空）", self._line("node", "props.title", "例如：旅者手册", max_length=80), self.content))
        self._add(make_field("固定副标题（可留空）", self._line("node", "props.subtitle", "可留空或写简短说明", max_length=140), self.content))
        self._hint("正文每行一条，过长自动换行；标题固定。")
        self._add(make_field("长页正文（每行一条）", self._textarea("node", "props.content", 108, "在这里输入长页内容，每行一条…"), self.content))
        self._section("长页文字排版（自带文字）")
        self._hint("自带文字自动从上往下排：字号和行高决定占多高；内边距控制四周留白，条目间距控制正文行之间。要任意摆放文字，请放独立的「文本」模块。")
        self._add(self._row(self._font_family_fields()))
        self._add(make_field("标题 / 副标题字号", self._row([
            self._number("node", "props.titleSize", 6, 300, 1, 0),
            self._number("node", "props.subtitleSize", 6, 200, 1, 0),
        ], spacing=4), self.content))
        self._add(make_field("正文字号 / 行高（倍）", self._row([
            self._number("node", "props.fontSize", 6, 300, 1, 0),
            self._number("node", "props.lineHeight", 0.6, 4, 0.05, 2),
        ], spacing=4), self.content))
        self._add(make_field("字距 / 条目间距 / 内边距", self._row([
            self._number("node", "props.letterSpacing", -10, 100, 0.5, 1),
            self._number("node", "props.itemGap", 0, 500, 1, 0),
            self._number("node", "props.contentPadding", 0, 400, 1, 0),
        ], spacing=4), self.content))
        if not compact:
            self._add(self._row([
                make_field("正文颜色", self._color("node", "props.textColor"), self.content),
                make_field("标题颜色", self._color("node", "props.titleColor"), self.content),
            ]))
            self._add(self._row([
                make_field("副标题颜色", self._color("node", "props.subtitleColor"), self.content),
                make_field("分隔线颜色", self._color("node", "props.dividerColor"), self.content),
            ]))
            self._add(self._toggle_row("标题下方画分隔线", "node", "props.divider"))
        self._add(self._range_field("内容透明度（标题、正文与内嵌模块）", "node", "props.contentOpacity", default=100))
        self._add(self._range_field("背景透明度（底色、渐变、边框与投影）", "node", "props.backgroundOpacity", default=100))
        if compact:
            # 字号、行高、字体与内边距直接可见；滚动条微调/颜色等高级项留在完整属性。
            self._section("滚动预览")
            self._hint("外层长页的 W × H 是固定可见窗口，不是总长度。内容总高度由自带文字和内嵌模块的最下沿自动算出；内容高过窗口的部分才可滚动。画布上方的「整页布局 / 滚动预览」可切换查看全部内容或只看窗口。")
            self._add(self._row([
                make_field("滚动条放在", self._select("node", "props.scrollbarSide", C.SCROLLBAR_SIDE_CHOICES, label="修改滚动条所在侧"), self.content),
                make_field("滚动条宽度", self._number("node", "props.scrollbarWidth", 2, 80, 1, 0, "", " px"), self.content),
            ], spacing=6))
            return
        else:
            self._hint("选中长页后，点击左侧普通模块或把卡片拖进正文，就会嵌入页面一起移动；也可在「整页布局」中直接布置视口外内容。标题固定在页顶，正文和内嵌模块一起滚动。")
            self._section("滚动条与滚动位置")
            self._hint("滚动条可放左侧或右侧，X 以向右为正微调水平位置，Y 以向下为正调整轨道顶部（默认轨道下沿固定，向下时相应缩短）。文字列会自动排在滚动条旁边，轨道移动或加宽也不会盖住文字。滑块高度默认按「可见区 / 内容总高」自适应；填大于 0 的固定高度才会覆盖自动值。")
            self._add(self._row([
                make_field("滚动条放在", self._select("node", "props.scrollbarSide", C.SCROLLBAR_SIDE_CHOICES, label="修改滚动条所在侧"), self.content),
                make_field("滚动条宽度", self._number("node", "props.scrollbarWidth", 2, 80, 1, 0), self.content),
            ]))
            self._add(self._row([
                make_field("水平微调 X（正=右）", self._number("node", "props.scrollbarOffsetX", -20000, 20000, 1, 0), self.content),
                make_field("垂直微调 Y（正=下）", self._number("node", "props.scrollbarOffsetY", -20000, 20000, 1, 0), self.content),
            ]))
            self._add(self._row([
                make_field("与正文间距", self._number("node", "props.scrollbarGap", 0, 240, 1, 0), self.content),
                make_field("圆角（0=直角像素风）", self._number("node", "props.scrollbarRadius", 0, 80, 1, 0), self.content),
            ]))
            self._add(self._row([
                make_field("最小滑块高度", self._number("node", "props.scrollbarMinThumb", 4, 4000, 1, 0), self.content),
                make_field("滑块固定高度（0=自动）", self._number("node", "props.scrollbarThumbHeight", 0, 10000000, 1, 0), self.content),
            ]))
            self._add(self._row([
                make_field("滚动条轨道色", self._color("node", "props.scrollbarTrack"), self.content),
                make_field("滑块颜色", self._color("node", "props.scrollbarThumb"), self.content),
            ]))
            self._add(self._row([
                make_field("滑块边框颜色", self._color("node", "props.scrollbarBorder"), self.content),
                make_field("边框粗细", self._number("node", "props.scrollbarBorderWidth", 0, 24, 1, 0), self.content),
            ]))
            self._add(make_field("滑块样式（高光/凹凸随主色生成）",
                                 self._segmented("node", "props.scrollbarThumbStyle", C.THUMB_STYLE_CHOICES,
                                                 label="修改滚动条滑块质感"), self.content))
            self._add(self._toggle_row("显示滚动条", "node", "props.showScrollbar"))
            self._add(make_field("当前滚动位置（px，0 = 顶部）", self._number("node", "props.scrollY", 0, 10000000, 1, 0, "", " px"), self.content))
            reset = QPushButton("回到长页顶部", self.content)
            reset.setObjectName("subtleButton")
            reset.setToolTip("把当前长页滚回最上方；不会删除任何正文。")
            reset.clicked.connect(self._scroll_to_top)
            self._add(reset)

    def _scroll_to_top(self) -> None:
        if self.current_id is None:
            return
        self.store.finish_edit()
        self._live("node", "props.scrollY", 0, reason="property", label="回到长页顶部")
        self.store.finish_edit()

    def _build_geometry(self, node: dict) -> None:
        f = node["frame"]
        embedded_parent = self.store.node(node.get("parentId")) if node.get("parentId") else None
        if embedded_parent is not None:
            x_min, x_max = M.embedded_x_bounds(embedded_parent, f["width"], f["height"], node.get("rotation", 0))
            y_min = M.embedded_y_minimum(node)
        else:
            x_min, x_max, y_min = -100000, 100000, -100000
        x = UnitInput("X", f["x"], x_min, x_max, 1, 0, parent=self.content)
        y = UnitInput("Y", f["y"], y_min, 100000, 1, 0, parent=self.content)
        w = UnitInput("W", f["width"], 8, 20000, 1, 0, parent=self.content)
        h = UnitInput("H", f["height"], 8, 20000, 1, 0, parent=self.content)
        for unit, path, tip in ((x, "frame.x", "X：模块左边缘相对父长页正文内容起点的距离，范围由正文左右边界决定（随滚动移动）" if embedded_parent else "X：模块左边缘到画布左边的距离"),
                                (y, "frame.y", "Y：模块上边缘相对父长页正文内容起点的距离，最小为 0（不能放到正文顶部之外）；随滚动移动" if embedded_parent else "Y：模块上边缘到画布上边的距离"),
                                (w, "frame.width", "W：长页固定可见窗口宽；不是内容总宽" if node.get("type") == "scroll" else "W：模块宽度（设计像素）"),
                                (h, "frame.height", "H：长页固定可见窗口高；不是内容总长度" if node.get("type") == "scroll" else "H：模块高度（设计像素）")):
            unit.setToolTip(tip)
            unit.valueChanged.connect(lambda val, p=path: self._live("node", p, float(val), reason="geometry", label="调整位置尺寸") if not self._updating else None)
            unit.editingDone.connect(self.store.finish_edit)
            self._bind(unit, "node", path, "unit")
        self._add(self._row([x, y, w, h], spacing=5))
        if embedded_parent:
            self._hint("这是父长页的正文内容坐标：X 从正文窗口左边起，Y 从滚到顶部时的正文窗口上边起；不是在屏幕画布上的坐标。W / H 是模块自身宽高。可在画布上方「整页布局」中查看并拖动视口外的模块。")
        elif node.get("type") == "scroll":
            self._hint("X / Y 是长页在屏幕画布上的摆放位置。W / H 是固定可见窗口的大小；内容总高和最大滚动距离会随文字、字号、内嵌模块自动计算，显示在画布上方的长页工作区。")
        else:
            self._hint("X / Y 为模块左上角到画布左上角的距离；W / H 为宽高，单位 px。")
        self._add(make_field("旋转角度（正数顺时针）", self._number("node", "rotation", -360, 360, 1, 0, "", "°"), self.content))
        if C.STYLE_CONFIG[node["type"]].get("padding"):
            self._add(make_field("内边距（标题距面板边缘）", self._number("node", "style.padding", 0, 200, 1, 0, "", " px"), self.content))
        self._add(self._toggle_row("锁定宽高比", "node", "lockAspect", "缩放或修改宽高时保持当前比例；适合物品格与图片。"))

        if embedded_parent is not None:
            return
        align_row = QWidget(self.content)
        layout = QHBoxLayout(align_row)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(3)
        label = QLabel("对齐到画布", align_row)
        label.setObjectName("fieldLabel")
        layout.addWidget(label)
        layout.addStretch(1)
        for mode, (icon_name, tip) in ALIGN_ICON.items():
            if mode.startswith("distribute"):
                continue
            button = QPushButton(self.content)
            button.setObjectName("alignToolButton")
            button.setIcon(icons.icon(icon_name, "#b3c7c9", 18))
            button.setIconSize(QSize(18, 18))
            button.setToolTip(f"{tip}（对齐画布）")
            button.setAccessibleName(f"{tip}（对齐画布）")
            button.setFixedSize(30, 30)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda checked=False, m=mode: self._align_to_canvas(m))
            layout.addWidget(button)
        self._add(align_row)

    def _align_to_canvas(self, mode: str) -> None:
        node_id = self.current_id

        def apply(doc):
            M.align_nodes(doc, [node_id], mode, to_canvas=True)

        if self.store.mutate(apply, "对齐模块到画布", reason="property"):
            QTimer.singleShot(0, self.rebuild)

    def _build_constraints(self, ids: list[str], h_value, v_value) -> None:
        h_row = QWidget(self.content)
        hl = QHBoxLayout(h_row)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        h_label = QLabel("水平", h_row)
        h_label.setObjectName("fieldLabel")
        h_label.setFixedWidth(28)
        h_control = SegmentedControl(C.CONSTRAINT_H, h_value, h_row)
        h_control.changed.connect(lambda val: self._set_constraints(ids, "h", val))
        if self.current_id:
            self._bind(h_control, "node", "constraints.h", "segmented")
        hl.addWidget(h_label)
        hl.addWidget(h_control, 1)
        self._add(h_row)

        v_row = QWidget(self.content)
        vl = QHBoxLayout(v_row)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(8)
        v_label = QLabel("垂直", v_row)
        v_label.setObjectName("fieldLabel")
        v_label.setFixedWidth(28)
        v_control = SegmentedControl(C.CONSTRAINT_V, v_value, v_row)
        v_control.changed.connect(lambda val: self._set_constraints(ids, "v", val))
        if self.current_id:
            self._bind(v_control, "node", "constraints.v", "segmented")
        vl.addWidget(v_label)
        vl.addWidget(v_control, 1)
        self._add(v_row)
        self._hint("换比例时：靠左 / 靠右保持边距，居中保持中心，拉伸随画布变宽或变高。")

    def _set_constraints(self, ids: list[str], axis: str, value: str) -> None:
        if self._updating:
            return
        self.store.finish_edit()
        selected = list(self.store.selection)
        self.store.mutate(lambda doc: M.set_constraints(doc, ids, axis, value),
                          "修改响应约束", reason="property", selection=selected)

    # ------------------------------------------------------------------ 物品格拉伸格阵（v1.4.0）
    def _refresh_slot_grid_status(self) -> None:
        label = getattr(self, "_slot_grid_status", None)
        node = self.store.node(self.current_id) if self.current_id else None
        grid = M.get_slot_grid(node) if node else None
        if label is None or grid is None:
            return
        try:
            label.setText(self._slot_grid_summary(node, grid))
        except RuntimeError:
            pass

    @staticmethod
    def _slot_grid_summary(node: dict, grid: dict) -> str:
        f = node["frame"]
        cell = C.slot_grid_rects(float(f["width"]), float(f["height"]), grid)[0]
        return f'{grid["rows"]} 行 × {grid["cols"]} 列 · 共 {grid["rows"] * grid["cols"]} 格 · 每格 {cell[2]:g} × {cell[3]:g} px'

    def _build_slot_grid(self, node: dict) -> None:
        """一个物品格可拉成同尺寸格阵；固定大小时拖画布手柄增删整行整列。"""
        grid = M.get_slot_grid(node)
        if grid is None:
            button = QPushButton("拉伸成 2×2 物品格阵列", self.content)
            button.setObjectName("tinyAccentButton")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip("把当前一个物品格拉伸成2行×2列同尺寸格子（共4格），每格44×44默认大小、间距4px；之后可用列/行输入框或拖手柄整列整行继续拉伸。可Ctrl+Z撤销。")
            button.setAccessibleName("将物品格拉伸成2行2列同尺寸阵列")
            button.clicked.connect(self._enable_slot_grid)
            self._add(button)
            self._hint("一个物品格就能拉成多行多列同尺寸格子；之后拖右下角手柄整列/整行拉伸。")
            return

        self._slot_grid_status = QLabel(self._slot_grid_summary(node, grid), self.content)
        self._slot_grid_status.setObjectName("slotGridStatus")
        self._slot_grid_status.setWordWrap(True)
        self._add(self._slot_grid_status)

        cols = UnitInput("列", grid["cols"], 1, C.SLOT_GRID_MAX_COLS, 1, 0, parent=self.content)
        rows = UnitInput("行", grid["rows"], 1, C.SLOT_GRID_MAX_ROWS, 1, 0, parent=self.content)
        gap = UnitInput("距", grid["gap"], 0, C.SLOT_GRID_GAP_MAX, 1, 0, parent=self.content)
        for key, widget, tip in (("cols", cols, "列数：固定大小时外框会按整列增减；不固定时外框不变、单格变窄"),
                                 ("rows", rows, "行数：固定大小时外框会按整行增减；不固定时外框不变、单格变矮"),
                                 ("gap", gap, "格子之间的间距（px）")):
            widget.setToolTip(tip)
            widget.valueChanged.connect(lambda val, k=key: self._update_slot_grid_field(k, int(val)) if not self._updating else None)
            widget.editingDone.connect(self.store.finish_edit)
            self._bind(widget, "node", f"props.slotGrid.{key}", "unit")
        self._add(self._row([
            make_field("列", cols, self.content),
            make_field("行", rows, self.content),
            make_field("间距", gap, self.content),
        ], spacing=6))

        toggle_row = QWidget(self.content)
        toggle_layout = QHBoxLayout(toggle_row)
        toggle_layout.setContentsMargins(0, 2, 0, 2)
        toggle_layout.setSpacing(8)
        toggle_label = QLabel("固定物品格大小", toggle_row)
        toggle_label.setObjectName("toggleLabel")
        toggle_tip = "开：单格保持固定宽高，拖右下角只增减行列、外框按整格对齐。\n关：外框大小不变，改行列或拖边框时同尺寸的格子一起变宽变窄。"
        toggle_label.setToolTip(toggle_tip)
        toggle = ToggleSwitch(grid["fixedSize"], toggle_row)
        toggle.setToolTip(toggle_tip)
        toggle.setAccessibleName("固定物品格大小")
        toggle.toggled.connect(lambda checked: self._update_slot_grid_field("fixedSize", bool(checked)) if not self._updating else None)
        self._bind(toggle, "node", "props.slotGrid.fixedSize", "switch")
        toggle_layout.addWidget(toggle_label)
        toggle_layout.addStretch(1)
        toggle_layout.addWidget(toggle)
        self._add(toggle_row)
        self._hint("固定大小已开：拖右下角或边手柄按整行整列吸附，保持每格一样大。也可直接改上面的行/列/间距。" if grid["fixedSize"]
                   else "固定大小已关：外框内均分成同尺寸格子，改行/列/拉扯外框时每格跟着缩放。")
        self._add(self._action_buttons([
            ("slot_grid_col_plus", "＋1列", "subtleButton"),
            ("slot_grid_row_plus", "＋1行", "subtleButton"),
            ("slot_grid_reset", "还原单格", "subtleButton"),
        ]))
        if self.mode == "full":
            self._add(self._action_buttons([("slot_grid_explode", "拆成独立格子（每格可单独改）", "subtleButton")]))

    def _slot_grid_apply(self, label: str, operation, *, live_key: str | None = None, rebuild: bool = False) -> bool:
        node_id = self.current_id
        def apply(doc):
            node = M.get_node(doc, node_id)
            if node is None or node.get("type") != "slot":
                return False
            return bool(operation(node))
        if live_key is not None:
            changed = self.store.live_edit(apply, key=live_key, label=label, reason="property")
        else:
            self.store.finish_edit()
            changed = self.store.mutate(apply, label, reason="property")
        if changed:
            self._refresh_slot_grid_status()
            if rebuild:
                QTimer.singleShot(0, self.rebuild)
        return bool(changed)

    def _update_slot_grid_field(self, key: str, value) -> None:
        if self._updating:
            return
        if key == "fixedSize":
            self._slot_grid_apply("切换固定物品格大小", lambda n: M.update_slot_grid(n, fixedSize=value), rebuild=True)
        else:
            self._slot_grid_apply("调整物品格阵", lambda n: M.update_slot_grid(n, **{key: value}),
                                  live_key=self._key("node", f"props.slotGrid.{key}"))

    def _enable_slot_grid(self) -> None:
        def apply(doc):
            node = M.get_node(doc, self.current_id)
            return bool(node and M.enable_slot_grid(node))
        self.store.finish_edit()
        if self.store.mutate(apply, "拉伸物品格阵", reason="property"):
            self.toastRequested.emit("已拉伸成 2 行 × 2 列同尺寸物品格；可继续加行列或拖手柄拉伸，Ctrl+Z 可撤销。")
            QTimer.singleShot(0, self.rebuild)

    def _slot_grid_step(self, axis: str, delta: int) -> None:
        def apply(node):
            grid = M.get_slot_grid(node)
            if grid is None:
                return False
            value = max(1, grid[axis] + delta)
            return M.update_slot_grid(node, **{axis: value})
        self._slot_grid_apply("调整物品格数量", apply, rebuild=False)

    def _reset_slot_grid(self) -> None:
        def apply(doc):
            node = M.get_node(doc, self.current_id)
            return bool(node and M.reset_slot_grid(node))
        self.store.finish_edit()
        if self.store.mutate(apply, "还原单个物品格", reason="property"):
            self.toastRequested.emit("已还原为单个物品格，保留当前单格大小与内容。")
            QTimer.singleShot(0, self.rebuild)

    def _explode_slot_grid(self) -> None:
        node_id = self.current_id
        holder: dict = {}
        def apply(doc):
            holder["ids"] = M.explode_slot_grid(doc, node_id)
            return holder["ids"]
        self.store.finish_edit()
        if self.store.mutate(apply, "拆成独立物品格", reason="structure"):
            new_ids = holder["ids"]
            self.store.set_selection(new_ids)
            self.toastRequested.emit(f"已拆成 {len(new_ids)} 个可单独编辑的物品格；一次撤销可还原格阵。")
        else:
            self.toastRequested.emit("格阵太大，拆开会超过 1000 个节点上限；请先减少行列。")

    def _on_slot_grid_command(self, command: str) -> None:
        if command == "slot_grid_col_plus":
            self._slot_grid_step("cols", 1)
        elif command == "slot_grid_row_plus":
            self._slot_grid_step("rows", 1)
        elif command == "slot_grid_reset":
            self._reset_slot_grid()
        elif command == "slot_grid_explode":
            self._explode_slot_grid()

    # ------------------------------------------------------------------ 单个模块：图片 / 图标 / 外观
    def _build_node_image_controls(self, node: dict, compact: bool = False) -> None:
        wrapper = QWidget(self.content)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        label = QLabel("图片（自动嵌入工程；PNG 透明 / 半透明通道保留）", wrapper)
        label.setObjectName("fieldLabel")
        layout.addWidget(label)
        preview = QLabel(wrapper)
        preview.setFixedHeight(138)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        src = node["props"].get("src", "")
        image = DocumentRenderer.decode_image(src)
        if image is not None and not image.isNull():
            pixmap = QPixmap.fromImage(image).scaled(268, 128, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            preview.setPixmap(pixmap)
            preview.setStyleSheet("background-color:#0a1017; border:1px solid #1f2d3a; border-radius:7px;")
        else:
            preview.setText("还没有图片\n点下方「导入图片…」；支持 PNG / JPG / WebP / BMP / GIF 首帧" if not src else "图片数据无法解析，请重新选择")
            preview.setStyleSheet("background-color:#0a1017; border:1px dashed #2a3c4a; border-radius:7px; color:#657d88; font-size:12px;")
        preview.setWordWrap(True)
        layout.addWidget(preview)
        row = QHBoxLayout()
        row.setSpacing(7)
        pick = QPushButton("导入图片…" if not src else "更换图片…", wrapper)
        pick.setObjectName("miniButton")
        pick.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.clicked.connect(lambda: self.pickImageRequested.emit("node"))
        row.addWidget(pick)
        if src:
            remove = QPushButton("移除", wrapper)
            remove.setObjectName("miniButton")
            remove.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            remove.clicked.connect(lambda: self.store.mutate(self._make_mutator("node", "props.src", ""), "移除图片", reason="property"))
            row.addWidget(remove)
            if self.store.solo_group_member is None:
                to_bg = QPushButton("设为画布背景", wrapper)
                to_bg.setObjectName("tinyAccentButton")
                to_bg.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                to_bg.setCursor(Qt.CursorShape.PointingHandCursor)
                to_bg.setToolTip("把这张自己的图片移到所有模块后面，成为整张画布的自定义背景；会从前景图层移入背景（可一步撤销），并沿用当前的显示方式与不透明度。")
                to_bg.setAccessibleName("将这张图片设为画布背景")
                to_bg.clicked.connect(lambda: self.commandRequested.emit("background_from_node"))
                row.addWidget(to_bg)
        row.addStretch(1)
        layout.addLayout(row)
        self.content_layout.addWidget(wrapper)
        if not compact:
            self._hint("透明 / 半透明 PNG 直接保留原通道；要整张图变淡，调下方「外观样式」的「不透明度」。新导入的图片层默认透明底，不会给透明区域补一块深色底。已有图片时可点「设为画布背景」移到所有模块后方；也可以直接在画布工具栏点「自定义背景」选本地图片。")

    def _count_input(self, value) -> NullableCountInput:
        control = NullableCountInput(value, self.content)
        control.valueChanged.connect(lambda v: self._live("node", "props.count", v, label="修改数量角标"))
        control.editingDone.connect(self.store.finish_edit)
        self._bind(control, "node", "props.count", "nullable")
        return control

    def _asset_palette(self, current_asset: str) -> QWidget:
        wrapper = QWidget(self.content)
        wrapper.setObjectName("assetChipFrame")
        grid = QGridLayout(wrapper)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)
        buttons: list[tuple[str, QPushButton]] = []
        options = [("", None)] + [(aid, pixel_art.asset_name(aid)) for aid in pixel_art.ASSET_ORDER]
        columns = 6
        for index, (asset_id, title) in enumerate(options):
            button = QPushButton(wrapper)
            button.setObjectName("assetChip")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedSize(40, 40)
            if asset_id:
                button.setIcon(icons.pixel_icon(asset_id, 30))
                button.setIconSize(QSize(30, 30))
                button.setToolTip(title)
                button.setAccessibleName(f"选择图标：{title}")
            else:
                button.setText("无")
                button.setToolTip("不使用像素图标（改用备用字符）")
                button.setAccessibleName("不使用像素图标")
            button.setChecked((asset_id or "") == (current_asset or ""))
            button.clicked.connect(lambda checked=False, aid=asset_id: self._choose_asset(aid, buttons))
            grid.addWidget(button, index // columns, index % columns)
            buttons.append((asset_id, button))
        return wrapper

    def _choose_asset(self, asset_id, buttons) -> None:
        self.store.finish_edit()
        self.store.mutate(self._make_mutator("node", "props.assetId", asset_id or ""), "选择物品图标", reason="property")
        for aid, button in buttons:
            button.blockSignals(True)
            button.setChecked((aid or "") == (asset_id or ""))
            button.blockSignals(False)

    def _build_style(self, node: dict) -> None:
        node_type = node["type"]
        cfg = C.STYLE_CONFIG[node_type]
        style = node["style"]
        if node_type in ("progress", "slider"):
            self._add(make_field("轨道底色", self._color("node", "style.track"), self.content))
        if node_type == "slider":
            self._add(make_field("滑块柄颜色", self._color("node", "style.knob"), self.content))
            self._add(make_field("滑块柄样式", self._segmented("node", "style.knobStyle", C.THUMB_STYLE_CHOICES,
                                                             label="修改滑块柄质感"), self.content))
        if cfg.get("fill"):
            self._add(make_field(cfg["fill"], self._color("node", "style.fill"), self.content))
        gradient_toggle = None
        fill2_field = None
        angle_input = None
        if cfg.get("gradient"):
            gradient_on = bool(style.get("fill2"))
            gradient_toggle = ToggleSwitch(gradient_on, self.content)
            gradient_toggle.setToolTip("关闭为纯色；打开后使用主色 → 结束色的线性渐变")
            row = QWidget(self.content)
            layout = QHBoxLayout(row)
            layout.setContentsMargins(0, 2, 0, 2)
            label = QLabel("渐变填充", row)
            label.setObjectName("toggleLabel")
            layout.addWidget(label)
            layout.addStretch(1)
            layout.addWidget(gradient_toggle)
            self.content_layout.addWidget(row)
            fill2_control = self._color("node", "style.fill2")
            fill2_field = make_field("渐变结束色", fill2_control, self.content)
            angle_input = self._number("node", "style.gradientAngle", 0, 360, 5, 0, "", "°")
            angle_field = make_field("渐变角度（0°→右，90°→下）", angle_input, self.content)
            self.content_layout.addWidget(fill2_field)
            self.content_layout.addWidget(angle_field)
            fill2_field.setEnabled(gradient_on)
            angle_field.setEnabled(gradient_on)

            def toggle_gradient(checked, nid=node["id"], end_field=fill2_field, ang_field=angle_field):
                self.store.finish_edit()

                def apply(doc):
                    target = M.get_node(doc, nid)
                    if target is None:
                        return
                    if checked:
                        target["style"]["fill2"] = C.mix_hex(target["style"].get("fill", "#243449"), "#ffffff", 0.18)
                    else:
                        target["style"]["fill2"] = ""
                        if target["style"].get("gradientAngle") in (None, 0):
                            target["style"]["gradientAngle"] = 180

                if self.store.mutate(apply, "切换渐变填充", reason="property"):
                    end_field.setEnabled(checked)
                    ang_field.setEnabled(checked)
                    self.sync_values()

            gradient_toggle.toggled.connect(toggle_gradient)
        if cfg.get("border"):
            border_control = self._color("node", "style.border")
            width_control = self._number("node", "style.borderWidth", 0, 24, 0.5, 1)
            self._pair("边框颜色", border_control, "边框粗细", width_control)
        if cfg.get("corner"):
            is_vector_shape = node_type in ("shape", "image") and node["props"].get("shape", "rect") != "rect"
            if not is_vector_shape:
                corner_control = self._segmented("node", "style.corner", C.CORNER_CHOICES, label="修改边角样式")
                radius_control = self._number("node", "style.radius", 0, 1000000, 1, 1, "", " px")
                self._pair("边角样式", corner_control, "圆角 / 切角大小（直角忽略）", radius_control)
                self._hint("圆角、切角会随数值一直加深，到短边一半时达到几何极限：圆角成为胶囊/圆形，切角成为最窄的菱形/六边形。超过极限仍保持极限形状。")
        if cfg.get("bevel"):
            self._add(self._toggle_row("凸起边线（像游戏物品槽位）", "node", "style.bevel"))
            self._add(make_field("边线风格（原版 MC 用「凸起 / 凹入」+「直角」）",
                                 self._segmented("node", "style.bevelStyle", C.BEVEL_STYLE_CHOICES,
                                                 label="修改凸起边线风格"), self.content))
        if cfg.get("shadow"):
            self._add(self._toggle_row("柔和投影", "node", "style.shadow"))
        overall_opacity_label = "整体不透明度（再叠加到内容和背景）" if node_type == "scroll" else "不透明度"
        self._add(self._range_field(overall_opacity_label, "node", "style.opacity", 0, 100, "%"))

    # ------------------------------------------------------------------ 多选
    def _build_multi(self, nodes: list[dict]) -> None:
        ids = [n["id"] for n in nodes]
        group_ids = {n.get("groupId") for n in nodes if n.get("groupId")}
        has_groups = bool(group_ids)
        all_grouped = (len(nodes) >= 2 and all(n.get("groupId") for n in nodes)
                       and len(group_ids) == 1)
        self.header_title.setText(f"组合 · {len(nodes)} 项" if all_grouped else f"已选 {len(nodes)} 项")
        self.header_badge.setText("组合" if all_grouped else "多选")
        movable = [n for n in nodes if not n.get("locked", False)]
        simple = self.mode == "simple"
        self._section("组合")
        group_commands = []
        if len(nodes) >= 2 and not all_grouped:
            group_commands.append(("group", "组合为整体", "subtleButton"))
        if has_groups:
            group_commands.append(("ungroup", "取消组合", "subtleButton"))
        can_embed = (all(n.get("type") != "scroll" and not n.get("parentId") and not n.get("locked", False)
                         for n in nodes)
                     and any(n.get("type") == "scroll" and not n.get("parentId")
                             and n.get("visible", True) and not n.get("locked", False)
                             for n in self.store.doc["nodes"]))
        if can_embed:
            group_commands.append(("embed_in_scroll", "移入长页…", "subtleButton"))
        if group_commands:
            self._add(self._action_buttons(group_commands))
        hint = ("同组模块会一起选择、移动、复制和删除。要单独改某个成员的文字、颜色、样式或位置：双击它、右键「单独编辑此成员（保留组合）」，或点下面的成员按钮；不会拆散组合。"
                if all_grouped else
                "可把按钮的背景、图标、文字等选中后「组合为整体」；组合后一起移动/复制，Ctrl+G。")
        if can_embed:
            hint += " 想把整组放进长页，点「移入长页…」或右键选目标长页，它会嵌入当前可见正文并保持组内相对位置。"
        self._hint(hint)

        if all_grouped:
            self._section("单独编辑组内成员（保留组合）")
            self._hint("只选中该成员进行修改，其他成员和组合关系不动。按 Esc 或「完成单独编辑 · 返回整组」恢复整组选择。")
            for member in nodes:
                button = QPushButton(f"单独编辑 · {member['name']}", self.content)
                button.setObjectName("subtleButton")
                button.setProperty("groupMemberId", member["id"])
                button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(f"单独编辑组合成员「{member['name']}」：只改这个模块，不取消或拆散组合。")
                button.clicked.connect(lambda checked=False, member_id=member["id"]: self.commandRequested.emit("edit_member:" + member_id))
                self.content_layout.addWidget(button)

        self._section("对齐所选模块")
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        order = ["left", "hcenter", "right", "top", "vcenter", "bottom", "distribute_h", "distribute_v"]
        for i, mode in enumerate(order):
            icon_name, tip = ALIGN_ICON[mode]
            button = QPushButton(self.content)
            button.setObjectName("miniButton")
            button.setIcon(icons.icon(icon_name, "#b2c6c8", 18))
            button.setIconSize(QSize(18, 18))
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(31)
            if mode.startswith("distribute") and len(movable) < 3:
                button.setEnabled(False)
            if not movable or has_groups:
                button.setEnabled(False)
            button.clicked.connect(lambda checked=False, m=mode: self._align_multi(m))
            grid.addWidget(button, i // 4, i % 4)
        self.content_layout.addLayout(grid)
        if not simple:
            self._hint("组合内的成员会保持相对位置；请先取消组合再分别对齐。" if has_groups
                       else "对齐以所选模块的整体边界为基准；等距分布至少需要 3 个未锁定模块。")

            self._section("统一响应约束")
            h_values = {n["constraints"].get("h") for n in nodes}
            v_values = {n["constraints"].get("v") for n in nodes}
            h_value = next(iter(h_values)) if len(h_values) == 1 else None
            v_value = next(iter(v_values)) if len(v_values) == 1 else None
            self._build_constraints(ids, h_value, v_value)

            self._section("已选模块")
            box = QFrame(self.content)
            box.setObjectName("hintCard")
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(11, 9, 11, 9)
            box_layout.setSpacing(4)
            for node in nodes[:16]:
                meta = C.TYPE_META[node["type"]]
                hidden_tag = "" if node.get("visible", True) else "（隐藏）"
                label = QLabel(f'{meta["label"]} · {_elide(node["name"], 20)}{hidden_tag}', box)
                label.setObjectName("mutedText")
                box_layout.addWidget(label)
            if len(nodes) > 16:
                more = QLabel(f"…还有 {len(nodes) - 16} 个模块", box)
                more.setObjectName("hintText")
                box_layout.addWidget(more)
            self.content_layout.addWidget(box)

        self.content_layout.addSpacing(4)
        commands = ([("duplicate", "复制所选", "subtleButton"), ("delete", "删除所选", "dangerButton"),
                     ("save_template", "存为模板", "subtleButton")] if simple else [
                        ("save_template", "存为复用模板", "subtleButton"),
                        ("duplicate", "复制", "subtleButton"),
                        ("delete", "删除", "dangerButton"),
                    ])
        self._add(self._action_buttons(commands))

    def _align_multi(self, mode: str) -> None:
        if any(node.get("groupId") for node in self.store.selected_nodes()):
            return
        ids = list(self.store.selection)
        self.store.finish_edit()
        if mode.startswith("distribute_"):
            axis = "h" if mode.endswith("_h") else "v"
            self.store.mutate(lambda doc: M.distribute_nodes(doc, ids, axis), "等距分布", reason="property", selection=ids)
        else:
            self.store.mutate(lambda doc: M.align_nodes(doc, ids, mode, to_canvas=False), "对齐所选模块", reason="property", selection=ids)

    # ------------------------------------------------------------------ 给主窗口 / 画布用
    def focus_primary_field(self) -> None:
        """双击画布模块时，把焦点送进它的第一个内容输入框。"""
        for entry in self.bindings:
            if entry["scope"] == "node" and entry["kind"] in ("line", "plain") and entry["path"].startswith("props."):
                widget = entry["widget"]
                if widget.isVisible():
                    widget.setFocus(Qt.FocusReason.ShortcutFocusReason)
                    if isinstance(widget, QLineEdit):
                        widget.selectAll()
                    return
