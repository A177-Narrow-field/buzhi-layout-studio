# -*- coding: utf-8 -*-
"""原生 Qt 小部件：开关、分段控件、色块输入、单位数字框、提示气泡等。"""
from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QColorDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox,
                               QDoubleSpinBox, QVBoxLayout, QWidget)

from . import icons
from .painting import parse_color
from . import theme


def clear_layout(layout) -> None:
    """清空一个布局（包括嵌套布局）并安全销毁控件。"""
    if layout is None:
        return
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child_layout = item.layout()
        if widget is not None:
            # 先隐藏再延迟销毁。不要 setParent(None)：在 DeferredDelete 真正执行前，旧控件会
            # 短暂成为顶层窗口（还是可见的 QWidget），在一堆控件重建/撤销时可能闪屏。
            widget.hide()
            widget.deleteLater()
        elif child_layout is not None:
            clear_layout(child_layout)


def divider_line() -> QFrame:
    line = QFrame()
    line.setObjectName("dividerLine")
    line.setFixedHeight(1)
    return line


def text_label(text="", object_name="", word_wrap=False, parent=None) -> QLabel:
    label = QLabel(text, parent)
    if object_name:
        label.setObjectName(object_name)
    label.setWordWrap(word_wrap)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return label


def icon_button(icon_name: str, tooltip: str, color: str = "#afc2c3", size: int = 18,
                object_name: str = "iconButton", checkable: bool = False) -> QPushButton:
    button = QPushButton()
    button.setObjectName(object_name)
    button.setIcon(icons.icon(icon_name, color, size))
    button.setIconSize(QSize(size, size))
    button.setToolTip(tooltip)
    button.setCheckable(checkable)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if object_name in ("iconButton", "stageIconButton"):
        button.setFixedSize(32 if object_name == "iconButton" else 31, 32 if object_name == "iconButton" else 31)
    return button


def qcolor_to_hex(color: QColor) -> str:
    name = color.name(QColor.NameFormat.HexRgb)
    if color.alpha() < 255:
        return name + f"{color.alpha():02x}"
    return name


