# -*- coding: utf-8 -*-
"""左侧三个原生面板：模块库、我的模板、图层。"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QMimeData, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QDrag, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from . import catalog as C
from . import icons
from . import model as M
from . import modules as MOD
from . import theme
from .painting import DocumentRenderer
from .state import EditorStore
from .widgets import ToggleSwitch, clear_layout, icon_button


LIBRARY_MIME = "application/x-buzhi-library-item"
TEMPLATE_MIME = "application/x-buzhi-template"


def _make_card_drag(widget: QWidget, mime_type: str, payload: str) -> QDrag:
    """给左侧卡片准备原生QDrag：自定义MIME保留稳定id，text/plain只是可读的调试回退。"""
    drag = QDrag(widget)
    mime = QMimeData()
    mime.setData(mime_type, QByteArray(str(payload).encode("utf-8")))
    mime.setText(str(payload))
    drag.setMimeData(mime)
    ghost = widget.grab()
    if ghost.width() > 190 and ghost.height() > 0:
        ghost = ghost.scaledToWidth(190, Qt.TransformationMode.SmoothTransformation)
    drag.setPixmap(ghost)
    drag.setHotSpot(QPoint(min(ghost.width() // 2, max(0, widget.width() // 2)), min(30, ghost.height() // 2)))
    return drag


class _DragSourceMixin:
    """按住移动超过系统阈值才开始拖；不移动的小点击仍走原来的添加/插入按钮行为。"""
    _drag_mime = ""
    _drag_payload = ""

    def _configure_drag(self, mime_type: str, payload: str) -> None:
        self._drag_mime = mime_type
        self._drag_payload = str(payload)
        self._drag_origin = None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position().toPoint()
        else:
            self._drag_origin = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        origin = getattr(self, "_drag_origin", None)
        if origin is not None and (event.buttons() & Qt.MouseButton.LeftButton) \
                and (event.position().toPoint() - origin).manhattanLength() >= QApplication.startDragDistance():
            self._drag_origin = None
            self.setDown(False)
            drag = _make_card_drag(self, self._drag_mime, self._drag_payload)
            drag.exec(Qt.DropAction.CopyAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_origin = None
        super().mouseReleaseEvent(event)


class _LibraryButton(_DragSourceMixin, QPushButton):
    pass


class _TemplateCard(_DragSourceMixin, QFrame):
    pass


@lru_cache(maxsize=64)
def module_preview_pixmap(item_id: str, width: int = 74, height: int = 42) -> QPixmap:
    try:
        nodes = MOD.build_item(item_id)
    except KeyError:
        return QPixmap()
    return DocumentRenderer.render_nodes_preview(nodes, width, height)


def _module_preview_label(item: dict, width: int, height: int) -> QLabel:
    label = QLabel()
    label.setObjectName("libModulePreview")
    label.setAccessibleName(f'{item["label"]} · 实际样式参考图')
    label.setToolTip(f'{item["label"]} 的默认外观缩略图；点击后使用当前默认设置插入')
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setFixedSize(width + 2, height + 2)
    label.setProperty("moduleId", item["id"])
    label.setPixmap(module_preview_pixmap(item["id"], width, height))
    return label


class LibraryPanel(QWidget):
    itemRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("libraryPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        search_wrap = QWidget(self)
        search_layout = QHBoxLayout(search_wrap)
        search_layout.setContentsMargins(13, 11, 13, 7)
        self.search = QLineEdit(search_wrap)
        self.search.setPlaceholderText("搜索模块… 点击或拖到画布")
        self.search.setToolTip("点击卡片：添加到当前屏幕中央。按住卡片拖到画布：放到鼠标所在位置。")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", "#738b94", 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._schedule_rebuild)
        search_layout.addWidget(self.search)
        outer.addWidget(search_wrap)

        # v1.4.0：插入的库控件默认不带示例标题/按钮文字；想看带文案的示例时可打开这个开关。
        self.default_text_enabled = False
        option_row = QFrame(self)
        option_row.setObjectName("libraryOptionRow")
        option_layout = QHBoxLayout(option_row)
        option_layout.setContentsMargins(13, 0, 13, 8)
        option_layout.setSpacing(6)
        self.default_text_label = QLabel("插入时带示例文字", option_row)
        self.default_text_label.setObjectName("libraryOptionLabel")
        option_layout.addWidget(self.default_text_label)
        option_layout.addStretch(1)
        self.default_text_toggle = ToggleSwitch(False, option_row)
        self.default_text_toggle.setObjectName("libraryDefaultTextToggle")
        self.default_text_toggle.setAccessibleName("插入时带示例文字")
        tip = ("关（默认）：点击或拖入库的控件是空白文字，方便直接写自己的内容。\n"
               "开：带原来的示例标题/按钮文字/键帽符号，方便看示例。\n"
               "只影响之后从左侧插入的库项；不改画布已有模块，也不改你的模板。")
        self.default_text_label.setToolTip(tip)
        self.default_text_toggle.setToolTip(tip)
        self.default_text_toggle.toggled.connect(self._set_default_text)
        option_layout.addWidget(self.default_text_toggle)
        outer.addWidget(option_row)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("libraryContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(12, 4, 12, 22)
        self.content_layout.setSpacing(8)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(90)
        self._search_timer.timeout.connect(self._rebuild_content)
        self._rebuild_content()

    def _schedule_rebuild(self, *_):
        self._search_timer.start()

    def _set_default_text(self, enabled: bool) -> None:
        self.default_text_enabled = bool(enabled)

    @staticmethod
    def _needs_wide_tile(label: str) -> bool:
        """长中文名称不用两列窄卡硬挤；估算显示宽度>4个汉字就独占整行宽卡。"""
        units = sum(0.55 if ord(ch) < 128 else 1.0 for ch in str(label))
        return units > 4.0

    def _make_item_menu(self, item_id: str) -> QMenu:
        item = MOD.LIBRARY_ITEMS_BY_ID.get(item_id, {"label": item_id})
        menu = QMenu(self)
        add = QAction(f'添加「{item["label"]}」到屏幕中央（保持当前视野）', menu)
        add.triggered.connect(lambda checked=False, iid=item_id: self.itemRequested.emit(iid))
        menu.addAction(add)
        menu.addSeparator()
        text_action = QAction("插入时带示例文字", menu)
        text_action.setCheckable(True)
        text_action.setChecked(bool(self.default_text_enabled))
        text_action.setToolTip("默认不带文字；勾上则之后插入库项带示例标题/按钮文字。")
        text_action.toggled.connect(lambda checked: self.default_text_toggle.setChecked(bool(checked)))
        menu.addAction(text_action)
        return menu

    def _show_item_context_menu(self, item_id: str, global_pos) -> None:
        self._make_item_menu(item_id).exec(global_pos)

    def _rebuild_content(self) -> None:
        clear_layout(self.content_layout)
        query = self.search.text().strip().lower()
        total = 0
        for group in MOD.LIBRARY_GROUPS:
            items = []
            for item in group["items"]:
                haystack = " ".join([item.get("label", ""), item.get("subtitle", ""), item.get("keywords", "")]).lower()
                if not query or query in haystack:
                    items.append(item)
            if not items:
                continue
            total += len(items)
            header = QWidget(self.content)
            hl = QHBoxLayout(header)
            hl.setContentsMargins(2, 9, 2, 0)
            hl.setSpacing(6)
            title = QLabel(group["title"], header)
            title.setObjectName("groupTitle")
            count = QLabel(f"{len(items)}", header)
            count.setObjectName("hintText")
            hl.addWidget(title)
            hl.addWidget(count)
            hl.addStretch(1)
            self.content_layout.addWidget(header)
            subtitle = QLabel(group["subtitle"], self.content)
            subtitle.setObjectName("hintText")
            self.content_layout.addWidget(subtitle)
            if group["title"] == "组合模块" or group["title"].startswith("Minecraft"):
                for item in items:
                    self.content_layout.addWidget(self._wide_card(item))
            else:
                grid = QGridLayout()
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setHorizontalSpacing(7)
                grid.setVerticalSpacing(7)
                # v1.4.0：长名称（如「深灰石感按钮」「原版物品格」）占整行用宽卡，短名称维持双列。
                row = col = 0
                for item in items:
                    if self._needs_wide_tile(item["label"]):
                        if col:
                            row += 1
                            col = 0
                        grid.addWidget(self._wide_card(item), row, 0, 1, 2)
                        row += 1
                    else:
                        grid.addWidget(self._tile(item), row, col)
                        col += 1
                        if col == 2:
                            row += 1
                            col = 0
                self.content_layout.addLayout(grid)
        if total == 0:
            empty = QLabel("没有找到匹配的模块\n换一个关键词，或清空搜索框试试。", self.content)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("color:#728991; font-size:13px; padding:44px 8px;")
            self.content_layout.addWidget(empty)
        self.content_layout.addStretch(1)

    def _tile(self, item: dict) -> QPushButton:
        button = _LibraryButton(self.content)
        button._configure_drag(LIBRARY_MIME, item["id"])
        button.setObjectName("libCard")
        button.setCursor(Qt.CursorShape.OpenHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolTip(f'{item["label"]} · {item["subtitle"]}\n上方是实际样式参考图。点击：添加到当前屏幕中央；按住拖到画布：放到鼠标所在位置。')
        button.setFixedHeight(80)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QVBoxLayout(button)
        layout.setContentsMargins(7, 6, 7, 6)
        layout.setSpacing(4)
        layout.addWidget(_module_preview_label(item, 74, 38), 0, Qt.AlignmentFlag.AlignHCenter)
        title = QLabel(item["label"], button)
        title.setObjectName("libTitle")
        title.setToolTip(item["label"])
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        button.clicked.connect(lambda checked=False, item_id=item["id"]: self.itemRequested.emit(item_id))
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos, item_id=item["id"], btn=button: self._show_item_context_menu(item_id, btn.mapToGlobal(pos)))
        return button

    def _wide_card(self, item: dict) -> QPushButton:
        button = _LibraryButton(self.content)
        button._configure_drag(LIBRARY_MIME, item["id"])
        button.setObjectName("libWideCard")
        button.setCursor(Qt.CursorShape.OpenHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolTip(f'{item["label"]} · {item["subtitle"]}\n左侧是实际样式参考图。点击：添加到当前屏幕中央；按住拖到画布：放到鼠标所在位置。')
        button.setFixedHeight(72)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(button)
        layout.setContentsMargins(10, 7, 8, 7)
        layout.setSpacing(9)
        layout.addWidget(_module_preview_label(item, 80, 46))
        texts = QVBoxLayout()
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(1)
        title = QLabel(item["label"], button)
        title.setObjectName("libTitle")
        title.setToolTip(item["label"])
        subtitle = QLabel(item["subtitle"], button)
        subtitle.setObjectName("libSub")
        texts.addWidget(title)
        texts.addWidget(subtitle)
        layout.addLayout(texts, 1)
        plus = QLabel("＋", button)
        plus.setObjectName("libMore")
        layout.addWidget(plus)
        button.clicked.connect(lambda checked=False, item_id=item["id"]: self.itemRequested.emit(item_id))
        button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos, item_id=item["id"], btn=button: self._show_item_context_menu(item_id, btn.mapToGlobal(pos)))
        return button


class TemplatesPanel(QWidget):
    templateRequested = Signal(str)
    templateRenameRequested = Signal(str)
    templateDeleteRequested = Signal(str)
    saveTemplateRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.templates: list[dict] = []
        self._selection_count = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QWidget(self)
        head_layout = QVBoxLayout(head)
        head_layout.setContentsMargins(13, 10, 13, 6)
        head_layout.setSpacing(6)
        self.search = QLineEdit(head)
        self.search.setPlaceholderText("搜索模板… 名称或里面的模块")
        self.search.setToolTip("按模板名称，或模板里包含的模块名称 / 类型 / 文案查找；清空搜索即显示全部。")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", "#738b94", 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self._schedule_rebuild)
        head_layout.addWidget(self.search)
        self.save_button = QPushButton("＋ 把选中项存为模板", head)
        self.save_button.setObjectName("tinyAccentButton")
        self.save_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setMinimumHeight(33)
        self.save_button.setEnabled(False)
        self.save_button.setToolTip("在画布上选中一个或多个模块后，可存成复用组合")
        self.save_button.clicked.connect(self.saveTemplateRequested.emit)
        head_layout.addWidget(self.save_button)
        tip = QLabel("点「插入」放到当前屏幕中央，或拖到指定位置；底部铅笔可重命名，顶部可搜索。", head)
        tip.setObjectName("hintText")
        tip.setWordWrap(True)
        head_layout.addWidget(tip)
        outer.addWidget(head)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("templatesContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(12, 6, 12, 22)
        self.content_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(90)
        self._search_timer.timeout.connect(self._rebuild)
        self._rebuild()

    def _schedule_rebuild(self, *_):
        self._search_timer.start()

    @staticmethod
    def _matches(template: dict, query: str) -> bool:
        if not query:
            return True
        parts = [str(template.get("name", ""))]
        for node in template.get("nodes", []):
            props = node.get("props", {})
            parts += [str(node.get("name", "")), str(node.get("type", "")), str(props.get("title", "")),
                      str(props.get("label", "")), str(props.get("text", ""))]
        return query in " ".join(parts).lower()

    def set_templates(self, templates: list[dict]) -> None:
        self.templates = list(templates)
        self._rebuild()

    def set_selection_count(self, count: int) -> None:
        self._selection_count = count
        self.save_button.setEnabled(count > 0)
        self.save_button.setText(f"＋ 把选中项存为模板（{count}）" if count > 0 else "＋ 把选中项存为模板")

    def _rebuild(self) -> None:
        clear_layout(self.content_layout)
        query = self.search.text().strip().lower()
        visible = [template for template in self.templates if self._matches(template, query)]
        if not self.templates:
            empty = QWidget(self.content)
            layout = QVBoxLayout(empty)
            layout.setContentsMargins(10, 40, 10, 10)
            layout.setSpacing(10)
            icon_label = QLabel(empty)
            icon_label.setPixmap(icons.icon("layers", "#496371", 48).pixmap(50, 50))
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(icon_label)
            title = QLabel("还没有自己的模板", empty)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setStyleSheet("color:#b7caca; font-size:14px; font-weight:600;")
            layout.addWidget(title)
            desc = QLabel("在画布上选中一个或多个模块（按住 Shift 可多选），\n再点上面的按钮存成模板。", empty)
            desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
            desc.setWordWrap(True)
            desc.setObjectName("hintText")
            layout.addWidget(desc)
            tip_card = QLabel("示例：自制的「确认 / 取消」双按钮、希望复用的主菜单按钮组、九格快捷栏…", empty)
            tip_card.setObjectName("aiNotice")
            tip_card.setWordWrap(True)
            layout.addWidget(tip_card)
            self.content_layout.addWidget(empty)
        elif not visible:
            empty = QLabel("没有找到匹配的模板\n换一个关键词，或清空搜索框试试。", self.content)
            empty.setObjectName("templateNoMatch")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setStyleSheet("color:#728991; font-size:13px; padding:44px 8px;")
            self.content_layout.addWidget(empty)
        else:
            for template in visible:
                self.content_layout.addWidget(self._template_card(template))
        self.content_layout.addStretch(1)

    def _template_card(self, template: dict) -> QFrame:
        card = _TemplateCard(self.content)
        card._configure_drag(TEMPLATE_MIME, template["id"])
        card.setObjectName("tplCard")
        card.setToolTip("点「插入」放到当前可见屏幕中央；也可以按住卡片拖到画布任意位置；底部铅笔按钮可重命名。")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)
        preview = QLabel(card)
        preview.setObjectName("tplPreview")
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setFixedHeight(116)
        pixmap = DocumentRenderer.render_nodes_preview(template.get("nodes", []), 212, 110)
        preview.setPixmap(pixmap)
        layout.addWidget(preview)
        bottom = QHBoxLayout()
        bottom.setSpacing(4)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        name_label = QLabel(template.get("name", "未命名组合"), card)
        name_label.setObjectName("libTitle")
        name_label.setToolTip(template.get("name", ""))
        meta = QLabel(f'{len(template.get("nodes", []))} 个模块', card)
        meta.setObjectName("libSub")
        texts.addWidget(name_label)
        texts.addWidget(meta)
        bottom.addLayout(texts, 1)
        insert = QPushButton("插入", card)
        insert.setObjectName("tinyAccentButton")
        insert.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        insert.setCursor(Qt.CursorShape.PointingHandCursor)
        insert.setToolTip("放到当前可见屏幕中央；每个零件都可继续修改")
        insert.setAccessibleName(f'插入模板「{template.get("name", "未命名组合")}」')
        insert.clicked.connect(lambda checked=False, tid=template["id"]: self.templateRequested.emit(tid))
        bottom.addWidget(insert)
        rename = icon_button("edit", "重命名这个模板", "#8eb9b0", 16)
        rename.setAccessibleName(f'重命名模板「{template.get("name", "未命名组合")}」')
        rename.setFixedSize(26, 26)
        rename.clicked.connect(lambda checked=False, tid=template["id"]: self.templateRenameRequested.emit(tid))
        bottom.addWidget(rename)
        delete = icon_button("trash", "删除这个模板", "#b98d96", 16)
        delete.setAccessibleName(f'删除模板「{template.get("name", "未命名组合")}」')
        delete.setFixedSize(26, 26)
        delete.clicked.connect(lambda checked=False, tid=template["id"]: self.templateDeleteRequested.emit(tid))
        bottom.addWidget(delete)
        layout.addLayout(bottom)
        return card


class LayerRow(QFrame):
    def __init__(self, node: dict, store: EditorStore, parent=None, *, depth: int = 0, parent_name: str = ""):
        super().__init__(parent)
        self.node_id = node["id"]
        self.store = store
        self.parent_name = parent_name
        self.setObjectName("layerRow")
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if depth:
            self.setProperty("embeddedLayer", True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6 + depth * 16, 1, 3, 1)
        layout.setSpacing(5)
        meta = C.TYPE_META[node["type"]]
        icon_label = QLabel(self)
        icon_label.setPixmap(icons.icon(meta["icon"], meta["color"], 16).pixmap(18, 18))
        icon_label.setFixedSize(20, 20)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)
        name_text = node["name"]
        elided = name_text if len(name_text) <= 21 else name_text[:20] + "…"
        self.name_label = QLabel(elided, self)
        self.name_label.setObjectName("layerName")
        self.name_label.setProperty("hiddenNode", not node.get("visible", True))
        group_id = node.get("groupId")
        self.name_label.setToolTip(self._name_tooltip(name_text, parent_name, group_id))
        self.name_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.name_label.setMinimumWidth(40)
        layout.addWidget(self.name_label, 1)
        self.group_badge = None
        if group_id:
            self.group_badge = QLabel("组", self)
            self.group_badge.setObjectName("groupBadge")
            self.group_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.group_badge.setToolTip(f"属于组合 {group_id}；点击该行选中整组，双击该行单独编辑此成员")
            layout.addWidget(self.group_badge)
        visible = node.get("visible", True)
        locked = node.get("locked", False)
        self.eye_button = icon_button("eye" if visible else "eye-off", "隐藏图层" if visible else "显示图层",
                                      "#9bb1b5" if visible else "#627781", 16)
        self.eye_button.setFixedSize(27, 27)
        self.eye_button.setIconSize(QSize(16, 16))
        self.eye_button.clicked.connect(self._toggle_visible)
        layout.addWidget(self.eye_button)
        self.lock_button = icon_button("lock" if locked else "unlock", "解锁图层" if locked else "锁定图层（不可移动）",
                                       "#f1c77a" if locked else "#617783", 16)
        self.lock_button.setFixedSize(27, 27)
        self.lock_button.setIconSize(QSize(16, 16))
        self.lock_button.clicked.connect(self._toggle_locked)
        layout.addWidget(self.lock_button)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.store.toggle_selection(self.node_id)
            elif self.store.solo_group_member != self.node_id:
                self.store.set_selection([self.node_id])
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            node = self.store.node(self.node_id)
            if node is not None and node.get("groupId"):
                self.store.edit_group_member(self.node_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _toggle_visible(self):
        node_id = self.node_id
        selected = list(self.store.selection)
        self.store.mutate(lambda doc: self._set_flag(doc, node_id, "visible"), "切换图层可见性", selection=selected, reason="layer")

    def _toggle_locked(self):
        node_id = self.node_id
        selected = list(self.store.selection)
        self.store.mutate(lambda doc: self._set_flag(doc, node_id, "locked"), "切换图层锁定", selection=selected, reason="layer")

    @staticmethod
    def _set_flag(doc, node_id, key):
        node = M.get_node(doc, node_id)
        if node is not None:
            # 组合的可见/锁定是整体状态，避免从图层点亮一个成员后其它成员仍留在画布上。
            group_id = node.get("groupId")
            targets = (M.group_members(doc, group_id) if group_id else [node])
            value = not bool(node.get(key, False))
            for target in targets:
                target[key] = value

    @staticmethod
    def _name_tooltip(name_text: str, parent_name: str, group_id: str | None) -> str:
        parts = [name_text]
        if group_id:
            parts.append(f"属于组合 {group_id}；点任一成员选中整组，双击该行可单独编辑此成员")
        if parent_name:
            parts.append(f'内嵌于长页「{parent_name}」，随页面滚动')
        return " · ".join(parts)

    def sync_from_node(self, node: dict) -> None:
        """节点结构没变时原地刷新名称/可见/锁定，不重建整张列表（撤销属性时更平滑）。"""
        name_text = node["name"]
        self.name_label.setText(name_text if len(name_text) <= 21 else name_text[:20] + "…")
        self.name_label.setToolTip(self._name_tooltip(name_text, self.parent_name, node.get("groupId")))
        hidden = not node.get("visible", True)
        if bool(self.name_label.property("hiddenNode")) != hidden:
            self.name_label.setProperty("hiddenNode", hidden)
            self.name_label.style().unpolish(self.name_label)
            self.name_label.style().polish(self.name_label)
        visible = node.get("visible", True)
        locked = node.get("locked", False)
        self.eye_button.setIcon(icons.icon("eye" if visible else "eye-off", "#9bb1b5" if visible else "#627781", 16))
        self.eye_button.setToolTip("隐藏图层" if visible else "显示图层")
        self.lock_button.setIcon(icons.icon("lock" if locked else "unlock", "#f1c77a" if locked else "#617783", 16))
        self.lock_button.setToolTip("解锁图层" if locked else "锁定图层（不可移动）")

    def set_selected(self, selected: bool) -> None:
        if self.property("selected") == selected:
            return
        self.setProperty("selected", selected)
        self.name_label.setProperty("selected", selected)
        for widget in (self, self.name_label):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.update()


class LayersPanel(QWidget):
    def __init__(self, store: EditorStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.rows: dict[str, LayerRow] = {}
        self.group_buttons: dict[str, QPushButton] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QWidget(self)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(14, 9, 10, 6)
        hl.setSpacing(4)
        self.count_label = QLabel("0 个模块", head)
        self.count_label.setObjectName("hintText")
        hl.addWidget(self.count_label)
        hl.addStretch(1)
        self.up_button = icon_button("arrow-up", "上移一层（Ctrl+]）", "#a9bdc0", 16)
        self.down_button = icon_button("arrow-down", "下移一层（Ctrl+[）", "#a9bdc0", 16)
        self.up_button.clicked.connect(lambda: self._move(1))
        self.down_button.clicked.connect(lambda: self._move(-1))
        hl.addWidget(self.up_button)
        hl.addWidget(self.down_button)
        outer.addWidget(head)

        search_wrap = QWidget(self)
        search_layout = QHBoxLayout(search_wrap)
        search_layout.setContentsMargins(13, 2, 13, 7)
        self.search_input = QLineEdit(search_wrap)
        self.search_input.setObjectName("layerSearchInput")
        self.search_input.setPlaceholderText("搜索图层：名称 / 类型 / 组 ID")
        self.search_input.setToolTip("按模块名称、类型（如“文本”“按钮”）、所属组合 ID 或父长页名称筛选图层；多个关键词用空格分隔。Ctrl+F 可快速聚焦搜索框。")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.addAction(icons.icon("search", "#738b94", 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search_input.textChanged.connect(self._on_search_changed)
        search_layout.addWidget(self.search_input)
        outer.addWidget(search_wrap)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("layersContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(7, 2, 7, 8)
        self.content_layout.setSpacing(2)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)

        footer = QLabel("顶部可搜名称 / 类型 / 组 ID，Ctrl+F 聚焦。\n从上到下是前后顺序；点眼睛隐藏 / 锁定。", self)
        footer.setObjectName("hintText")
        footer.setWordWrap(True)
        footer.setContentsMargins(14, 6, 14, 11)
        outer.addWidget(footer)

        self.store.changed.connect(self._on_changed)
        self.store.selectionChanged.connect(self._on_selection_changed)
        self.refresh()

    def focus_search(self) -> None:
        """Ctrl+F / 命令聚焦图层搜索并选中已有文字，直接输入即可替换关键词。"""
        self.search_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search_input.selectAll()

    def _search_tokens(self) -> list[str]:
        return [part.casefold() for part in self.search_input.text().strip().split() if part]

    def _on_search_changed(self, _text: str = "") -> None:
        self.refresh(reset_scroll=True)

    def _matches_search(self, node: dict, parent_name: str, tokens: list[str]) -> bool:
        if not tokens:
            return True
        meta = C.TYPE_META.get(node["type"], {})
        parts = [node.get("name", ""), node["type"], meta.get("label", ""), node.get("groupId") or "", parent_name,
                 "顶层" if not node.get("parentId") else "内嵌", "组合" if node.get("groupId") else ""]
        haystack = " ".join(str(part) for part in parts if part).casefold()
        return all(token in haystack for token in tokens)

    def _on_changed(self, reason: str) -> None:
        if reason in ("load", "structure"):
            self.refresh()
        elif reason in ("restore", "name", "layer"):
            # 同节点、同顺序的改名/显隐/锁定以及普通属性撤销：只更新行文字和按钮图标。
            # 节点增删或重排时 ids 不一致，才重建整张列表。
            if not self._sync_existing_rows():
                self.refresh()

    def _layer_nodes(self) -> list[tuple[dict, int, str]]:
        """图层面板顺序（按搜索词过滤）：每个顶层模块后紧跟内嵌子模块，仍在画面上的前后顺序。"""
        rows = []
        for node in reversed(self.store.doc["nodes"]):
            if M.node_parent_id(node):
                continue
            rows.append((node, 0, ""))
            for child in reversed(M.scroll_children(self.store.doc, node["id"])):
                rows.append((child, 1, node["name"]))
        tokens = self._search_tokens()
        if not tokens:
            return rows
        return [row for row in rows if self._matches_search(row[0], row[2], tokens)]

    def _sync_existing_rows(self) -> bool:
        nodes = self.store.doc["nodes"]
        ordered = self._layer_nodes()
        wanted = [n["id"] for n, _depth, _parent in ordered]
        if wanted != list(self.rows):
            return False
        for node, _depth, _parent in ordered:
            self.rows[node["id"]].sync_from_node(node)
        self.count_label.setText(f"{len(nodes)} 个模块")
        self._update_buttons()
        return True

    def _on_selection_changed(self) -> None:
        self.update_selection()
        self._update_buttons()
        self._reveal_selection()

    def _reveal_selection(self) -> None:
        """画布/其它面板换了选区时，把对应图层滚进可见区域；被搜索隐藏则清搜索。"""
        if not self.isVisible() or not self.store.selection:
            return
        selected = next((node_id for node_id in self.store.selection if node_id in self.rows), None)
        if selected is None and self.search_input.text():
            self.search_input.blockSignals(True)
            self.search_input.clear()
            self.search_input.blockSignals(False)
            self.refresh(reset_scroll=True)
            selected = next((node_id for node_id in self.store.selection if node_id in self.rows), None)
        if selected is None:
            return

        def scroll_to_row(node_id=selected):
            row = self.rows.get(node_id)
            if row is not None:
                try:
                    self.scroll.ensureWidgetVisible(row, 0, 52)
                except RuntimeError:
                    pass

        QTimer.singleShot(0, scroll_to_row)

    def refresh(self, reset_scroll: bool = False) -> None:
        scroll_value = 0 if reset_scroll else self.scroll.verticalScrollBar().value()
        clear_layout(self.content_layout)
        self.rows = {}
        self.group_buttons = {}
        nodes = self.store.doc["nodes"]
        tokens = self._search_tokens()
        # 组合清单常驻图层页顶部：不必先点中画布，也能看见有哪些组合，并一键选中整组。
        groups: dict[str, list[dict]] = {}
        group_order: list[str] = []
        for node in reversed(nodes):
            group_id = node.get("groupId")
            if not group_id:
                continue
            if group_id not in groups:
                groups[group_id] = []
                group_order.append(group_id)
            groups[group_id].append(node)
        if group_order and not tokens:
            group_head = QLabel(f"组合 · {len(group_order)} 组（点一下选中整组）", self.content)
            group_head.setObjectName("hintText")
            group_head.setContentsMargins(6, 5, 6, 2)
            self.content_layout.addWidget(group_head)
            for group_id in group_order:
                members = groups[group_id]
                names = [member["name"] for member in members]
                primary = names[0] if len(names[0]) <= 12 else names[0][:11] + "…"
                # 左栏很窄：按钮只显示首个成员，完整成员名单放悬停提示，避免把后面的字裁掉。
                button = QPushButton(f"▣ {primary} · {len(members)} 项", self.content)
                button.setObjectName("subtleButton")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(f"组合 {group_id}：{'、'.join(names)}。点击选中整组；Ctrl+Shift+G 取消组合。")
                button.clicked.connect(lambda checked=False, gid=group_id: self._select_group(gid))
                self.group_buttons[group_id] = button
                self.content_layout.addWidget(button)
            group_gap = QLabel("", self.content)
            group_gap.setFixedHeight(3)
            self.content_layout.addWidget(group_gap)
        for node, depth, parent_name in self._layer_nodes():
            row = LayerRow(node, self.store, self.content, depth=depth, parent_name=parent_name)
            row.set_selected(node["id"] in self.store.selection)
            self.rows[node["id"]] = row
            self.content_layout.addWidget(row)
        if not nodes:
            empty = QLabel("画布上还没有模块。\n从「模块」里添加一个开始吧。", self.content)
            empty.setObjectName("hintText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setContentsMargins(12, 38, 12, 26)
            self.content_layout.addWidget(empty)
        elif not self.rows:
            empty = QLabel("没有匹配的图层。\n换个名称、类型或组 ID，或清空搜索框。", self.content)
            empty.setObjectName("hintText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setWordWrap(True)
            empty.setContentsMargins(12, 38, 12, 26)
            self.content_layout.addWidget(empty)
        self.content_layout.addStretch(1)
        self.count_label.setText(f"{len(nodes)} 个模块")
        self._update_buttons()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(scroll_value))

    def _select_group(self, group_id: str) -> None:
        ids = [member["id"] for member in M.group_members(self.store.doc, group_id)]
        if ids:
            self.store.set_selection(ids)

    def update_selection(self) -> None:
        selected = set(self.store.selection)
        for node_id, row in self.rows.items():
            try:
                row.set_selected(node_id in selected)
            except RuntimeError:
                pass

    def _update_buttons(self) -> None:
        has_selection = bool(self.store.selection)
        self.up_button.setEnabled(has_selection)
        self.down_button.setEnabled(has_selection)
        if self._search_tokens():
            self.count_label.setText(f'找到 {len(self.rows)} / {len(self.store.doc["nodes"])} 个模块')
        elif has_selection:
            self.count_label.setText(f'{len(self.store.doc["nodes"])} 个模块 · 已选 {len(self.store.selection)}')
        else:
            self.count_label.setText(f'{len(self.store.doc["nodes"])} 个模块')

    def _move(self, direction: int) -> None:
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        if not ids:
            return
        self.store.finish_edit()
        self.store.mutate(lambda doc: M.reorder_nodes(doc, ids, direction),
                          "上移一层" if direction > 0 else "下移一层", reason="layer")
