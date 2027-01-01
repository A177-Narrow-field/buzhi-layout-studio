# -*- coding: utf-8 -*-
"""原生 Qt 对话框：示例库、工程库、屏幕比例、AI 交接、快捷键帮助。"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import catalog as C
from . import icons
from . import model as M
from . import theme
from . import uninstaller as UN
from . import updater as U
from .painting import DocumentRenderer
from .storage import Storage
from .version import APP_VERSION
from .widgets import ToggleSwitch, icon_button, make_field


def _title_block(title: str, subtitle: str, parent: QWidget) -> tuple[QWidget, QVBoxLayout]:
    box = QWidget(parent)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    title_label = QLabel(title, box)
    title_label.setObjectName("dialogTitle")
    sub_label = QLabel(subtitle, box)
    sub_label.setObjectName("dialogSubtitle")
    sub_label.setWordWrap(True)
    layout.addWidget(title_label)
    layout.addWidget(sub_label)
    return box, layout


def _format_time(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(value)[:16]


def _plain_release_notes(text: str) -> str:
    """把 Release 的常见 Markdown 压成清爽纯文本，避免更新卡片露出 #、**、反引号。"""
    lines: list[str] = []
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line:
            if lines and lines[-1]:
                lines.append("")
            continue
        if line.startswith("```"):
            continue
        line = re.sub(r"^#{1,6}\s*", "", line)
        line = re.sub(r"^[-*+]\s+", "• ", line)
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        line = line.replace("**", "").replace("__", "").replace("`", "")
        lines.append(line)
    return "\n".join(lines).strip()[:1200]


class GalleryDialog(QDialog):
    def __init__(self, parent, examples: list[dict], loader):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle("示例库 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(1040, 760)
        self.setMinimumSize(780, 540)
        self.chosen = None
        self.docs: dict[str, dict] = {}
        for entry in examples:
            try:
                self.docs[entry["file"]] = loader(entry["file"])
            except Exception:
                continue

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget(self)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(26, 20, 20, 12)
        title_box, title_layout = _title_block("示例库", "挑一份现成的布局开始，所有模块都能拆开、拖动、改颜色。保存时会存成你工程库里的一份。", header)
        hl.addWidget(title_box, 1)
        # 关闭只保留系统标题栏的叉，不在对话框内容里重复画第二个叉。
        outer.addWidget(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(26, 6, 26, 24)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        valid = [entry for entry in examples if entry.get("file") in self.docs]
        if not valid:
            empty = QLabel("示例文件暂时缺失。\n可以新建空白画布，从左侧模块开始。", content)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color:#8fa4a8; font-size:14px; padding:80px;")
            grid.addWidget(empty, 0, 0, 1, 2)
        for i, entry in enumerate(valid):
            card = self._make_card(entry, content)
            grid.addWidget(card, i // 2, i % 2)
        grid.setRowStretch((len(valid) + 1) // 2, 1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

    def _make_card(self, entry: dict, parent: QWidget) -> QFrame:
        doc = self.docs[entry["file"]]
        card = QFrame(parent)
        card.setObjectName("galleryCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(7)
        preview = QLabel(card)
        preview.setObjectName("galleryPreview")
        preview.setFixedHeight(222)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = DocumentRenderer.render_to_pixmap(doc, 452, 212)
        preview.setPixmap(pixmap)
        layout.addWidget(preview)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = QLabel(entry.get("title", doc["meta"]["name"]), card)
        title.setObjectName("galleryTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        for tag in entry.get("tags", [])[:3]:
            tag_label = QLabel(str(tag), card)
            tag_label.setObjectName("tagLabel")
            title_row.addWidget(tag_label)
        layout.addLayout(title_row)

        w, h = doc["screen"]["width"], doc["screen"]["height"]
        meta = QLabel(f'{C.ratio_label(w, h)} · {w}×{h} · {len(doc["nodes"])} 个模块', card)
        meta.setObjectName("galleryMeta")
        layout.addWidget(meta)
        desc_text = entry.get("description") or doc["meta"]["description"] or doc["meta"].get("useCase", "")
        desc = QLabel(desc_text, card)
        desc.setObjectName("galleryDesc")
        desc.setWordWrap(True)
        desc.setMinimumHeight(36)
        layout.addWidget(desc)
        row = QHBoxLayout()
        row.addStretch(1)
        choose = QPushButton("使用这个示例", card)
        choose.setObjectName("primaryButton")
        choose.setCursor(Qt.CursorShape.PointingHandCursor)
        choose.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        choose.clicked.connect(lambda checked=False, e=entry: self._choose(e))
        row.addWidget(choose)
        layout.addLayout(row)
        return card

    def _choose(self, entry: dict) -> None:
        self.chosen = dict(entry)
        self.accept()


class ProjectsDialog(QDialog):
    def __init__(self, parent, storage: Storage):
        super().__init__(parent)
        self.storage = storage
        self.setObjectName("appDialog")
        self.setWindowTitle("我的工程 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(820, 680)
        self.setMinimumSize(680, 500)
        self.action = None
        self.project_id = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget(self)
        header_outer = QVBoxLayout(header)
        header_outer.setContentsMargins(24, 20, 20, 12)
        header_outer.setSpacing(10)
        top = QHBoxLayout()
        title_box, _ = _title_block("我的工程", f"本地工程库：{storage.projects_dir}", header)
        top.addWidget(title_box, 1)
        header_outer.addLayout(top)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        new_btn = QPushButton("＋ 新建空白布局", header)
        new_btn.setObjectName("primaryButton")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.clicked.connect(lambda: self._finish_action("new"))
        actions.addWidget(new_btn)
        import_btn = QPushButton("导入 JSON…", header)
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.clicked.connect(lambda: self._finish_action("import"))
        actions.addWidget(import_btn)
        actions.addStretch(1)
        folder_btn = QPushButton("打开工程文件夹", header)
        folder_btn.setObjectName("linkButton")
        folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        folder_btn.setToolTip(str(storage.projects_dir))
        folder_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(storage.projects_dir))))
        actions.addWidget(folder_btn)
        header_outer.addLayout(actions)
        outer.addWidget(header)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.list_layout = QVBoxLayout(self.content)
        self.list_layout.setContentsMargins(24, 4, 24, 22)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)
        self.refresh()

    def _finish_action(self, action: str) -> None:
        self.action = action
        self.accept()

    def refresh(self) -> None:
        self.storage.projects_dir.mkdir(parents=True, exist_ok=True)
        self.content.setParent(None)
        self.content.deleteLater()
        self.content = QWidget()
        self.list_layout = QVBoxLayout(self.content)
        self.list_layout.setContentsMargins(24, 4, 24, 22)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        projects = self.storage.list_projects()
        if not projects:
            card = QFrame(self.content)
            card.setObjectName("galleryCard")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(24, 34, 24, 34)
            layout.setSpacing(9)
            icon_label = QLabel(card)
            icon_label.setPixmap(icons.icon("folder", "#577784", 42).pixmap(44, 44))
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(icon_label)
            title = QLabel("工程库还是空的", card)
            title.setObjectName("galleryTitle")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(title)
            desc = QLabel("可以从示例库挑一份开始，或新建空白布局。\n编辑后点顶部的「保存工程」，它就会出现在这里。", card)
            desc.setObjectName("galleryDesc")
            desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
            desc.setWordWrap(True)
            layout.addWidget(desc)
            self.list_layout.addWidget(card)
        else:
            for item in projects:
                self.list_layout.addWidget(self._make_row(item))
        self.list_layout.addStretch(1)

    def _make_row(self, item: dict) -> QFrame:
        row = QFrame(self.content)
        row.setObjectName("projectRow")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(15, 11, 11, 11)
        layout.setSpacing(9)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        name = QLabel(item.get("name") or item["id"], row)
        name.setObjectName("projectName")
        meta = QLabel(f'{item.get("ratio", "自定义")} · {item["width"]}×{item["height"]} · {item["nodeCount"]} 个模块 · 更新于 {_format_time(item.get("updatedAt", ""))}', row)
        meta.setObjectName("projectMeta")
        desc_text = item.get("useCase") or item.get("description") or "还没有填写用途说明"
        if len(desc_text) > 85:
            desc_text = desc_text[:84] + "…"
        desc = QLabel(desc_text, row)
        desc.setObjectName("projectDesc")
        desc.setToolTip(item.get("description") or item.get("useCase") or "")
        texts.addWidget(name)
        texts.addWidget(meta)
        texts.addWidget(desc)
        layout.addLayout(texts, 1)
        open_btn = QPushButton("打开", row)
        open_btn.setObjectName("subtleButton")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda checked=False, pid=item["id"]: self._open(pid))
        layout.addWidget(open_btn)
        delete = icon_button("trash", "删除工程", "#c59399", 17)
        item_title = item.get("name") or item["id"]
        delete.clicked.connect(lambda checked=False, pid=item["id"], title=item_title: self._delete(pid, title))
        layout.addWidget(delete)
        return row

    def _open(self, project_id: str) -> None:
        self.action = "open"
        self.project_id = project_id
        self.accept()

    def _delete(self, project_id: str, title: str) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("删除工程")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"确定删除工程「{title}」吗？")
        box.setInformativeText("工程文件会从本地工程库中移走，此操作无法撤销。\n上一次保存前的备份文件也会一起移除。")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Yes).setText("删除")
        box.button(QMessageBox.StandardButton.Cancel).setText("取消")
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            self.storage.delete_project(project_id)
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", str(exc))
            return
        self.refresh()