class Toast(QLabel):
    """浮在窗口底部居中的短暂提示。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, msec: int = 3200) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(msec)

    def clear(self) -> None:
        """立即收起当前提示，并取消它的自动隐藏计时（切换文档时避免旧提示误导）。"""
        self._timer.stop()
        self.hide()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        self.adjustSize()
        x = max(12, (parent.width() - self.width()) // 2)
        y = max(12, parent.height() - 58)
        self.move(x, y)


class ToggleSwitch(QAbstractButton):
    """34×19 的原生绘制开关，用于布尔属性。"""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(36, 20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def sizeHint(self):
        return QSize(36, 20)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        if not self.isEnabled():
            track = QColor("#1b2630")
        elif self.isChecked():
            track = QColor(theme.ACCENT if not self.underMouse() else theme.ACCENT_HOVER)
        else:
            track = QColor("#2b3947" if not self.underMouse() else "#364859")
        p.fillPath(path, track)
        if self.isChecked() and self.isEnabled():
            p.strokePath(path, QPen(QColor("#a2f2d8"), 1))
        elif self.hasFocus():
            p.strokePath(path, QPen(QColor(theme.ACCENT), 1.3))
        knob_x = self.width() - 18 if self.isChecked() else 3
        knob_color = QColor("#07271f") if self.isChecked() and self.isEnabled() else (QColor("#eaf2ef") if self.isEnabled() else QColor("#65757c"))
        p.setBrush(knob_color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(knob_x, 4, 12, 12)
        p.end()


class SegmentedControl(QWidget):
    """一排互斥按钮（靠左 / 居中 / 靠右 / 拉伸）。值变化时发 changed(str)。"""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], value: str | None = None, parent=None):
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        self._value = value
        self._updating = False
        frame = QFrame(self)
        frame.setObjectName("segmentedFrame")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        for val, label in options:
            button = QPushButton(label, frame)
            button.setObjectName("segmentButton")
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setChecked(val == value)
            button.clicked.connect(lambda checked=False, v=val: self._clicked(v))
            layout.addWidget(button, 1)
            self._buttons[val] = button

    def _clicked(self, value: str) -> None:
        if self._updating:
            return
        if value == self._value:
            return
        self._value = value
        self.changed.emit(value)

    def value(self):
        return self._value

    def set_value(self, value) -> None:
        self._updating = True
        self._value = value
        for val, button in self._buttons.items():
            button.setChecked(val == value)
        self._updating = False


class ColorInput(QFrame):
    """色块 + 十六进制输入。valueEdited(str) 实时；committed() 表示一次选色完成。"""

    valueEdited = Signal(str)
    committed = Signal()

    HEX = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")

    def __init__(self, value: str = "#ffffff", parent=None):
        super().__init__(parent)
        self.setObjectName("colorInput")
        self._value = value.lower() if isinstance(value, str) and self.HEX.match(value) else "#ffffff"
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 3, 4, 3)
        layout.setSpacing(4)
        self.swatch = QPushButton(self)
        self.swatch.setObjectName("colorSwatch")
        self.swatch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.swatch.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.swatch.setToolTip("点击打开取色器")
        self.swatch.clicked.connect(self._pick_color)
        self.hex_edit = QLineEdit(self)
        self.hex_edit.setObjectName("colorHex")
        self.hex_edit.setMaxLength(9)
        self.hex_edit.setToolTip("可直接输入 #RRGGBB 或带透明度的 #RRGGBBAA")
        self.hex_edit.setText(self._value)
        self.hex_edit.setMinimumWidth(36)
        self.hex_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(0)
        self.hex_edit.textEdited.connect(self._text_edited)
        self.hex_edit.editingFinished.connect(self._editing_finished)
        layout.addWidget(self.swatch)
        layout.addWidget(self.hex_edit, 1)
        self.setFixedHeight(33)
        self._update_swatch()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def value(self) -> str:
        return self._value

    def _update_swatch(self) -> None:
        c = parse_color(self._value)
        self.swatch.setStyleSheet(
            f"QPushButton#colorSwatch {{ background-color: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()}); "
            f"border: 1px solid #526477; border-radius: 5px; min-width: 23px; max-width: 23px; min-height: 23px; max-height: 23px; padding: 0; }}"
            f"QPushButton#colorSwatch:hover {{ border: 1px solid #b3ccd5; }}")

    def set_value(self, value: str) -> None:
        if not isinstance(value, str) or not self.HEX.match(value):
            return
        self._value = value.lower()
        self.hex_edit.blockSignals(True)
        self.hex_edit.setText(self._value)
        self.hex_edit.blockSignals(False)
        self._update_swatch()

    def _text_edited(self, text: str) -> None:
        if self.HEX.match(text):
            self._value = text.lower()
            self._update_swatch()
            self.valueEdited.emit(self._value)

    def _editing_finished(self) -> None:
        if not self.HEX.match(self.hex_edit.text()):
            self.hex_edit.blockSignals(True)
            self.hex_edit.setText(self._value)
            self.hex_edit.blockSignals(False)
        self.committed.emit()

    def _pick_color(self) -> None:
        current = parse_color(self._value)
        chosen = QColorDialog.getColor(current, self, "选择颜色", QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if not chosen.isValid():
            return
        new_value = qcolor_to_hex(chosen)
        if new_value != self._value:
            self._value = new_value
            self.hex_edit.blockSignals(True)
            self.hex_edit.setText(new_value)
            self.hex_edit.blockSignals(False)
            self._update_swatch()
            self.valueEdited.emit(new_value)
            self.committed.emit()


class UnitInput(QFrame):
    """带前缀的小数字框（X / Y / W / H），无上下箭头。"""

    valueChanged = Signal(float)
    editingDone = Signal()

    def __init__(self, prefix: str = "", value: float = 0, minimum: float = 0, maximum: float = 100000,
                 step: float = 1, decimals: int = 0, suffix: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("unitInput")
        self.decimals = decimals
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(0)
        self.prefix_label = None
        if prefix:
            self.prefix_label = QLabel(prefix, self)
            self.prefix_label.setObjectName("unitPrefix")
            # 中文前缀（如「旋转」「列」「行」「距」）不能再塞进只够单个 X/Y 的16px里，否则会被裁到几乎看不见。
            self.prefix_label.setFixedWidth((12 * len(prefix) + 8) if not prefix.isascii() else 16)
            self.prefix_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(self.prefix_label)
        if decimals > 0:
            self.spin = QDoubleSpinBox(self)
            self.spin.setDecimals(decimals)
        else:
            self.spin = QSpinBox(self)
        self.spin.setObjectName("unitSpin")
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setValue(value)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.spin.setMinimumWidth(0)
        self.spin.setMaximumWidth(16777215)
        self.spin.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        if suffix:
            self.spin.setSuffix(suffix)
        layout.addWidget(self.spin, 1)
        self.setFixedHeight(31)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.spin.valueChanged.connect(lambda v: self.valueChanged.emit(float(v)))
        self.spin.editingFinished.connect(self.editingDone.emit)

    def value(self):
        return self.spin.value()

    def set_value(self, value) -> None:
        self.spin.blockSignals(True)
        try:
            self.spin.setValue(float(value) if self.decimals > 0 else int(round(float(value))))
        except (TypeError, ValueError):
            pass
        self.spin.blockSignals(False)

    def set_special_value_text(self, text: str) -> None:
        # QSpinBox 不支持空字符串作为特殊值；用于“数量”这类可为空的字段时使用外部包装。
        pass


class NullableCountInput(QFrame):
    """可为空的数量输入：空 = 不显示角标；数字 = 显示数量。"""

    valueChanged = Signal(object)
    editingDone = Signal()

    def __init__(self, value=None, parent=None):
        super().__init__(parent)
        self.setObjectName("unitInput")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 4, 0)
        self.edit = QLineEdit(self)
        self.edit.setObjectName("colorHex")
        self.edit.setPlaceholderText("无")
        self.edit.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self.edit.setToolTip("留空 = 不显示数量；填 2–99999 的数字")
        self.edit.setText("" if value is None else str(value))
        layout.addWidget(self.edit)
        self.setFixedHeight(31)
        self.edit.textEdited.connect(self._edited)
        self.edit.editingFinished.connect(self._finished)

    def value(self):
        text = self.edit.text().strip()
        if not text:
            return None
        try:
            return max(1, min(99999, int(text)))
        except ValueError:
            return None

    def set_value(self, value) -> None:
        self.edit.blockSignals(True)
        self.edit.setText("" if value is None else str(value))
        self.edit.blockSignals(False)

    def _edited(self, text: str) -> None:
        text = text.strip()
        if text == "":
            self.valueChanged.emit(None)
        elif text.isdigit():
            self.valueChanged.emit(max(1, min(99999, int(text))))

    def _finished(self) -> None:
        current = self.value()
        self.set_value(current)
        self.editingDone.emit()


class CommitTextEdit(QPlainTextEdit):
    """多行文本：失焦时发 editingFinished，用来结束一步撤销。"""

    editingFinished = Signal()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.editingFinished.emit()


def make_field(label_text: str, control: QWidget, parent=None) -> QWidget:
    wrapper = QWidget(parent)
    layout = QVBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    wrapper.setMinimumWidth(0)
    wrapper.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    label = QLabel(label_text, wrapper)
    label.setObjectName("fieldLabel")
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    layout.addWidget(label)
    layout.addWidget(control)
    return wrapper
