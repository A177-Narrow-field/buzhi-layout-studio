# -*- coding: utf-8 -*-
"""原生 Qt 对话框：示例库、工程库、屏幕比例、AI 交接、快捷键帮助。"""
from __future__ import annotations

import json
from datetime import datetime

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea,
                               QSizePolicy, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import catalog as C
from . import icons
from . import model as M
from . import theme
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

    def _preset_button(self, preset: dict, parent: QWidget) -> QPushButton:
        button = QPushButton(parent)
        button.setObjectName("presetCard")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setMinimumHeight(76)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setToolTip(f'{preset["ratio"]} · {preset["width"]}×{preset["height"]} · {preset["desc"]}')
        layout = QHBoxLayout(button)
        layout.setContentsMargins(14, 9, 12, 9)
        layout.setSpacing(11)
        ratio = QLabel(preset["ratio"], button)
        ratio.setObjectName("presetRatio")
        ratio.setFixedWidth(74)
        layout.addWidget(ratio)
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
    def __init__(self, parent, doc: dict, storage: Storage):
        super().__init__(parent)
        self.doc = doc
        self.storage = storage
        self._summary: str | None = None
        self._pretty_json_cache: str | None = None
        self._display_json_cache: str | None = None
        self._brief: str | None = None
        self._summary_loaded = False
        self._json_loaded = False
        self.setObjectName("appDialog")
        self.setWindowTitle("AI 交接说明 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(920, 720)
        self.setMinimumSize(720, 520)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(11)
        header = QHBoxLayout()
        title_box, _ = _title_block("AI 交接说明", "把结构化布局交给 AI：它能看到每个模块的用途、位置、约束、颜色、文字和交互说明。", self)
        header.addWidget(title_box, 1)
        outer.addLayout(header)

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
        self.json_notice = QLabel("预览已折叠超长文本和内嵌图片数据，阅读更顺滑；「只复制 JSON」「复制 AI 说明」及「导出 .md」仍使用完整数据，可直接导入或交给 AI。", self.json_page)
        self.json_notice.setObjectName("aiNotice")
        self.json_notice.setWordWrap(True)
        json_layout.addWidget(self.json_notice)
        self.json_edit = QPlainTextEdit(self.json_page)
        self.json_edit.setObjectName("codeView")
        self.json_edit.setReadOnly(True)
        self.json_edit.setUndoRedoEnabled(False)
        self.json_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        json_layout.addWidget(self.json_edit, 1)
        self.tabs.addTab(self.brief_edit, "AI 说明（Markdown · 摘要）")
        self.tabs.addTab(self.json_page, "布局 JSON（预览）")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        outer.addWidget(self.tabs, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.copy_brief_btn = QPushButton("复制 AI 说明（含 JSON）", self)
        self.copy_brief_btn.setObjectName("primaryButton")
        self.copy_brief_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_brief_btn.clicked.connect(self._copy_brief)
        row.addWidget(self.copy_brief_btn)
        copy_json_btn = QPushButton("只复制 JSON", self)
        copy_json_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_json_btn.clicked.connect(self._copy_json)
        row.addWidget(copy_json_btn)
        export_btn = QPushButton("导出 .md", self)
        export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        export_btn.clicked.connect(self._export_md)
        row.addWidget(export_btn)
        row.addStretch(1)
        close_btn = QPushButton("关闭", self)
        close_btn.clicked.connect(self.reject)
        row.addWidget(close_btn)
        outer.addLayout(row)
        QTimer.singleShot(0, self._ensure_summary_loaded)

    @property
    def summary(self) -> str:
        """开窗首屏使用的轻量说明，不含可能很大的完整布局 JSON。"""
        if self._summary is None:
            self._summary = M.build_ai_brief(self.doc, include_json=False)
        return self._summary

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

    def _ensure_summary_loaded(self) -> None:
        if self._summary_loaded:
            return
        self._summary_loaded = True
        self.brief_edit.setPlainText(self.summary)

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

    def _copy_brief(self) -> None:
        QApplication.clipboard().setText(self.brief)
        self.copy_brief_btn.setText("已复制到剪贴板 ✓")
        QTimer.singleShot(1800, lambda: self.copy_brief_btn.setText("复制 AI 说明（含 JSON）"))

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


class SettingsDialog(QDialog):
    """软件级总设置：这些偏好属于整个布置工坊，不是任一模块或当前工程的属性。"""
    ROWS = [
        ("show_grid", "显示参考网格", "画布上显示像素/对齐参考网格；只影响编辑时的视觉辅助，不会画进导出的 PNG/SVG。"),
        ("snap", "拖动时启用吸附", "拖动或缩放模块时自动贴对象边、中线、画布边缘或网格。也可在画布工具栏临时切换；需要精细拖动时按住 Ctrl 临时关闭。"),
        ("autosave", "自动保存草稿", "停止编辑约 1 秒后，把尚未入库的修改写成恢复草稿。关闭后请及时用「保存工程」；正常关闭窗口时仍会保留一份恢复副本，避免误丢工作。手动 Ctrl+S 与工程备份始终不受此开关影响。"),
    ]

    def __init__(self, settings: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("appDialog")
        self.setWindowTitle("软件总设置 · 布置工坊")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.resize(650, 540)
        self.setMinimumSize(560, 460)
        values = {"show_grid": True, "snap": True, "autosave": True}
        values.update(settings or {})
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 18)
        outer.setSpacing(12)
        top = QHBoxLayout()
        title_box, _ = _title_block("软件总设置", "整个布置工坊的全局偏好：网格、吸附、自动草稿。不属于某个按钮或某份布局的样式。", self)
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
            row_layout.setContentsMargins(14, 11, 14, 11)
            row_layout.setSpacing(16)
            texts = QVBoxLayout()
            texts.setSpacing(4)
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

        note = QLabel("这些设置保存在用户数据/设置.json，下次启动继续生效。软件版本 " + APP_VERSION + " · 打开总设置：Ctrl+,（逗号）或顶栏齿轮「设置」。\n提示：工具栏的网格/吸附按钮是快速切换；要连同自动草稿一起保存偏好，请用这个总设置。", self)
        note.setObjectName("aiNotice")
        note.setWordWrap(True)
        outer.addWidget(note)
        outer.addStretch(1)

        footer = QHBoxLayout()
        reset = QPushButton("恢复默认", self)
        reset.setObjectName("subtleButton")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.setToolTip("把三项偏好恢复为默认（显示网格、启用吸附、自动保存草稿），再点「保存设置」生效。")
        reset.clicked.connect(self.reset_defaults)
        footer.addWidget(reset)
        footer.addStretch(1)
        cancel = QPushButton("取消", self)
        cancel.setObjectName("subtleButton")
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        ok = QPushButton("保存设置", self)
        ok.setObjectName("primaryButton")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self.accept)
        footer.addWidget(ok)
        outer.addLayout(footer)

    def values(self) -> dict:
        return {key: switch.isChecked() for key, switch in self.switches.items()}

    def reset_defaults(self) -> None:
        for switch in self.switches.values():
            switch.setChecked(True)


class ShortcutsDialog(QDialog):
    ROWS = [
        ("拖动 / 缩放模块", "直接拖动模块；拖动四周的方形手柄改变宽高"),
        ("多选", "Shift + 点击；或在画布空白处拖出选框"),
        ("精确微调", "方向键移动 1 px；Shift + 方向键移动 10 px"),
        ("临时关闭吸附", "拖动时按住 Ctrl"),
        ("平移画布", "空格 + 拖动；或按住鼠标中键拖动；或直接滚动滚轮"),
        ("缩放画布", "Ctrl + 滚轮；或 Ctrl + = / Ctrl + -"),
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
        tip = QLabel("小提示：双击画布上的一个模块，会直接选中它并跳到右侧第一个文字输入框，改文案很快。\n在属性栏里打字时也直接按 Ctrl+Z：一次撤回整段属性编辑并把焦点交回画布，不必先点画布或反复撤字。每次拖动或一段连续输入只算一步；顶部「撤销 / 重做」按钮的悬停提示会显示将要撤销或重做的动作。", content)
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