class ScreenDialog(QDialog):
    def __init__(self, parent, current_width: int, current_height: int):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle("屏幕比例 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(800, 760)
        self.setMinimumSize(700, 560)
        self.chosen = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QWidget(self)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 20, 20, 12)
        title_box, _ = _title_block("选择屏幕比例", "先确定你的设计屏幕，再在里面布置模块。选一个常见比例，或在下面输入自定义尺寸。", header)
        hl.addWidget(title_box, 1)
        # 关闭只保留系统标题栏的叉，不在对话框内容里重复画第二个叉。
        outer.addWidget(header)

        scroll = QScrollArea(self)
        self._wheel_panel = scroll
        self._wheel_value_inputs = {}
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 4, 24, 20)
        layout.setSpacing(10)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        for i, preset in enumerate(C.SCREEN_PRESETS):
            button = self._preset_button(preset, content)
            button.setProperty("current", preset["width"] == current_width and preset["height"] == current_height)
            grid.addWidget(button, i // 2, i % 2)
        layout.addLayout(grid)

        custom_title = QLabel("自定义尺寸", content)
        custom_title.setObjectName("dialogSectionTitle")
        layout.addSpacing(6)
        layout.addWidget(custom_title)
        custom_row = QHBoxLayout()
        custom_row.setSpacing(8)
        self.width_input = QSpinBox(content)
        self.height_input = QSpinBox(content)
        for box, value, name in ((self.width_input, current_width, "宽度"), (self.height_input, current_height, "高度")):
            box.setRange(64, 8192)
            box.setValue(max(64, min(8192, int(value))))
            box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            box.setMinimumHeight(32)
            box.setToolTip(f"{name}（64–8192 px）")
            # 与右侧属性面板一致：悬停滚轮只滚对话框；明确点选这个尺寸框后，滚轮才调值。
            box.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            for target in (box, box.lineEdit()):
                if target is not None:
                    self._wheel_value_inputs[target] = box
                    target.installEventFilter(self)
        custom_row.addWidget(make_field("宽度（px）", self.width_input, content), 1)
        times = QLabel("×", content)
        times.setObjectName("mutedText")
        custom_row.addWidget(times, 0, Qt.AlignmentFlag.AlignBottom)
        custom_row.addWidget(make_field("高度（px）", self.height_input, content), 1)
        apply_btn = QPushButton("应用自定义尺寸", content)
        apply_btn.setObjectName("primaryButton")
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.clicked.connect(self._apply_custom)
        custom_row.addWidget(apply_btn, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(custom_row)

        note = QLabel("换比例不会弄乱你的布局：\n· 相同比例换分辨率（如 960×540 → 1920×1080）：所有模块和字号一起等比缩放；\n· 换成不同比例：每个模块按自己的水平 / 垂直约束保持边距、居中或拉伸。", content)
        note.setObjectName("inputHint")
        note.setWordWrap(True)
        layout.addSpacing(4)
        layout.addWidget(note)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

    def eventFilter(self, watched, event):
        box = getattr(self, "_wheel_value_inputs", {}).get(watched)
        if event.type() == QEvent.Type.Wheel and box is not None:
            edit = box.lineEdit()
            if box.hasFocus() or (edit is not None and edit.hasFocus()):
                if watched is not box:
                    QApplication.sendEvent(box, event)
                    return True
                return super().eventFilter(watched, event)
            pixels, angle = event.pixelDelta(), event.angleDelta()
            if pixels.y() or pixels.x():
                delta = float(pixels.y() or pixels.x())
            elif angle.y() or angle.x():
                lines = max(1, QApplication.wheelScrollLines())
                delta = (angle.y() or angle.x()) / 120.0 * lines * 20
            else:
                delta = 0.0
            bar = self._wheel_panel.verticalScrollBar()
            if delta:
                bar.setValue(bar.value() - round(delta))
            event.accept()
            return True
        return super().eventFilter(watched, event)

    @staticmethod
    def _ratio_glyph_size(width: int, height: int) -> tuple[int, int]:
        max_width, max_height = 96.0, 60.0
        scale = min(max_width / max(1, int(width)), max_height / max(1, int(height)))
        return max(30, int(round(int(width) * scale))), max(24, int(round(int(height) * scale)))

    def _ratio_glyph(self, preset: dict, parent: QWidget) -> QLabel:
        glyph = QLabel(preset["ratio"], parent)
        glyph.setObjectName("presetRatioGlyph")
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph.setToolTip(f'{preset["ratio"]} · {preset["width"]}×{preset["height"]}')
        glyph.setAccessibleName(f'比例示意框 {preset["ratio"]}')
        glyph.setFixedSize(*self._ratio_glyph_size(preset["width"], preset["height"]))
        return glyph

    def _preset_button(self, preset: dict, parent: QWidget) -> QPushButton:
        button = QPushButton(parent)
        button.setProperty("presetRatio", preset["ratio"])
        button.setObjectName("presetCard")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setMinimumHeight(76)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setToolTip(f'{preset["ratio"]} · {preset["width"]}×{preset["height"]} · {preset["desc"]}')
        layout = QHBoxLayout(button)
        layout.setContentsMargins(14, 8, 12, 8)
        layout.setSpacing(11)
        layout.addWidget(self._ratio_glyph(preset, button), 0, Qt.AlignmentFlag.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        title = QLabel(preset["label"], button)
        title.setObjectName("presetTitle")
        size = QLabel(f'{preset["width"]} × {preset["height"]} px', button)
        size.setObjectName("presetSize")
        desc = QLabel(preset["desc"], button)
        desc.setObjectName("presetDesc")
        texts.addWidget(title)
        texts.addWidget(size)
        texts.addWidget(desc)
        layout.addLayout(texts, 1)
        tag = QLabel(preset["tag"], button)
        tag.setObjectName("presetTag")
        layout.addWidget(tag, 0, Qt.AlignmentFlag.AlignTop)
        button.clicked.connect(lambda checked=False, p=preset: self._choose(p))
        return button

    def _choose(self, preset: dict) -> None:
        self.chosen = (preset["width"], preset["height"], f'{preset["ratio"]} · {preset["label"]}')
        self.accept()

    def _apply_custom(self) -> None:
        w, h = int(self.width_input.value()), int(self.height_input.value())
        self.chosen = (w, h, f"{C.ratio_label(w, h)} · 自定义画布")
        self.accept()


class AiHandoffDialog(QDialog):
    def __init__(self, parent, doc: dict, storage: Storage, *, selected_ids=None, compact: bool = True):
        super().__init__(parent)
        self.doc = doc
        self.storage = storage
        self._summary: str | None = None
        self._pretty_json_cache: str | None = None
        self._display_json_cache: str | None = None
        self._brief: str | None = None
        self._compact_cache: dict[tuple[str, ...] | None, str] = {}
        self._summary_loaded = False
        self._json_loaded = False
        # 只保留当前 doc 里真实存在的选区，并带上长页内嵌子节点；开窗后选区不会变化（模态）。
        valid = {node["id"] for node in doc.get("nodes", [])}
        if selected_ids and any(item in valid for item in selected_ids):
            self._selected_ids = [node["id"] for node in M._compact_scope(doc, list(selected_ids))[0]]
        else:
            self._selected_ids = []
        self.setObjectName("appDialog")
        self.setWindowTitle("AI 交接说明 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(960, 740)
        self.setMinimumSize(760, 540)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(11)
        header = QHBoxLayout()
        title_box, _ = _title_block("AI 交接说明", "默认只给编辑所需的精简信息，省 token；需要时再切完整版。首屏不生成完整 JSON。", self)
        header.addWidget(title_box, 1)
        outer.addLayout(header)

        # 两个独立开关：精简版减少字段/备注长度；仅选中把交接范围限制到选区（含内嵌子节点）。
        options = QWidget(self)
        options_row = QHBoxLayout(options)
        options_row.setContentsMargins(0, 0, 0, 0)
        options_row.setSpacing(7)
        self.compact_switch = ToggleSwitch(bool(compact), options)
        self.compact_switch.setAccessibleName("省 token 精简版")
        self.compact_switch.setToolTip("默认开。只输出差异字段（未列=默认）、短备注和简短约定，不生成完整 JSON；省 token，适合先让 AI 理解或做局部修改。")
        options_row.addWidget(self.compact_switch)
        options_title = QLabel("省 token 精简版（推荐）", options)
        options_row.addWidget(options_title)
        options_row.addSpacing(16)
        self.scope_switch = ToggleSwitch(bool(self._selected_ids), options)
        self.scope_switch.setEnabled(bool(self._selected_ids))
        self.scope_switch.setAccessibleName("仅交接选中节点")
        self.scope_switch.setToolTip("有选中节点时默认开。只交接选中的节点及其内嵌子节点；不改变画布选择，也不会删除或隐藏其它节点。")
        options_row.addWidget(self.scope_switch)
        scope_title = f"仅选中节点（已选 {len(self._selected_ids)} 个）" if self._selected_ids else "仅选中节点（先在画布选中）"
        self.scope_label = QLabel(scope_title, options)
        options_row.addWidget(self.scope_label)
        options_row.addStretch(1)
        self.mode_info = QLabel("", options)
        options_row.addWidget(self.mode_info)
        outer.addWidget(options)
        self.compact_switch.toggled.connect(self._on_delivery_mode_changed)
        self.scope_switch.toggled.connect(self._on_delivery_mode_changed)

        # 先显示窗口：说明摘要按需排版，JSON 页只在第一次切换时生成折叠了超长字符串的预览。
        # 自己的大背景图/透明图(dataURL)可能让完整JSON达数MB，不能开窗时同时塞进两个文本控件，
        # 也不能把数MB的单行base64直接交给文本编辑器排版（会很慢）。完整数据只在复制/导出时生成。
        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(False)
        self.brief_edit = QPlainTextEdit(self)
        self.brief_edit.setObjectName("codeView")
        self.brief_edit.setReadOnly(True)
        self.brief_edit.setUndoRedoEnabled(False)
        self.brief_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.brief_edit.setPlaceholderText("正在准备交接说明摘要…")
        self.json_page = QWidget(self)
        json_layout = QVBoxLayout(self.json_page)
        json_layout.setContentsMargins(10, 10, 10, 10)
        json_layout.setSpacing(8)
        self.json_notice = QLabel("这里预览的是完整工程 JSON（仅折叠超长字符串方便阅读），不受上方精简/选中范围影响。完整版复制与导出仍使用完整数据、未删改，可直接导入或交给 AI。", self.json_page)
        self.json_notice.setObjectName("aiNotice")
        self.json_notice.setWordWrap(True)
        json_layout.addWidget(self.json_notice)
        self.json_edit = QPlainTextEdit(self.json_page)
        self.json_edit.setObjectName("codeView")
        self.json_edit.setReadOnly(True)
        self.json_edit.setUndoRedoEnabled(False)
        self.json_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        json_layout.addWidget(self.json_edit, 1)
        self.tabs.addTab(self.brief_edit, "AI 说明（精简推荐）")
        self.tabs.addTab(self.json_page, "布局 JSON（完整工程预览）")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs, 1)

        # 第一排：推荐的精简交接，默认遵守范围开关；第二排才是完整 Markdown/JSON。
        row = QHBoxLayout()
        row.setSpacing(8)
        self.copy_compact_btn = QPushButton("复制精简交接（省 token）", self)
        self.copy_compact_btn.setObjectName("primaryButton")
        self.copy_compact_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_compact_btn.clicked.connect(self._copy_compact)
        row.addWidget(self.copy_compact_btn)
        self.export_compact_btn = QPushButton("导出精简 .md", self)
        self.export_compact_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_compact_btn.clicked.connect(self._export_compact_md)
        row.addWidget(self.export_compact_btn)
        row.addStretch(1)
        compact_tip = QLabel("未出现字段=默认值；不输出完整 JSON", self)
        row.addWidget(compact_tip)
        outer.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.copy_brief_btn = QPushButton("复制完整说明（含 JSON）", self)
        self.copy_brief_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_brief_btn.clicked.connect(self._copy_brief)
        row2.addWidget(self.copy_brief_btn)
        self.copy_json_btn = QPushButton("只复制完整 JSON", self)
        self.copy_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_json_btn.clicked.connect(self._copy_json)
        row2.addWidget(self.copy_json_btn)
        self.export_btn = QPushButton("导出完整 .md", self)
        self.export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_btn.clicked.connect(self._export_md)
        row2.addWidget(self.export_btn)
        row2.addStretch(1)
        close_btn = QPushButton("关闭", self)
        close_btn.clicked.connect(self.reject)
        row2.addWidget(close_btn)
        outer.addLayout(row2)
        QTimer.singleShot(0, self._ensure_summary_loaded)

    @property
    def summary(self) -> str:
        """开窗首屏使用的轻量说明，不含可能很大的完整布局 JSON。"""
        if self._summary is None:
            self._summary = M.build_ai_brief(self.doc, include_json=False)
        return self._summary

    @property
    def selected_only(self) -> bool:
        return bool(self._selected_ids) and self.scope_switch.isChecked()

    @property
    def compact_enabled(self) -> bool:
        return self.compact_switch.isChecked()

    @property
    def compact_text(self) -> str:
        """当前范围的省 token 交接；同一范围只生成一次。"""
        ids = tuple(self._selected_ids) if self.selected_only else None
        if ids not in self._compact_cache:
            self._compact_cache[ids] = M.build_ai_compact(self.doc, selected_ids=list(ids) if ids is not None else None)
        return self._compact_cache[ids]

    @property
    def preview_text(self) -> str:
        return self.compact_text if self.compact_enabled else self.summary

    @property
    def pretty_json(self) -> str:
        """完整且已缩进的 JSON；在需要时只生成一次。"""
        if self._pretty_json_cache is None:
            self._pretty_json_cache = json.dumps(self.doc, ensure_ascii=False, indent=2)
        return self._pretty_json_cache

    @property
    def display_json(self) -> str:
        """JSON 页的只读预览：折叠超长字符串(尤其是自己的图片dataURL)以免排版卡顿。

        这只影响屏幕上的预览；复制与导出始终通过 pretty_json / brief 获取未删改的完整数据。
        """
        if self._display_json_cache is None:
            def fold(value):
                if isinstance(value, str) and len(value) > 4096:
                    return value[:96] + f"…（预览已折叠 {len(value):,} 字符；复制/导出仍是完整数据）"
                if isinstance(value, dict):
                    return {key: fold(item) for key, item in value.items()}
                if isinstance(value, list):
                    return [fold(item) for item in value]
                return value

            self._display_json_cache = json.dumps(fold(self.doc), ensure_ascii=False, indent=2)
        return self._display_json_cache

    @property
    def brief(self) -> str:
        """复制/导出用的完整 Markdown；复用 pretty_json，避免再次序列化同一份内嵌图片。"""
        if self._brief is None:
            self._brief = M.build_ai_brief(self.doc, pretty_json=self.pretty_json)
        return self._brief

    def _update_mode_labels(self, text: str) -> None:
        self.tabs.setTabText(0, "AI 说明（精简 · 省 token）" if self.compact_enabled else "AI 说明（完整摘要）")
        scope = "仅选中" if self.selected_only else "整个工程"
        mode = "精简版" if self.compact_enabled else "完整摘要"
        self.mode_info.setText(f"{mode} · {scope} · {len(text):,} 字符")
        self.mode_info.setToolTip("完整摘要只是开窗预览；点下方「复制完整说明（含 JSON）」才会附加完整工程 JSON。")
        self.copy_compact_btn.setToolTip("复制精简 Markdown；当前范围：" + ("仅选中节点及内嵌子节点（含可编辑差异字段）" if self.selected_only else "全工程定位索引（不含样式/属性）"))

    def _ensure_summary_loaded(self) -> None:
        if self._summary_loaded:
            return
        self._summary_loaded = True
        text = self.preview_text
        self.brief_edit.setPlainText(text)
        self._update_mode_labels(text)

    def _on_delivery_mode_changed(self, *_args) -> None:
        if not self._summary_loaded:
            return
        text = self.preview_text
        self.brief_edit.setPlainText(text)
        self._update_mode_labels(text)

    def _ensure_json_loaded(self) -> None:
        if self._json_loaded:
            return
        self._json_loaded = True
        self.json_edit.setPlainText(self.display_json)

    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.json_page:
            self._ensure_json_loaded()
        elif self.tabs.widget(index) is self.brief_edit:
            self._ensure_summary_loaded()

    def _copy_compact(self) -> None:
        QApplication.clipboard().setText(self.compact_text)
        self.copy_compact_btn.setText("已复制精简交接 ✓")
        QTimer.singleShot(1800, lambda: self.copy_compact_btn.setText("复制精简交接（省 token）"))

    def _export_compact_md(self) -> None:
        default_path = self.storage.default_export_file(self.doc["meta"]["name"], "-AI精简交接.md")
        path, _ = QFileDialog.getSaveFileName(self, "导出精简 AI 交接", default_path, "Markdown 文件 (*.md);;所有文件 (*.*)")
        if not path:
            return
        if not path.lower().endswith(".md"):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.compact_text)
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", f"无法写入文件：\n{exc}")
            return
        QMessageBox.information(self, "导出成功", f"精简交接已导出到：\n{path}")

    def _copy_brief(self) -> None:
        QApplication.clipboard().setText(self.brief)
        self.copy_brief_btn.setText("已复制到剪贴板 ✓")
        QTimer.singleShot(1800, lambda: self.copy_brief_btn.setText("复制完整说明（含 JSON）"))

    def _copy_json(self) -> None:
        QApplication.clipboard().setText(self.pretty_json)
        QMessageBox.information(self, "已复制", "布局 JSON 已复制到剪贴板。")

    def _export_md(self) -> None:
        default_path = self.storage.default_export_file(self.doc["meta"]["name"], "-AI交接.md")
        path, _ = QFileDialog.getSaveFileName(self, "导出 AI 交接说明", default_path, "Markdown 文件 (*.md);;所有文件 (*.*)")
        if not path:
            return
        if not path.lower().endswith(".md"):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(self.brief)
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", f"无法写入文件：\n{exc}")
            return
        QMessageBox.information(self, "导出成功", f"交接说明已导出到：\n{path}")


class _UpdateTask(QObject):
    """把网络/文件操作放到守护线程，结果通过 Qt 队列信号回到界面线程。"""
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progress = Signal(int, int)

    def __init__(self, work, parent=None):
        super().__init__(parent)
        self.work = work
        self.cancel_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="buzhi-update", daemon=True)
        self.thread.start()

    def is_running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    def _emit_progress(self, received, total) -> None:
        self.progress.emit(int(received), int(total))

    def _run(self) -> None:
        try:
            result = self.work(self._emit_progress, self.cancel_event)
        except U.UpdateCancelled:
            self.cancelled.emit()
        except Exception as exc:
            try:
                self.failed.emit(str(exc) or exc.__class__.__name__)
            except RuntimeError:
                pass
        else:
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.succeeded.emit(result)


class SettingsDialog(QDialog):
    """软件级总设置：这些偏好属于整个布置工坊，不是任一模块或当前工程的属性。"""
    ROWS = [
        ("show_grid", "显示参考网格", "画布上显示像素/对齐参考网格；只影响编辑时的视觉辅助，不会画进导出的 PNG/SVG。"),
        ("snap", "拖动时启用吸附", "拖动或缩放模块时自动贴对象边、中线、画布边缘或网格。也可在画布工具栏临时切换；需要精细拖动时按住 Ctrl 临时关闭。"),
        ("autosave", "自动保存草稿", "停止编辑约 1 秒后，把尚未入库的修改写成恢复草稿。关闭后请及时用「保存工程」；正常关闭窗口时仍会保留一份恢复副本，避免误丢工作。手动 Ctrl+S 与工程备份始终不受此开关影响。"),
    ]

    def __init__(self, settings: dict | None = None, parent=None, *, checker=None, downloader=None,
                 installer=None, can_self_update=None, quit_callback=None, data_dir=None,
                 uninstaller_finder=None, uninstaller_launcher=None, uninstall_confirm=None):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle("软件总设置 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(700, 720)
        self.setMinimumSize(600, 660)
        values = {"show_grid": False, "snap": True, "autosave": True}
        values.update(settings or {})
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(10)
        top = QHBoxLayout()
        title_box, _ = _title_block("软件总设置", "整个布置工坊的全局偏好：网格、吸附、自动草稿与版本更新。不属于某个按钮或某份布局的样式。", self)
        top.addWidget(title_box, 1)
        outer.addLayout(top)

        section = QLabel("编辑体验", self)
        section.setObjectName("dialogSectionTitle")
        outer.addWidget(section)
        self.switches: dict[str, ToggleSwitch] = {}
        for key, title, desc in self.ROWS:
            row = QFrame(self)
            row.setObjectName("settingsRow")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(14, 9, 14, 9)
            row_layout.setSpacing(16)
            texts = QVBoxLayout()
            texts.setSpacing(3)
            name = QLabel(title, row)
            name.setObjectName("settingsRowTitle")
            detail = QLabel(desc, row)
            detail.setObjectName("settingsRowDesc")
            detail.setWordWrap(True)
            texts.addWidget(name)
            texts.addWidget(detail)
            row_layout.addLayout(texts, 1)
            switch = ToggleSwitch(bool(values.get(key, True)), row)
            switch.setAccessibleName("总设置开关：" + title)
            switch.setToolTip(desc)
            row_layout.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
            self.switches[key] = switch
            outer.addWidget(row)

        # ---------- 版本更新（点击检查时才联网；源码运行只打开发布页） ----------
        self._checker = checker or (lambda: U.check_for_updates(APP_VERSION))
        self._downloader = downloader or U.download_update
        self._installer = installer or U.launch_update_installer
        self._can_self_update = U.can_self_update() if can_self_update is None else bool(can_self_update)
        self._quit_callback = quit_callback or (lambda: QApplication.instance().quit() if QApplication.instance() else None)
        if data_dir is None:
            storage = getattr(parent, "storage", None)
            data_dir = getattr(storage, "data_dir", None) or (Path(__file__).resolve().parent.parent / "用户数据")
        self._update_data_dir = Path(data_dir)
        self._uninstaller_finder = uninstaller_finder or UN.find_uninstaller
        self._uninstaller_launcher = uninstaller_launcher or UN.launch_uninstaller
        self._uninstall_confirm = uninstall_confirm
        self._uninstalling = False
        try:
            self._uninstaller_path = self._uninstaller_finder()
        except Exception:
            self._uninstaller_path = None
        self._available_update: dict | None = None
        self._check_task: _UpdateTask | None = None
        self._download_task: _UpdateTask | None = None
        self._downloading = False
        self._restarting = False
        self._active_update_dir: Path | None = None

        update_title = QLabel("版本更新", self)
        update_title.setObjectName("dialogSectionTitle")
        outer.addWidget(update_title)
        update_card = QFrame(self)
        update_card.setObjectName("settingsRow")
        update_layout = QVBoxLayout(update_card)
        update_layout.setContentsMargins(14, 10, 14, 10)
        update_layout.setSpacing(7)
        update_head = QHBoxLayout()
        update_head.setSpacing(14)
        update_texts = QVBoxLayout()
        update_texts.setSpacing(3)
        self.update_title_label = QLabel(f"布置工坊 v{APP_VERSION}", update_card)
        self.update_title_label.setObjectName("settingsRowTitle")
        update_desc = QLabel("检查 GitHub Releases 上的最新版本。发现新版后点一次「立即更新」：自动下载到软件自己的更新缓存、核对 SHA-256、直接静默安装并重启到新版，不用选保存位置，也不进入安装向导。更新前会先保存工程和草稿。", update_card)
        update_desc.setObjectName("settingsRowDesc")
        update_desc.setWordWrap(True)
        update_texts.addWidget(self.update_title_label)
        update_texts.addWidget(update_desc)
        update_head.addLayout(update_texts, 1)
        self.check_update_button = QPushButton("检查版本更新", update_card)
        self.check_update_button.setObjectName("primaryButton")
        self.check_update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_update_button.setToolTip("只在点击时访问 GitHub Releases，不会在后台自动检查或上传工程。")
        self.check_update_button.clicked.connect(self.start_update_check)
        update_head.addWidget(self.check_update_button, 0, Qt.AlignmentFlag.AlignVCenter)
        update_layout.addLayout(update_head)

        self.update_status = QLabel(f"当前版本 v{APP_VERSION}。点击「检查版本更新」查看是否有新版本。", update_card)
        self.update_status.setObjectName("settingsRowDesc")
        self.update_status.setWordWrap(True)
        self.update_status.setTextFormat(Qt.TextFormat.PlainText)
        update_layout.addWidget(self.update_status)
        self.update_notes = QLabel("", update_card)
        self.update_notes.setWordWrap(True)
        self.update_notes.setTextFormat(Qt.TextFormat.PlainText)
        self.update_notes.setStyleSheet("color:#b8cdca; background-color:#0d171f; border:1px solid #223a46; border-radius:6px; padding:7px 9px;")
        self.update_notes.hide()
        update_layout.addWidget(self.update_notes)
        self.update_progress = QProgressBar(update_card)
        self.update_progress.setObjectName("updateProgress")
        self.update_progress.setFixedHeight(9)
        self.update_progress.setTextVisible(False)
        self.update_progress.setRange(0, 100)
        self.update_progress.setValue(0)
        self.update_progress.hide()
        update_layout.addWidget(self.update_progress)
        update_actions = QHBoxLayout()
        update_actions.addStretch(1)
        self.open_release_button = QPushButton("打开发布页", update_card)
        self.open_release_button.setObjectName("subtleButton")
        self.open_release_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_release_button.clicked.connect(self.open_release_page)
        self.open_release_button.hide()
        update_actions.addWidget(self.open_release_button)
        self.install_update_button = QPushButton("立即更新", update_card)
        self.install_update_button.setObjectName("primaryButton")
        self.install_update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_update_button.clicked.connect(self.install_available_update)
        self.install_update_button.hide()
        update_actions.addWidget(self.install_update_button)
        update_layout.addLayout(update_actions)
        outer.addWidget(update_card)

        note = QLabel("这些设置保存在用户数据/设置.json，下次启动继续生效。软件版本 " + APP_VERSION + " · 打开总设置：Ctrl+,（逗号）或顶栏齿轮「设置」。\n提示：工具栏的网格/吸附按钮是快速切换；要连同自动草稿一起保存偏好，请用这个总设置。", self)
        note.setObjectName("aiNotice")
        note.setWordWrap(True)
        outer.addWidget(note)
        outer.addStretch(1)

        footer = QHBoxLayout()
        self.reset_button = QPushButton("恢复默认", self)
        self.reset_button.setObjectName("subtleButton")
        self.reset_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_button.setToolTip("把三项偏好恢复为默认（显示网格、启用吸附、自动保存草稿），再点「保存设置」生效。")
        self.reset_button.clicked.connect(self.reset_defaults)
        footer.addWidget(self.reset_button)
        self.uninstall_button = QPushButton("卸载布置工坊", self)
        self.uninstall_button.setObjectName("dangerButton")
        self.uninstall_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.uninstall_button.setToolTip("彻底卸载已安装的布置工坊：关闭软件并移除程序、快捷方式，连同用户数据文件夹里的工程、模板、备份、导出和设置一并永久删除，不保留残留。")
        self.uninstall_button.clicked.connect(self.uninstall_software)
        self.uninstall_button.setVisible(self._uninstaller_path is not None and Path(self._uninstaller_path).is_file())
        footer.addWidget(self.uninstall_button)
        footer.addStretch(1)
        self.cancel_button = QPushButton("取消", self)
        self.cancel_button.setObjectName("subtleButton")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.ok_button = QPushButton("保存设置", self)
        self.ok_button.setObjectName("primaryButton")
        self.ok_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ok_button.clicked.connect(self.accept)
        footer.addWidget(self.ok_button)
        outer.addLayout(footer)

    def values(self) -> dict:
        return {key: switch.isChecked() for key, switch in self.switches.items()}

    def reset_defaults(self) -> None:
        for key, switch in self.switches.items():
            switch.setChecked(key != "show_grid")

    # ------------------------------------------------------------------ 版本更新
    def _set_update_status(self, text: str, tone: str = "muted") -> None:
        colors = {"muted": "#8ea3aa", "found": "#9aefd2", "error": "#ffb08a", "busy": "#d7e5e3"}
        self.update_status.setText(text)
        self.update_status.setStyleSheet("color:" + colors.get(tone, colors["muted"]) + ";")

    def _reset_update_actions(self) -> None:
        self.update_progress.hide()
        self.open_release_button.hide()
        self.install_update_button.hide()
        self.install_update_button.setEnabled(True)
        self.update_notes.hide()
        self.update_notes.clear()

    def start_update_check(self) -> None:
        """设置里的「检查版本更新」：手动查询 GitHub 最新 Release。"""
        if self._check_task is not None and self._check_task.is_running():
            return
        self._available_update = None
        self._reset_update_actions()
        self.uninstall_button.setEnabled(False)
        self.check_update_button.setEnabled(False)
        self.check_update_button.setText("正在检查…")
        self._set_update_status("正在连接 GitHub 检查最新版本…", "busy")
        task = _UpdateTask(lambda _progress, _cancel: self._checker())
        task.succeeded.connect(self._on_check_result)
        task.failed.connect(self._on_check_failed)
        self._check_task = task
        try:
            task.start()
        except Exception as exc:
            self._on_check_failed(str(exc))

    def _finish_check_ui(self) -> None:
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText("重新检查")
        if not self._downloading and not self._uninstalling:
            self.uninstall_button.setEnabled(True)

    def _on_check_result(self, result) -> None:
        self._finish_check_ui()
        if not isinstance(result, dict) or not result.get("ok"):
            message = str(result.get("error") if isinstance(result, dict) else "") or "请稍后再试。"
            self._set_update_status("检查失败：" + message, "error")
            return
        current = str(result.get("current") or APP_VERSION)
        latest = str(result.get("latest") or current)
        self.update_title_label.setText(f"布置工坊 v{APP_VERSION}")
        if not result.get("has_update"):
            self._available_update = None
            if U.compare_versions(latest, current) < 0:
                # 本地预览版/已安装的新版可能领先于 GitHub 上最新正式 Release；
                # 此时不能把较旧的线上版本说成“已是最新版本”。
                self._set_update_status(f"线上最新正式版 v{latest} 低于当前 v{current}（当前版本更新，无需更新）。", "found")
            else:
                self._set_update_status(f"已是最新版本 v{latest}（当前 v{current}）。", "found")
            return
        self._available_update = result
        self._set_update_status(f"发现新版本 v{latest}（当前 v{current}）。点「立即更新」自动下载、校验并安装，无需选择保存位置。", "found")
        notes = str(result.get("notes") or "").strip()
        if notes:
            # 只显示纯文本：不把 Release 描述里的 HTML/Markdown 当代码执行或露出标记。
            self.update_notes.setText(_plain_release_notes(notes))
            self.update_notes.show()
        self.open_release_button.show()
        if self._can_self_update:
            self.install_update_button.setText("立即更新")
        else:
            self.install_update_button.setText("打开发布页下载新版")
        self.install_update_button.setEnabled(True)
        self.install_update_button.show()

    def _on_check_failed(self, message: str) -> None:
        self._finish_check_ui()
        self._set_update_status("检查失败：" + (message or "请稍后再试。"), "error")

    def open_release_page(self) -> bool:
        page = str((self._available_update or {}).get("page") or U.RELEASES_PAGE_URL)
        if not page.startswith("https://github.com/"):
            page = U.RELEASES_PAGE_URL
        return bool(QDesktopServices.openUrl(QUrl(page)))

    def install_available_update(self) -> None:
        if self._available_update is None or self._downloading:
            return
        if not self._can_self_update:
            self.open_release_page()
            return
        self.start_update_install()

    def start_update_install(self) -> None:
        release = self._available_update
        if release is None or self._downloading:
            return
        update_dir = self._update_data_dir / U.UPDATE_DIR_NAME
        try:
            # 清理其它残留，但保留当前版本已经校验的成品，重试时可直接复用。
            U.cleanup_update_files(self._update_data_dir, keep=U.update_file_path(release, update_dir))
        except OSError:
            pass
        self._active_update_dir = update_dir
        self._downloading = True
        self._restarting = False
        self.check_update_button.setEnabled(False)
        self.open_release_button.setEnabled(False)
        self.install_update_button.setEnabled(False)
        self.install_update_button.setText("正在更新…")
        self.uninstall_button.setEnabled(False)
        self.ok_button.setEnabled(False)
        self.update_progress.setRange(0, 0)
        self.update_progress.setValue(0)
        self.update_progress.show()
        self._set_update_status("正在自动下载并校验 SHA-256… 完成后会直接安装并重启，无需任何操作。", "busy")
        task = _UpdateTask(lambda progress, cancel: self._downloader(
            release, update_dir, progress=progress, cancel=cancel))
        task.progress.connect(self._on_download_progress)
        task.succeeded.connect(self._on_download_done)
        task.failed.connect(self._on_download_failed)
        task.cancelled.connect(self._on_download_cancelled)
        self._download_task = task
        try:
            task.start()
        except Exception as exc:
            self._on_download_failed(str(exc))

    def _on_download_progress(self, received: int, total: int) -> None:
        if not self._downloading:
            return
        if total > 0:
            percent = max(0, min(100, int(received * 100 / total)))
            self.update_progress.setRange(0, 100)
            self.update_progress.setValue(percent)
            if received >= total:
                self._set_update_status("下载完成，正在校验并保存更新程序；如被安全扫描短暂占用会自动重试…", "busy")
            else:
                self._set_update_status(f"正在下载更新… {percent}%", "busy")
        else:
            self.update_progress.setRange(0, 0)
            self._set_update_status("正在下载更新…", "busy")

    def _restore_after_download(self) -> None:
        self._downloading = False
        self.update_progress.hide()
        self.check_update_button.setEnabled(True)
        self.check_update_button.setText("重新检查")
        self.open_release_button.setEnabled(True)
        self.uninstall_button.setEnabled(True)
        self.ok_button.setEnabled(True)
        if self._available_update is not None:
            self.install_update_button.setText("立即更新")
            self.install_update_button.setEnabled(True)
            self.install_update_button.show()

    def _on_download_failed(self, message: str) -> None:
        self._restore_after_download()
        self._set_update_status("更新失败：" + (message or "请稍后再试。"), "error")

    def _on_download_cancelled(self) -> None:
        self._restore_after_download()
        self._set_update_status("已取消下载，旧版本未改动。", "muted")

    def _on_download_done(self, downloaded_path) -> None:
        if not self._downloading:
            return
        self._downloading = False
        self.update_progress.setRange(0, 100)
        self.update_progress.setValue(100)
        self._set_update_status("下载与校验完成，正在直接安装更新，马上自动重启到新版…", "found")
        # 重启前先让主窗口把未入库草稿/已关联工程落盘，避免更新吞掉未保存内容。
        window = self.parentWidget()
        prepare = getattr(window, "prepare_for_update", None)
        if callable(prepare):
            try:
                prepared = bool(prepare())
            except Exception:
                prepared = False
            if not prepared:
                self._restore_after_download()
                self._set_update_status("当前工程未能保存，已取消安装更新；旧版本未改动。", "error")
                return
        try:
            self._installer(downloaded_path)
        except Exception as exc:
            self._restore_after_download()
            self._set_update_status("无法启动更新：" + str(exc), "error")
            return
        self._restarting = True
        self._set_update_status("已开始直接安装更新，程序会自动重启到新版。", "found")
        try:
            if window is not None and hasattr(window, "close"):
                window.close()
        finally:
            self._quit_callback()

    def uninstall_software(self) -> None:
        if self._downloading or self._uninstalling or self._uninstaller_path is None:
            return
        if self._uninstall_confirm is not None:
            confirmed = bool(self._uninstall_confirm())
        else:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("卸载布置工坊")
            box.setText(
                "确定要彻底卸载布置工坊吗？\n\n"
                "• 软件会先关闭，再移除程序文件、卸载信息和开始菜单/桌面快捷方式。\n"
                "• 用户数据文件夹里的工程、模板、备份、导出、设置、更新缓存也会一并永久删除，无法恢复：\n"
                + str(self._update_data_dir)
                + "\n\n如需保留作品，请先取消并手动备份。")
            remove_button = box.addButton("彻底卸载并删除全部数据", QMessageBox.ButtonRole.DestructiveRole)
            cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(cancel_button)
            box.setEscapeButton(cancel_button)
            box.exec()
            confirmed = box.clickedButton() is remove_button
        if not confirmed:
            return
        window = self.parentWidget()
        prepare = getattr(window, "prepare_for_update", None)
        if callable(prepare):
            try:
                prepared = bool(prepare())
            except Exception:
                prepared = False
            if not prepared:
                QMessageBox.warning(self, "未能卸载", "当前工程或草稿没能保存，已取消卸载，软件与数据均未改动。")
                return
        try:
            self._uninstaller_launcher(self._uninstaller_path)
        except Exception as exc:
            QMessageBox.warning(self, "无法启动卸载", str(exc))
            return
        self._uninstalling = True
        self._set_update_status("卸载程序已启动，软件将关闭；程序与用户数据将一并彻底删除。", "found")
        try:
            if window is not None and hasattr(window, "close"):
                window.close()
        finally:
            self._quit_callback()

    def accept(self) -> None:
        # 下载中不关闭设置，避免后台线程完成安装时用户还不知道。取消键仍可终止下载。
        if self._downloading or self._uninstalling:
            return
        super().accept()

    def reject(self) -> None:
        if self._downloading and self._download_task is not None:
            self._download_task.cancel_event.set()
        super().reject()


class ShortcutsDialog(QDialog):
    ROWS = [
        ("拖动 / 缩放模块", "直接拖动模块；拖动四周的方形手柄改变宽高"),
        ("旋转模块", "把鼠标移到四个角外、沿着该角对角线向外约 4–22px 的窄条旋转区（不要贴着边缘线走），环形箭头出现后拖动即可旋转；按住 Shift 吸附到 15° 的整数倍。角上的小方块仍负责缩放，也可在右侧输入精确角度"),
        ("多选", "Shift + 点击；或在画布空白处拖出选框，每个所选模块自己的边缘会明暗流动"),
        ("Alt 保留框（完整框入）", "按住 Alt + 鼠标左键从画布任意位置拖动（可盖在模块上）拉出保留框；松开后框仍显示，边和四角共有 8 个手柄，拖动即可调整框大小并实时重选。只有完整落在框内的顶层可见模块才选中，碰到边框、部分越界、隐藏都不选；组合必须所有成员都完整入框，否则整组不选。框外的普通点击可退出框但保留当前选区，Esc 同时清空；移动、改属性或撤销等文档编辑也会收起框。不带 Alt 的普通临时框选保持原行为。"),
        ("组合 / 取消组合", "选中同层级的多个模块后 Ctrl + G 组合为整体（如按钮背景 + 图标 + 文字），整组只画一个外接大框；Ctrl + Shift + G 取消组合。点任一成员会整组选中、移动、复制和删除，也可在右键或右侧属性栏操作。左侧「图层」页顶部列出所有组合，成员行带青色「组」标记。"),
        ("组内成员单独编辑（不拆组）", "选中整组后，右侧「单独编辑组内成员（保留组合）」列出每个成员，点一个即可；也可以画布双击成员、右键选「单独编辑此成员（保留组合）」，或图层面板双击带「组」徽章的行。进入后右侧标题为「单独编辑 / 组内成员」，文字、颜色、样式、尺寸、位置、旋转、拖动、方向键微调只改这个成员，其它成员和 groupId 不变。Esc 或「完成单独编辑 · 返回整组」恢复整组。复制/删除/层级/显隐/锁定/存模板/取消组合等整组操作仍按整组执行，并自动退出单独编辑；撤销/重做回到整组。移入长页在单独编辑时不可用，先返回整组再操作。"),
        ("搜索图层 / 快速定位", "Ctrl+F 切到左侧「图层」页并聚焦顶部搜索框；按模块名称、类型（文本/按钮/shape 等）、组 ID 或父长页名过滤，多个词用空格分隔且需同时满足。结果有「找到 N / 总数」计数，无匹配有提示，清空搜索恢复全部。画布选中模块时，图层会自动滚到其所在行；被搜索隐藏时会自动清空搜索以显示它。"),
        ("移入长页", "选中画布顶层的普通模块或完整组合，在画布右键 →「移入长页（嵌入正文）」→ 选目标长页；组合或多选时右侧属性栏也有「移入长页…」。整组会保持相对位置进入长页当前可见正文。长页本身不能再嵌套，已内嵌的成员不能重复移入。"),
        ("精确微调", "方向键移动 1 px；Shift + 方向键移动 10 px"),
        ("临时关闭吸附", "拖动时按住 Ctrl"),
        ("平移画布", "空格 + 拖动；或按住鼠标中键拖动"),
        ("缩放画布", "直接滚动滚轮（无需 Ctrl），以鼠标位置为中心；或 Ctrl + = / Ctrl + -"),
        ("滚动属性面板 / 滚轮调值", "鼠标放在右侧属性上直接滚轮即可滚动面板。滑杆、数字框、下拉框未点选时只滚面板；先点一下对应属性让它获得焦点，再在该控件上滚轮即可调值（滑杆改数值、数字框加减、下拉框切换选项）。"),
        ("适应窗口", "Ctrl + 0，或点工具栏的「适应」"),
        ("撤销 / 重做", "Ctrl + Z / Ctrl + Y（或 Ctrl + Shift + Z）；顶部有文字按钮和动作提示，一次拖动/一段输入只算一步"),
        ("复制 / 粘贴 / 直接复制", "Ctrl + C / Ctrl + V / Ctrl + D"),
        ("删除选中模块", "Delete 或 Backspace（可立即 Ctrl + Z 撤销）"),
        ("全选", "Ctrl + A"),
        ("上移 / 下移一层", "Ctrl + ] / Ctrl + ["),
        ("保存工程", "Ctrl + S"),
        ("打开软件总设置", "Ctrl + ,（逗号），或点右上角齿轮「设置」"),
        ("自定义背景 / 自己的图片", "画布工具栏「自定义背景」选本地图片→整张画布背景（PNG/JPG/WebP/BMP/GIF首帧≤6MB）；右下可调填满裁切/完整显示/拉伸与不透明度。「导入图片」或拖入→独立前景层；选中已导入图片后右侧可点「设为画布背景」移到所有模块后方，可撤销。"),
        ("拖入图片文件", "把 PNG / JPG / WebP / BMP / GIF 文件拖到画布或窗口任意位置；新图片层默认透明底，保留透明/半透明"),
        ("拖入模块 / 模板", "在左侧「模块」「模板」按住卡片拖到画布上的位置；单击/点插入仍然放到画布中央"),
        ("取消选择 / 退出预览", "Esc"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle("操作提示 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(760, 680)
        self.setMinimumSize(640, 520)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(12)
        top = QHBoxLayout()
        title_box, _ = _title_block("快捷键与操作提示", "记住几个最常用的就够了：拖动摆放、Shift 多选、Ctrl+Z 撤销。", self)
        top.addWidget(title_box, 1)
        outer.addLayout(top)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(8)
        for keys, action in self.ROWS:
            row = QHBoxLayout()
            row.setSpacing(14)
            key_label = QLabel(keys, content)
            key_label.setObjectName("shortcutKey")
            key_label.setFixedWidth(190)
            key_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            key_label.setWordWrap(True)
            act_label = QLabel(action, content)
            act_label.setObjectName("shortcutAction")
            act_label.setWordWrap(True)
            row.addWidget(key_label, 0, Qt.AlignmentFlag.AlignTop)
            row.addWidget(act_label, 1)
            layout.addLayout(row)
        layout.addSpacing(4)
        tip = QLabel("小提示：双击画布上的一个普通模块，会直接选中它并跳到右侧第一个文字输入框，改文案很快；双击组合里的成员会进入「单独编辑」，只改它而不拆组，Esc 返回整组。\n在属性栏里打字时也直接按 Ctrl+Z：一次撤回整段属性编辑并把焦点交回画布，不必先点画布或反复撤字。每次拖动或一段连续输入只算一步；顶部「撤销 / 重做」按钮的悬停提示会显示将要撤销或重做的动作。", content)
        tip.setObjectName("aiNotice")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        ok = QPushButton("知道了", self)
        ok.setObjectName("primaryButton")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self.accept)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(ok)
        outer.addLayout(footer)
