# -*- coding: utf-8 -*-
"""主窗口：原生顶栏、三栏工作区、文件 / 保存 / 导出 / 对话框的编排。"""
from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import catalog as C
from . import icons
from . import model as M
from . import modules as MOD
from . import theme
from . import updater as U
from .canvas import CanvasView
from .dialogs import (AiHandoffDialog, GalleryDialog, ProjectsDialog, ScreenDialog, SettingsDialog, ShortcutsDialog)
from .inspector import Inspector
from .library import LayersPanel, LibraryPanel, TemplatesPanel
from .painting import DocumentRenderer, parse_color
from .state import EditorStore
from .storage import Storage, resource_path
from .version import APP_NAME, WINDOW_TITLE
from .widgets import Toast, icon_button, qcolor_to_hex

IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".bmp": "image/bmp", ".gif": "image/gif"}
# 新导入的独立图片层默认只画图片本身：不补深色底、不加边框、不圆角裁切，让 alpha 透明/半透明原样可见。
# 想加底/描边/圆角/投影，用户之后照常在外观里调；按钮自己的 opacity 默认仍是100。
CLEAR_IMAGE_STYLE = {"fill": "#00000000", "borderWidth": 0, "radius": 0, "corner": "square", "shadow": False}


class MainWindow(QMainWindow):
    def __init__(self, storage: Storage):
        super().__init__()
        self.storage = storage
        try:
            U.cleanup_update_files(self.storage.data_dir)
        except OSError:
            pass
        self.store = EditorStore(parent=self)
        self.templates: list[dict] = []
        self.insert_counter = 0
        self.preview_on = False
        self._current_example = None
        self._startup_message = ""
        self._global_shortcuts = []
        self.settings = self.storage.load_settings()  # 软件总设置，和具体工程/模块样式无关
        self.setAcceptDrops(True)  # 图片文件拖到顶栏/侧栏等非画布区域也能导入

        self.setWindowTitle(WINDOW_TITLE)
        icon_path = resource_path("资源", "app_icon.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        else:
            self.setWindowIcon(icons.brand_icon(64))
        self.resize(1460, 920)
        self.setMinimumSize(1120, 700)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(950)
        self._autosave_timer.timeout.connect(self._autosave)

        self._build_ui()
        self._apply_settings()
        self._install_global_shortcuts()
        self._connect_store()
        self._load_templates()
        self._startup_load()

    # ================================================================== 界面搭建
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("appRoot")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)
        self._build_topbar(root)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        root.addLayout(body, 1)
        self._build_left_panel(body)
        self._build_stage(body)
        self._build_right_panel(body)
        self.toast = Toast(central)
        self.toast.hide()

    def _top_button(self, text: str, icon_name: str, tooltip: str = "", color: str = "#b7c9cb",
                    checkable: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("topButton")
        button.setIcon(icons.icon(icon_name, color, 17))
        button.setIconSize(QSize(17, 17))
        button.setToolTip(tooltip)
        button.setCheckable(checkable)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def _build_topbar(self, root: QVBoxLayout) -> None:
        bar = QFrame(self)
        bar.setObjectName("topBar")
        bar.setFixedHeight(60)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 0, 14, 0)
        layout.setSpacing(8)

        brand = QWidget(bar)
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(9)
        logo = QLabel(brand)
        logo.setPixmap(icons.brand_icon(72).pixmap(36, 36))
        logo.setFixedSize(36, 36)
        brand_layout.addWidget(logo)
        brand_text = QVBoxLayout()
        brand_text.setContentsMargins(0, 0, 0, 0)
        brand_text.setSpacing(0)
        brand_title = QLabel(APP_NAME, brand)
        brand_title.setObjectName("brandTitle")
        brand_subtitle = QLabel("UI LAYOUT STUDIO", brand)
        brand_subtitle.setObjectName("brandSubtitle")
        brand_text.addWidget(brand_title)
        brand_text.addWidget(brand_subtitle)
        brand_layout.addLayout(brand_text)
        layout.addWidget(brand)

        divider = QFrame(bar)
        divider.setObjectName("brandDivider")
        divider.setFixedSize(1, 28)
        layout.addSpacing(4)
        layout.addWidget(divider)
        layout.addSpacing(6)

        doc_box = QWidget(bar)
        doc_box.setMaximumWidth(300)
        doc_box.setMinimumWidth(180)
        doc_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        doc_layout = QVBoxLayout(doc_box)
        doc_layout.setContentsMargins(0, 6, 0, 6)
        doc_layout.setSpacing(0)
        self.title_edit = QLineEdit(doc_box)
        self.title_edit.setObjectName("projectTitleEdit")
        self.title_edit.setPlaceholderText("未命名布局")
        self.title_edit.setMaxLength(120)
        self.title_edit.setToolTip("工程名称；保存后会成为工程库里的文件名（Ctrl+S 保存）")
        self.title_edit.textEdited.connect(self._on_title_edited)
        self.title_edit.editingFinished.connect(self.store.finish_edit)
        doc_layout.addWidget(self.title_edit)
        save_row = QHBoxLayout()
        save_row.setContentsMargins(1, 0, 0, 0)
        save_row.setSpacing(5)
        self.status_dot = QLabel(doc_box)
        self.status_dot.setObjectName("statusDot")
        self.save_status_text = QLabel("", doc_box)
        self.save_status_text.setObjectName("saveStatusText")
        save_row.addWidget(self.status_dot)
        save_row.addWidget(self.save_status_text)
        save_row.addStretch(1)
        doc_layout.addLayout(save_row)
        layout.addWidget(doc_box, 1)
        layout.addSpacing(4)

        self.examples_button = self._top_button(" 示例", "sparkles", "打开示例库，挑一份现成布局", "#e7c17d")
        self.examples_button.clicked.connect(self.open_gallery)
        self.projects_button = self._top_button(" 工程", "folder", "我的工程库（Ctrl+O）", "#a7c4c6")
        self.projects_button.clicked.connect(self.open_projects_dialog)
        self.blank_button = self._top_button(" 空白工程", "file", "新建 1920×1080（16:9 高清）空白工程", "#9cefd5")
        self.blank_button.clicked.connect(self.new_blank)
        layout.addWidget(self.examples_button)
        layout.addWidget(self.projects_button)
        layout.addWidget(self.blank_button)

        # 可读的文字按钮 + 动态提示“将撤销哪一步”；不再是两个难辨认的纯图标。
        self.undo_button = self._top_button(" 撤销", "undo", "撤销上一步（Ctrl+Z）", "#c4d5d4")
        self.redo_button = self._top_button(" 重做", "redo", "重做刚才撤销的操作（Ctrl+Y）", "#c4d5d4")
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        self.undo_button.clicked.connect(self._undo_action)
        self.redo_button.clicked.connect(self._redo_action)
        layout.addSpacing(3)
        layout.addWidget(self.undo_button)
        layout.addWidget(self.redo_button)
        layout.addSpacing(3)

        self.preview_button = self._top_button(" 预览", "play", "隐藏编辑界面，只看画布（Esc 退出）", "#a7c4c6", checkable=True)
        self.preview_button.clicked.connect(lambda checked=False: self._set_preview(bool(self.preview_button.isChecked())))
        layout.addWidget(self.preview_button)

        self.export_button = self._top_button(" 导出", "download", "导出 PNG / SVG / 布局 JSON / AI 交接说明", "#bfd0d1")
        self.export_button.clicked.connect(self._show_export_menu)
        layout.addWidget(self.export_button)

        self.save_button = QPushButton(" 保存工程")
        self.save_button.setObjectName("primaryButton")
        self.save_button.setIcon(icons.icon("save", "#06251c", 16))
        self.save_button.setIconSize(QSize(16, 16))
        self.save_button.setToolTip("保存到本地工程库（Ctrl+S）；Ctrl+Shift+S 另存为副本")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_button.clicked.connect(lambda: self.save_project(False))
        layout.addWidget(self.save_button)
        # v1.2.0：这是整个软件的“总设置”入口（不是模块按键属性）。
        self.settings_button = self._top_button(" 设置", "settings", "软件总设置（Ctrl+,）：显示网格、拖动吸附、自动保存草稿等全局偏好", "#9cefd5")
        self.settings_button.setObjectName("topButton")
        self.settings_button.clicked.connect(self.open_settings)
        layout.addWidget(self.settings_button)
        self.help_button = icon_button("help", "快捷键与操作提示 (F1)", "#9db3b7", 18)
        self.help_button.clicked.connect(self.show_shortcuts)
        layout.addWidget(self.help_button)
        root.addWidget(bar)

    def _build_left_panel(self, body: QHBoxLayout) -> None:
        self.left_panel = QFrame(self)
        self.left_panel.setObjectName("leftPanel")
        self.left_panel.setFixedWidth(252)
        outer = QVBoxLayout(self.left_panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QWidget(self.left_panel)
        header.setObjectName("sideHeader")
        tabs_layout = QHBoxLayout(header)
        tabs_layout.setContentsMargins(10, 3, 10, 0)
        tabs_layout.setSpacing(2)
        self.left_tab_group = QButtonGroup(self)
        self.left_tab_group.setExclusive(True)
        self.left_tabs: list[QPushButton] = []
        for index, text in enumerate(("模块", "模板", "图层")):
            tab = QPushButton(text, header)
            tab.setObjectName("sideTab")
            tab.setCheckable(True)
            tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tab.clicked.connect(lambda checked=False, i=index: self._switch_left_tab(i))
            self.left_tab_group.addButton(tab, index)
            tabs_layout.addWidget(tab, 1)
            self.left_tabs.append(tab)
        self.left_tabs[0].setChecked(True)
        outer.addWidget(header)

        self.left_stack = QStackedWidget(self.left_panel)
        self.library_panel = LibraryPanel(self.left_stack)
        self.templates_panel = TemplatesPanel(self.left_stack)
        self.layers_panel = LayersPanel(self.store, self.left_stack)
        self.library_panel.itemRequested.connect(self.add_library_item)
        self.templates_panel.templateRequested.connect(self.insert_template)
        self.templates_panel.templateRenameRequested.connect(self.rename_template)
        self.templates_panel.templateDeleteRequested.connect(self.delete_template)
        self.templates_panel.saveTemplateRequested.connect(self.save_template_from_selection)
        self.left_stack.addWidget(self.library_panel)
        self.left_stack.addWidget(self.templates_panel)
        self.left_stack.addWidget(self.layers_panel)
        outer.addWidget(self.left_stack, 1)
        body.addWidget(self.left_panel)

    def _build_stage(self, body: QHBoxLayout) -> None:
        stage_col = QFrame(self)
        stage_col.setObjectName("stageColumn")
        layout = QVBoxLayout(stage_col)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QFrame(stage_col)
        toolbar.setObjectName("stageToolbar")
        toolbar.setFixedHeight(45)
        tl = QHBoxLayout(toolbar)
        tl.setContentsMargins(14, 0, 10, 0)
        tl.setSpacing(5)
        self.ratio_button = QPushButton("")
        self.ratio_button.setObjectName("ratioButton")
        self.ratio_button.setIcon(icons.icon("panel", "#8ee6cb", 17))
        self.ratio_button.setIconSize(QSize(17, 17))
        self.ratio_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ratio_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ratio_button.setToolTip("点击更换屏幕比例 / 分辨率 / Minecraft GUI 预设")
        self.ratio_button.clicked.connect(self.open_screen_dialog)
        tl.addWidget(self.ratio_button)
        hint = QLabel("屏幕画布", toolbar)
        hint.setObjectName("hintText")
        self.stage_hint = hint
        tl.addSpacing(3)
        tl.addWidget(hint)
        # v1.1.0 醒目的图片入口：直接新建一层透明底图片并选中，不再要求先去左栏找「图片」。
        self.import_image_button = QPushButton(" 导入图片")
        self.import_image_button.setObjectName("stageAccentButton")
        self.import_image_button.setIcon(icons.icon("image", "#dcc8ff", 16))
        self.import_image_button.setIconSize(QSize(16, 16))
        self.import_image_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.import_image_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_image_button.setToolTip("导入 PNG / JPG / WebP / BMP / GIF 首帧为新图片层（单张 ≤6MB）。透明和半透明通道保留，自动嵌入工程；也可选中已有「图片」后在右侧更换。")
        self.import_image_button.clicked.connect(lambda: self.pick_image("new"))
        tl.addSpacing(8)
        tl.addWidget(self.import_image_button)
        # v1.3.0：显眼的自定义背景入口。和「导入图片」分开：这里设置的是整张画布的背景，不是前景图片层。
        self.background_button = QPushButton(" 自定义背景")
        self.background_button.setObjectName("stageBackgroundButton")
        self.background_button.setIcon(icons.icon("palette", "#b8f4e5", 16))
        self.background_button.setIconSize(QSize(16, 16))
        self.background_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.background_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.background_button.setToolTip("自定义整张画布的背景：可选「纯色背景」打开取色器调任意颜色和透明度；或选「图片背景」挑自己的本地图片（PNG / JPG / WebP / BMP / GIF，单张≤6MB，自动嵌入工程）。图片画在所有模块后面，透明/半透明通道保留；右侧还能改显示方式、不透明度，或把纯色与图片叠加。")
        self.background_button.clicked.connect(self.customize_background)
        tl.addSpacing(5)
        tl.addWidget(self.background_button)
        tl.addStretch(1)

        self.grid_button = icon_button("grid", "显示 / 隐藏参考网格", "#9bb1b5", 17, "stageIconButton", checkable=True)
        self.grid_button.setChecked(False)
        self.grid_button.toggled.connect(self._toggle_grid)
        self.snap_button = icon_button("snap", "开启 / 关闭吸附（拖动时按 Ctrl 可临时关闭）", "#9bb1b5", 17, "stageIconButton", checkable=True)
        self.snap_button.setChecked(True)
        self.snap_button.toggled.connect(self._toggle_snap)
        tl.addWidget(self.grid_button)
        tl.addWidget(self.snap_button)
        sep = QFrame(toolbar)
        sep.setObjectName("brandDivider")
        sep.setFixedSize(1, 20)
        tl.addSpacing(4)
        tl.addWidget(sep)
        tl.addSpacing(4)
        zoom_out = icon_button("minus", "缩小（Ctrl+-）", "#a9bdc0", 17, "stageIconButton")
        zoom_out.clicked.connect(lambda: self.canvas.zoom_by(1 / 1.15))
        self.zoom_label = QLabel("100%", toolbar)
        self.zoom_label.setObjectName("zoomLabel")
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        zoom_in = icon_button("plus", "放大（滚轮向上 或 Ctrl+=）", "#a9bdc0", 17, "stageIconButton")
        zoom_in.clicked.connect(lambda: self.canvas.zoom_by(1.15))
        fit_button = icon_button("fit", "适应窗口（Ctrl+0）", "#a9bdc0", 17, "stageIconButton")
        fit_button.clicked.connect(lambda: self.canvas.fit_to_view() if hasattr(self, "canvas") else None)
        tl.addWidget(zoom_out)
        tl.addWidget(self.zoom_label)
        tl.addWidget(zoom_in)
        tl.addWidget(fit_button)
        self.stage_zoom_widgets = [sep, zoom_out, self.zoom_label, zoom_in, fit_button]
        layout.addWidget(toolbar)

        # v1.9.0 长页工作区：整页布局与滚动预览是两个明确模式；数值始终来自同一份布局度量。
        self.long_page_bar = QFrame(stage_col)
        self.long_page_bar.setObjectName("longPageBar")
        self.long_page_bar.setStyleSheet(
            "QFrame#longPageBar { background: #101c23; border-top: 1px solid #223b42; border-bottom: 1px solid #223b42; }"
            "QPushButton#longModeButton { color: #b5ced0; background: #162731; border: 1px solid #2a444d; border-radius: 5px; padding: 4px 10px; font-weight: 600; }"
            "QPushButton#longModeButton:hover { color: #ecfffa; border-color: #4e9f90; }"
            "QPushButton#longModeButton:checked { color: #06251c; background: #74e2bd; border-color: #8cefd0; }"
            "QPushButton#longModeButton:disabled { color: #566a72; background: #142027; border-color: #233238; }"
            "QLabel#longPageTitle { color: #e2f3ef; font-weight: 700; }"
            "QLabel#longPageMetric { color: #adc6c9; }")
        self.long_page_bar.setFixedHeight(43)
        lp = QHBoxLayout(self.long_page_bar)
        lp.setContentsMargins(12, 4, 12, 4)
        lp.setSpacing(10)
        self.long_page_title = QLabel("长页工作区", self.long_page_bar)
        self.long_page_title.setObjectName("longPageTitle")
        lp.addWidget(self.long_page_title)
        self.long_layout_button = QPushButton("整页布局", self.long_page_bar)
        self.long_preview_button = QPushButton("滚动预览", self.long_page_bar)
        for btn in (self.long_layout_button, self.long_preview_button):
            btn.setObjectName("longModeButton")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            lp.addWidget(btn)
        self.long_layout_button.setToolTip("显示从页顶到内容底部的全部内容，可选中并布置视口外的文字和模块；不改长页尺寸，不移动页面。")
        self.long_preview_button.setToolTip("只看固定可见窗口。滚轮或拖右侧滑块改变预览位置，不移动任何内容、不改长度。")
        self.long_layout_button.clicked.connect(lambda checked=False: self._set_long_page_layout(True))
        self.long_preview_button.clicked.connect(lambda checked=False: self._set_long_page_layout(False))
        lp.addSpacing(3)
        self.long_size_label = QLabel("", self.long_page_bar)
        self.long_content_label = QLabel("", self.long_page_bar)
        self.long_range_label = QLabel("", self.long_page_bar)
        self.long_position_label = QLabel("", self.long_page_bar)
        for lab in (self.long_size_label, self.long_content_label, self.long_range_label, self.long_position_label):
            lab.setObjectName("longPageMetric")
            lp.addWidget(lab)
        self.long_position_label.setStyleSheet("color: #8cefd0; font-weight: 700;")
        lp.addStretch(1)
        layout.addWidget(self.long_page_bar)

        self.canvas = CanvasView(self.store, stage_col)
        self.canvas.zoomChanged.connect(lambda z: self.zoom_label.setText(f"{round(z * 100)}%"))
        self.canvas.toastRequested.connect(self.show_toast)
        self.canvas.nodeDoubleClicked.connect(self._on_node_double_clicked)
        self.canvas.escapePressed.connect(self._handle_escape)
        self.canvas.libraryItemDropped.connect(self._on_library_item_dropped)
        self.canvas.templateDropped.connect(self._on_template_dropped)
        self.canvas.filesDropped.connect(self._on_files_dropped)
        self.canvas.contextCommandRequested.connect(self._on_inspector_command)
        layout.addWidget(self.canvas, 1)

        status = QFrame(stage_col)
        status.setObjectName("stageStatus")
        status.setFixedHeight(29)
        sl = QHBoxLayout(status)
        sl.setContentsMargins(14, 0, 14, 0)
        sl.setSpacing(8)
        self.status_left = QLabel("", status)
        self.status_left.setObjectName("statusText")
        sl.addWidget(self.status_left)
        sl.addStretch(1)
        hint2 = QLabel("长页上滚轮滚动 · Ctrl+滚轮始终缩放 · 空格平移 · F1 操作提示", status)
        hint2.setObjectName("statusText")
        sl.addWidget(hint2)
        layout.addWidget(status)
        body.addWidget(stage_col, 1)

    def _build_right_panel(self, body: QHBoxLayout) -> None:
        self.inspector = Inspector(self.store, self)
        self.inspector.screenDialogRequested.connect(self.open_screen_dialog)
        self.inspector.pickImageRequested.connect(self.pick_image)
        self.inspector.commandRequested.connect(self._on_inspector_command)
        self.inspector.toastRequested.connect(self.show_toast)
        body.addWidget(self.inspector)

    def _install_global_shortcuts(self) -> None:
        def sc(seq, callback):
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(callback)
            self._global_shortcuts.append(shortcut)

        sc("Ctrl+S", lambda: self.save_project(False))
        sc("Ctrl+Shift+S", lambda: self.save_project(True))
        sc("Ctrl+O", self.open_projects_dialog)
        sc("Ctrl+,", self.open_settings)
        sc("F1", self.show_shortcuts)
        # Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z 由 eventFilter 统一接管：即使光标还在属性文字框里，
        # 按一次也只回退整个属性编辑（而不是只撤几个字）。模态对话框里的 Ctrl+Z 不受影响。
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if (event.type() == QEvent.Type.KeyPress and isinstance(watched, QWidget)
                and watched.window() is self and self.isActiveWindow()
                and QApplication.activeModalWidget() is None):
            mods = event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
                                        | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier)
            key = event.key()
            if mods == Qt.KeyboardModifier.ControlModifier:
                if key == Qt.Key.Key_Z:
                    self._undo_action()
                    return True
                if key == Qt.Key.Key_Y:
                    self._redo_action()
                    return True
            elif mods == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier) and key == Qt.Key.Key_Z:
                self._redo_action()
                return True
        return super().eventFilter(watched, event)

    def _connect_store(self) -> None:
        self.store.changed.connect(self._on_store_changed)
        self.store.selectionChanged.connect(self._on_selection_changed)
        self.store.historyChanged.connect(self._update_history_buttons)

    # ================================================================== 启动 / 载入
    def _load_templates(self) -> None:
        try:
            self.templates = self.storage.load_templates()
        except Exception as exc:
            self.storage.log(f"读取模板失败：{exc}")
            self.templates = []
        self.templates_panel.set_templates(self.templates)

    def _startup_load(self) -> None:
        draft = self.storage.load_draft()
        if draft is not None:
            self.store.load(draft, project_id=None, dirty=True, save_status="draft")
            self._startup_message = "已恢复上次未保存的草稿；保存到工程库后就能在「工程」里找到。"
        else:
            self.store.load(M.create_blank_document(), project_id=None, dirty=False, save_status="new")
        QTimer.singleShot(0, self._after_startup)

    def _after_startup(self) -> None:
        self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)
        # 首次显示时焦点链可能把长用途说明的 QLineEdit 滚到末尾；焦点离开后统一回到开头。
        self.inspector.reset_text_cursors()
        self._sync_title_field()
        self._update_ratio_button()
        self._update_save_status()
        self._update_status_left()
        self._update_history_buttons()
        if self._startup_message:
            QTimer.singleShot(450, self._show_startup_toast)

    def _show_startup_toast(self) -> None:
        message = self._startup_message
        self._startup_message = ""
        if message:
            self.show_toast(message, 4600)

    # ================================================================== Store 回调
    def _on_store_changed(self, reason: str) -> None:
        if reason == "load":
            self._sync_title_field()
            self._update_ratio_button()
            self._update_save_status()
            self._update_history_buttons()
            self._update_status_left()
            self._update_long_page_bar()
            return
        if reason in ("property", "geometry", "structure", "name", "meta-name", "layer", "restore", "all"):
            if self.store.dirty:
                if self.store.save_status != "saving" and self.store.save_status != "dirty":
                    self.store.set_persistence(save_status="dirty")
                self._schedule_autosave()
        self._sync_title_field()
        self._update_ratio_button()
        self._update_save_status()
        self._update_history_buttons()
        self._update_long_page_bar()

    def _on_selection_changed(self) -> None:
        self.templates_panel.set_selection_count(len(self.store.selection))
        self._update_status_left()
        self._update_history_buttons()
        self._update_long_page_bar()

    def _on_title_edited(self, text: str) -> None:
        self.store.live_edit(lambda doc: doc["meta"].__setitem__("name", text),
                             key="top:title", label="修改工程名称", reason="meta-name")

    def _sync_title_field(self) -> None:
        if self.title_edit.hasFocus():
            return
        value = self.store.doc["meta"].get("name", "")
        if self.title_edit.text() != value:
            self.title_edit.blockSignals(True)
            self.title_edit.setText(value)
            self.title_edit.setCursorPosition(0)
            self.title_edit.blockSignals(False)

    def _update_ratio_button(self) -> None:
        screen = self.store.doc["screen"]
        w, h = screen["width"], screen["height"]
        self.ratio_button.setText(f"{C.ratio_label(w, h)}   ·   {w} × {h}")
        self.ratio_button.setToolTip(f'{screen.get("name", "画布")}\n点击更换屏幕比例 / 分辨率 / Minecraft GUI 预设')

    def _update_status_left(self) -> None:
        ids = self.store.selection
        if not ids:
            screen = self.store.doc["screen"]
            self.status_left.setText(f'未选择 · 画布 {C.ratio_label(screen["width"], screen["height"])} · {screen["width"]} × {screen["height"]}')
        elif len(ids) == 1:
            node = self.store.node(ids[0])
            if node:
                f = node["frame"]
                extra = " · 已锁定" if node.get("locked") else (" · 已隐藏" if not node.get("visible", True) else "")
                scope = "长页内 · " if M.node_parent_id(node) else ""
                self.status_left.setText(f'已选：{scope}{node["name"]} · {f["width"]:g} × {f["height"]:g}{extra}')
        else:
            self.status_left.setText(f"已选 {len(ids)} 项 · 可整体移动 / 对齐 / 存为模板")

    def _long_page_context(self):
        """当前选中的长页或它唯一的内嵌子模块所属长页；其它选择不显示长页工作区。"""
        if len(self.store.selection) != 1:
            return None
        node = self.store.node(self.store.selection[0])
        if node is None:
            return None
        if node.get("type") == "scroll" and not node.get("parentId"):
            return node
        parent = self.store.node(M.node_parent_id(node)) if M.node_parent_id(node) else None
        return parent if parent is not None and parent.get("type") == "scroll" else None

    def _update_long_page_bar(self) -> None:
        if not hasattr(self, "long_page_bar") or not hasattr(self, "canvas"):
            return
        page = self._long_page_context()
        if page is None or self.preview_on:
            if page is None and self.canvas.scroll_edit_id:
                self.canvas.set_scroll_edit_mode(None)
            self.long_page_bar.setVisible(not self.preview_on)
            self.long_layout_button.setVisible(False)
            self.long_preview_button.setVisible(False)
            self.long_content_label.setVisible(False)
            self.long_range_label.setVisible(False)
            self.long_position_label.setVisible(False)
            if page is None:
                self.long_size_label.setText("选中长页或它的内嵌模块后，可在这里切换整页布局 / 滚动预览，并查看窗口、内容长度与滚动位置。")
                self.long_size_label.setStyleSheet("color: #91a9ad;")
                self.long_page_bar.setToolTip("长页工作区：整页布局用于摆放全部内容，滚动预览用于查看固定窗口内的滚动。")
            return
        # 条带始终占固定高度：选中/取消长页不会让画布突然缩放、位移或换原点。
        self.long_page_bar.setVisible(True)
        self.long_layout_button.setVisible(True)
        self.long_preview_button.setVisible(True)
        for lab in (self.long_content_label, self.long_range_label, self.long_position_label):
            lab.setVisible(True)
        self.long_size_label.setStyleSheet("")
        current = self.store.node(page["id"])
        f = current["frame"]
        bounds = DocumentRenderer.scroll_metrics(current["props"], QRectF(0, 0, f["width"], f["height"]),
                                                 M.scroll_children(self.store.doc, page["id"]))
        body_h = float(bounds["body"].height())
        content_h = body_h + float(bounds["auto_max_scroll"])
        fmt = lambda v: f"{round(float(v), 2):g}"
        self.long_size_label.setText(f"窗口 {fmt(f['width'])}×{fmt(f['height'])}")
        self.long_content_label.setText(f"内容 {fmt(content_h)}px")
        self.long_range_label.setText(f"可滚 {fmt(bounds['auto_max_scroll'])}px")
        self.long_position_label.setText(f"位置 {fmt(bounds['offset'])}/{fmt(bounds['max_scroll'])}")
        supported = self.canvas.scroll_edit_supported(current)
        if self.canvas.scroll_edit_id and (not supported or self.canvas.scroll_edit_id != current["id"]):
            self.canvas.set_scroll_edit_mode(None)
        layout_active = self.canvas.scroll_edit_id == current["id"]
        self.long_layout_button.setEnabled(supported)
        self.long_layout_button.setChecked(layout_active)
        self.long_preview_button.setChecked(not layout_active)
        self.long_layout_button.setToolTip(
            "整页布局需要长页不旋转。请先把外层长页的旋转角度设为 0°；滚动预览不受影响。" if not supported
            else "显示从页顶到内容底部的全部内容，可选中并布置视口外的文字和模块；不改长页尺寸，不移动页面。")
        self.long_page_bar.setToolTip(
            f"整页：完整内容高 {fmt(content_h)}px（滚到顶部时正文起点到最下方内容）。\n"
            f"固定可见窗口 {fmt(f['width'])} × {fmt(f['height'])}px；预览最多滚动 {fmt(bounds['auto_max_scroll'])}px。\n"
            "整页布局不会改动任何布局数据；在两种模式间切换也不会产生撤销步骤。")

    def _set_long_page_layout(self, enabled: bool) -> None:
        page = self._long_page_context()
        if page is None or self.preview_on:
            return
        if enabled:
            if not self.canvas.scroll_edit_supported(self.store.node(page["id"])):
                self.show_toast("请先把外层长页的旋转角度设为 0°，再进入整页布局；滚动预览仍可使用。", 4200)
                self._update_long_page_bar()
                return
            self.canvas.set_scroll_edit_mode(page["id"])
        else:
            self.canvas.set_scroll_edit_mode(None)
        self._update_long_page_bar()
        self.canvas.setFocus(Qt.FocusReason.OtherFocusReason)

    def _update_save_status(self) -> None:
        status = self.store.save_status
        mapping = {
            "saved": ("已保存到工程库", theme.ACCENT),
            "saving": ("正在保存…", theme.BLUE),
            "draft": ("草稿已自动保存", theme.GOLD),
            "dirty": ("有改动 · 即将自动保存", theme.GOLD),
            "example": ("示例 · 可直接编辑", theme.BLUE),
            "new": ("未保存到工程库", "#71858f"),
            "error": ("自动保存失败，请 Ctrl+S 重试", theme.DANGER),
        }
        text, color = mapping.get(status, (status, "#71858f"))
        auto_draft = bool(self.settings.get("autosave", True))
        if status == "dirty" and not auto_draft:
            text, color = "有改动 · 自动草稿已关闭，请 Ctrl+S 保存", theme.GOLD
        self.save_status_text.setText(text)
        save_hint = "未保存的修改会写成自动草稿。" if auto_draft else "自动草稿已关闭；正常关闭窗口仍会保留一份恢复副本。"
        self.save_status_text.setToolTip("工程保存在本地：" + str(self.storage.projects_dir) + "；" + save_hint if self.store.project_id else "点右上角「保存工程」存入本地工程库；" + save_hint)
        self.status_dot.setStyleSheet(f"background-color: {color}; border-radius: 4px; min-width: 8px; max-width: 8px; min-height: 8px; max-height: 8px;")

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.store.can_undo)
        self.redo_button.setEnabled(self.store.can_redo)
        undo_label = self.store.undo_label
        redo_label = self.store.redo_label
        self.undo_button.setToolTip(f"撤销上一步：{undo_label}（Ctrl+Z）" if undo_label
                                    else "没有可撤销的操作（Ctrl+Z）")
        self.redo_button.setToolTip(f"重做刚才撤销的操作：{redo_label}（Ctrl+Y）" if redo_label
                                    else "没有可重做的操作（Ctrl+Y）")

    def _undo_action(self) -> None:
        if QApplication.activeModalWidget() is not None:
            return
        self.canvas.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.store.undo()

    def _redo_action(self) -> None:
        if QApplication.activeModalWidget() is not None:
            return
        self.canvas.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.store.redo()

    # ================================================================== 自动保存 / 手动保存
    def _schedule_autosave(self) -> None:
        if not self.settings.get("autosave", True):
            self._autosave_timer.stop()
            return
        self._autosave_timer.start()

    def _autosave(self) -> None:
        if not self.settings.get("autosave", True) or not self.store.dirty:
            return
        if self.store.project_id:
            self._save_linked(backup=False, silent=True)
        else:
            self._write_draft(silent=True)

    def _write_draft(self, silent: bool = True) -> bool:
        try:
            self.storage.save_draft(self.store.doc)
            self.store.set_persistence(save_status="draft")
            self._update_save_status()
            return True
        except Exception as exc:
            self.storage.log(f"保存草稿失败：{exc}")
            self.store.set_persistence(save_status="error")
            self._update_save_status()
            if not silent:
                QMessageBox.warning(self, "草稿保存失败", f"无法保存自动草稿：\n{exc}")
            return False

    def _save_linked(self, *, backup: bool = False, silent: bool = True) -> bool:
        if not self.store.project_id:
            return False
        self.store.finish_edit()
        self.store.set_persistence(save_status="saving")
        self._update_save_status()
        try:
            pid = self.storage.save_project(self.store.doc, self.store.project_id, backup=backup)
        except Exception as exc:
            self.storage.log(f"保存工程失败：{exc}")
            self.store.set_persistence(save_status="error")
            self._update_save_status()
            if silent:
                self.show_toast("自动保存失败，请按 Ctrl+S 重试。", 3600)
            else:
                QMessageBox.warning(self, "保存失败", f"无法保存工程：\n{exc}")
            return False
        self.store.set_persistence(project_id=pid, dirty=False, save_status="saved")
        self.store.set_updated_at(M.now_iso())
        self._update_save_status()
        return True

    def save_project(self, as_new: bool = False) -> bool:
        self.store.finish_edit()
        if not self.store.doc["meta"].get("name", "").strip():
            self.store.mutate(lambda doc: doc["meta"].__setitem__("name", "未命名布局"),
                              "补全工程名称", reason="meta-name")
        self._autosave_timer.stop()
        self.store.set_persistence(save_status="saving")
        self._update_save_status()
        target_id = None if as_new else self.store.project_id
        try:
            pid = self.storage.save_project(self.store.doc, target_id, backup=True)
        except Exception as exc:
            self.storage.log(f"保存工程失败：{exc}")
            self.store.set_persistence(save_status="error")
            self._update_save_status()
            QMessageBox.warning(self, "保存失败", f"无法保存工程：\n{exc}")
            return False
        self.store.set_persistence(project_id=pid, dirty=False, save_status="saved")
        self.store.set_updated_at(M.now_iso())
        self.storage.clear_draft()
        self._current_example = None
        self._sync_title_field()
        self._update_save_status()
        suffix = "（副本）" if as_new else ""
        self.show_toast(f"已保存{suffix}到工程库：{self.store.doc['meta']['name']}", 3200)
        return True

    def prepare_for_update(self) -> bool:
        """自动更新重启前先把已关联工程或未入库草稿写盘，成功后才允许替换 EXE。"""
        self.store.finish_edit()
        if not self.store.dirty:
            return True
        if self.store.project_id:
            return bool(self._save_linked(backup=False, silent=True))
        try:
            self.storage.save_draft(self.store.doc)
            return True
        except Exception as exc:
            self.storage.log(f"更新前保存草稿失败：{exc}")
            return False

    def closeEvent(self, event) -> None:
        self.store.finish_edit()
        self._autosave_timer.stop()
        if self.store.dirty:
            if self.store.project_id:
                ok = self._save_linked(backup=False, silent=True)
                if not ok:
                    reply = QMessageBox.question(self, "保存失败", "关闭前自动保存失败，仍然要关闭吗？\n未保存的修改可能丢失。",
                                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                                 QMessageBox.StandardButton.No)
                    if reply != QMessageBox.StandardButton.Yes:
                        event.ignore()
                        return
            else:
                try:
                    self.storage.save_draft(self.store.doc)
                except Exception as exc:
                    self.storage.log(f"关闭时保存草稿失败：{exc}")
                    reply = QMessageBox.question(self, "草稿保存失败", "关闭前保存自动草稿失败，仍然要关闭吗？\n未保存的修改可能丢失。",
                                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                                 QMessageBox.StandardButton.No)
                    if reply != QMessageBox.StandardButton.Yes:
                        event.ignore()
                        return
        # 应用级事件过滤器（统一退回快捷键）会持有窗口引用；正常关闭时主动摘掉，
        # 避免测试反复新建主窗口或以后做多窗口时旧窗口留在事件链上。
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()
        self._update_stage_toolbar_responsive()

    def _update_stage_toolbar_responsive(self) -> None:
        """窄窗时收起装饰文字，保住「导入图片」「自定义背景」和缩放控件的完整可读。"""
        if not hasattr(self, "background_button"):
            return
        compact = self.width() < 1280
        if hasattr(self, "stage_hint"):
            self.stage_hint.setVisible(not compact)
        if hasattr(self, "long_page_title"):
            self.long_page_title.setVisible(not compact)
        # 很小窗口时隐藏文字装饰和缩放按钮组（滚轮 / Ctrl+加减 / Ctrl+0仍可用），
        # 把空间留给比例、导入图片、自定义背景、网格吸附，避免新增入口把原控件挤到裁切。
        if hasattr(self, "stage_zoom_widgets"):
            for widget in self.stage_zoom_widgets:
                widget.setVisible(not compact)
        self.background_button.setText(" 背景" if compact else " 自定义背景")

    # ================================================================== 切换工程前的保护
    def _confirm_leave_current(self) -> bool:
        self.store.finish_edit()
        if not self.store.dirty:
            return True
        if self.store.project_id:
            return self.save_project(False)
        box = QMessageBox(self)
        box.setWindowTitle("草稿还没存进工程库")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("当前有尚未保存到工程库的修改")
        box.setInformativeText("切换后，这份未保存的草稿会被新的内容替换。\n可以先保存工程，或者放弃这次修改。")
        save_btn = box.addButton("保存工程并继续", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton("放弃修改并继续", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked == save_btn:
            return self.save_project(False)
        if clicked == discard_btn:
            return True
        return False

    def _replace_document(self, doc: dict, *, project_id=None, dirty=False, save_status="new", toast_text: str = ""):
        self._set_preview(False)
        self._autosave_timer.stop()
        # 切换文档后，旧的启动 / 保存提示不应再浮在新画布上；同时取消尚未触发的启动提示。
        self._startup_message = ""
        self.toast.clear()
        self.storage.clear_draft()
        self.insert_counter = 0
        self._current_example = None
        self.store.load(doc, project_id=project_id, dirty=dirty, save_status=save_status)
        self._switch_left_tab(0)
        QTimer.singleShot(0, lambda: self.canvas.setFocus(Qt.FocusReason.OtherFocusReason))
        if toast_text:
            QTimer.singleShot(260, lambda: self.show_toast(toast_text, 3400))

    # ================================================================== 顶栏 / 左侧栏
    def _switch_left_tab(self, index: int) -> None:
        if index < 0 or index >= len(self.left_tabs):
            return
        self.left_tabs[index].setChecked(True)
        self.left_stack.setCurrentIndex(index)
        if index == 2:
            QTimer.singleShot(0, self.layers_panel._reveal_selection)

    def _show_export_menu(self) -> None:
        menu = QMenu(self)
        actions = [
            ("导出 PNG 图片（1×）", lambda: self.export_png(1)),
            ("导出 PNG 图片（2× 高清）", lambda: self.export_png(2)),
            ("导出 PNG 图片（像素风 1× · 关闭抗锯齿）", lambda: self.export_png(1, pixel=True)),
            ("导出 SVG 矢量图", self.export_svg),
            None,
            ("导出布局 JSON（.cui.json）", self.export_json),
            None,
            ("给 AI 的交接说明…（默认精简 · 省 token）", self.open_ai_dialog),
            ("复制精简 AI 交接（有选区只交选区）", self.copy_compact_ai_brief),
            ("复制完整 AI 交接说明（含 JSON）", self.copy_ai_brief),
        ]
        for item in actions:
            if item is None:
                menu.addSeparator()
                continue
            label, callback = item
            action = QAction(label, menu)
            action.triggered.connect(callback)
            menu.addAction(action)
        pos = self.export_button.mapToGlobal(QPoint(0, self.export_button.height() + 5))
        menu.exec(pos)

    def _save_quick_setting(self, key: str, value: bool) -> None:
        """工具栏的网格/吸附快速开关也属于软件偏好：立即同步到设置.json，不标脏工程。"""
        if not hasattr(self, "settings") or self.settings.get(key) == bool(value):
            return
        self.settings[key] = bool(value)
        try:
            self.storage.save_settings(self.settings)
        except OSError as exc:
            self.storage.log(f"保存软件总设置失败：{exc}")

    def _toggle_grid(self, enabled: bool) -> None:
        if hasattr(self, "canvas"):
            self.canvas.set_show_grid(bool(enabled))
        self._save_quick_setting("show_grid", bool(enabled))

    def _toggle_snap(self, enabled: bool) -> None:
        if hasattr(self, "canvas"):
            self.canvas.set_snap_enabled(bool(enabled))
        self._save_quick_setting("snap", bool(enabled))

    # ================================================================== 软件总设置
    def _apply_settings(self) -> None:
        """把已保存的软件总设置同步到当前界面（启动时/保存后立即生效，不改任何工程数据）。"""
        show_grid = bool(self.settings.get("show_grid", False))
        snap = bool(self.settings.get("snap", True))
        self.canvas.set_show_grid(show_grid)
        self.canvas.set_snap_enabled(snap)
        for button, checked in ((self.grid_button, show_grid), (self.snap_button, snap)):
            button.blockSignals(True)
            button.setChecked(checked)
            button.blockSignals(False)
        if not self.settings.get("autosave", True):
            self._autosave_timer.stop()

    def _store_settings(self, dialog: SettingsDialog) -> None:
        try:
            self.settings = self.storage.save_settings(dialog.values())
        except OSError as exc:
            QMessageBox.warning(self, "设置保存失败", f"无法保存软件总设置：\n{exc}")
            return
        self._apply_settings()
        if self.store.dirty:
            self._schedule_autosave()
        self._update_save_status()
        self.show_toast("软件总设置已保存并立即生效；下次启动继续使用。", 3600)

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._store_settings(dialog)

    def _set_preview(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.preview_on = enabled
        if self.preview_button.isChecked() != enabled:
            self.preview_button.blockSignals(True)
            self.preview_button.setChecked(enabled)
            self.preview_button.blockSignals(False)
        self.left_panel.setVisible(not enabled)
        self.inspector.setVisible(not enabled)
        self.grid_button.setEnabled(not enabled)
        self.snap_button.setEnabled(not enabled)
        if not hasattr(self, "canvas"):
            return
        self.canvas.set_preview_mode(enabled)
        if enabled:
            self.preview_button.setText(" 退出预览")
            self.preview_button.setIcon(icons.icon("eye-off", "#9cefd5", 17))
            self.preview_button.setToolTip("退出预览并回到编辑（Esc）")
        else:
            self.preview_button.setText(" 预览")
            self.preview_button.setIcon(icons.icon("play", "#a7c4c6", 17))
            self.preview_button.setToolTip("隐藏编辑界面，只看画布（Esc 退出）")
        self._update_long_page_bar()
        QTimer.singleShot(0, self.canvas.fit_to_view)

    def _handle_escape(self) -> None:
        if self.preview_on:
            self._set_preview(False)
            self.canvas.setFocus()
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
            self.canvas.setFocus()
            return
        self.canvas.clear_selection_frame()
        if self.store.selection:
            self.store.set_selection([])
        self.canvas.setFocus()

    def _on_node_double_clicked(self, node_id: str) -> None:
        if not self.preview_on:
            self.inspector.focus_primary_field()

    def show_toast(self, message: str, msec: int = 3000) -> None:
        # 任何新的操作提示都取代尚未登场的启动提示。
        self._startup_message = ""
        if hasattr(self, "toast"):
            self.toast.show_message(message, msec)

    # ================================================================== 添加模块 / 模板
    def _append_new_nodes(self, nodes: list[dict], label: str) -> None:
        if not nodes:
            return
        ids = [n["id"] for n in nodes]

        def apply(doc):
            doc["nodes"].extend(nodes)

        if self.store.mutate(apply, label, selection=ids, reason="structure"):
            QTimer.singleShot(0, lambda: self.canvas.setFocus(Qt.FocusReason.OtherFocusReason))
            extra = f" · {len(nodes)} 个模块" if len(nodes) > 1 else ""
            self.show_toast(f"已添加「{label}」{extra}" if len(nodes) == 1 else f"已添加 {len(nodes)} 个模块「{label}」")

    def _default_insert_point(self) -> QPointF:
        canvas = self.canvas
        canvas_rect = canvas._canvas_rect()
        visible = canvas_rect.intersected(QRectF(canvas.rect()))
        if visible.isEmpty():
            point = QPointF(self.store.doc["screen"]["width"] / 2.0, self.store.doc["screen"]["height"] / 2.0)
        else:
            point = canvas.widget_to_doc(visible.center())
        offset = float((self.insert_counter % 7) * 14)
        return QPointF(point.x() + offset, point.y() + offset)

    def _position_new_nodes_at(self, nodes: list[dict], drop_point: QPointF | None) -> None:
        """把新节点/整组模板的中心放到拖放的设计坐标；越界时夹回画布内，避免丢到看不见的地方。"""
        if drop_point is None or not nodes:
            return
        min_x = min(n["frame"]["x"] for n in nodes)
        min_y = min(n["frame"]["y"] for n in nodes)
        max_x = max(n["frame"]["x"] + n["frame"]["width"] for n in nodes)
        max_y = max(n["frame"]["y"] + n["frame"]["height"] for n in nodes)
        bw, bh = max_x - min_x, max_y - min_y
        sw, sh = self.store.doc["screen"]["width"], self.store.doc["screen"]["height"]
        wanted_left = float(drop_point.x()) - bw / 2
        wanted_top = float(drop_point.y()) - bh / 2
        left = max(8.0, min(wanted_left, sw - bw - 8.0)) if bw + 16 <= sw else 8.0
        top = max(8.0, min(wanted_top, sh - bh - 8.0)) if bh + 16 <= sh else 8.0
        dx, dy = left - min_x, top - min_y
        for node in nodes:
            node["frame"]["x"] = round(node["frame"]["x"] + dx)
            node["frame"]["y"] = round(node["frame"]["y"] + dy)

    def _selected_scroll_target(self) -> dict | None:
        """没有拖放落点时：若只选中一个未锁定的可见长页，把新模块加入它的当前可见正文。"""
        if len(self.store.selection) != 1:
            return None
        parent = self.store.node(self.store.selection[0])
        if parent is None or parent.get("type") != "scroll" or parent.get("locked", False) or not parent.get("visible", True):
            return None
        point = self.canvas.scroll_center_content_point(parent)
        # 阶梯错开后续插入，仍在当前可见正文内，连续添加不会完全重叠。
        step = (self.insert_counter % 5) * 12
        f = parent["frame"]
        m = DocumentRenderer.scroll_metrics(parent["props"], QRectF(0, 0, f["width"], f["height"]), M.scroll_children(self.store.doc, parent["id"]))
        point.setX(max(24.0, min(m["body"].width() - 24.0, point.x() + step)))
        point.setY(max(12.0, point.y() + step))
        return {"parent": parent, "point": point}

    def _embed_new_nodes(self, nodes: list[dict], target: dict | None) -> bool:
        """把刚实例化的普通模块挂到长页 parentId 下；长页自身/已带层级的模板不嵌套，回退为顶层插入。"""
        if not target or not nodes:
            return False
        if any(n.get("type") == "scroll" or n.get("parentId") for n in nodes):
            return False
        parent = self.store.node(target["parent"]["id"])
        if parent is None or parent.get("type") != "scroll":
            return False
        point = target["point"]
        f = parent["frame"]
        m = DocumentRenderer.scroll_metrics(parent["props"], QRectF(0, 0, f["width"], f["height"]), M.scroll_children(self.store.doc, parent["id"]))
        min_x = min(n["frame"]["x"] for n in nodes)
        min_y = min(n["frame"]["y"] for n in nodes)
        max_x = max(n["frame"]["x"] + n["frame"]["width"] for n in nodes)
        max_y = max(n["frame"]["y"] + n["frame"]["height"] for n in nodes)
        bw, bh = max_x - min_x, max_y - min_y
        body_w = m["body"].width()
        left = round(float(point.x()) - bw / 2.0)
        left = max(0, min(left, max(0, round(body_w - bw)))) if bw <= body_w else 0
        top = max(0, round(float(point.y()) - bh / 2.0))
        for node in nodes:
            node["parentId"] = parent["id"]
            node["frame"]["x"] = round(node["frame"]["x"] - min_x + left)
            node["frame"]["y"] = round(node["frame"]["y"] - min_y + top)
        return True

    def _on_library_item_dropped(self, item_id: str, widget_point: QPointF) -> None:
        if item_id in MOD.LIBRARY_ITEMS_BY_ID:
            self.add_library_item(item_id, drop_point=self.canvas.widget_to_doc(QPointF(widget_point)))

    def _on_template_dropped(self, template_id: str, widget_point: QPointF) -> None:
        self.insert_template(template_id, drop_point=self.canvas.widget_to_doc(QPointF(widget_point)))

    def _on_files_dropped(self, paths: list[str], widget_point: QPointF) -> None:
        self.import_image_paths(paths, drop_point=self.canvas.widget_to_doc(QPointF(widget_point)))

    # ------------------------------------------------------------------ 拖入到主窗口（图片）
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() and any(url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_TYPES for url in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        self.dragEnterEvent(event)

    def dropEvent(self, event) -> None:
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()] if event.mimeData().hasUrls() else []
        if paths and any(Path(path).suffix.lower() in IMAGE_TYPES for path in paths):
            event.acceptProposedAction()
            self.import_image_paths(paths)
        else:
            event.ignore()

    def add_library_item(self, item_id: str, drop_point: QPointF | None = None) -> None:
        try:
            template = MOD.build_item(item_id)
        except Exception as exc:
            QMessageBox.warning(self, "添加失败", f"无法生成模块：\n{exc}")
            return
        if not getattr(self.library_panel, "default_text_enabled", False):
            MOD.blank_library_text(template)  # v1.4.0 默认空白控件；左栏开关打开才保留示例文字
        target = self.canvas.scroll_drop_context(drop_point) if drop_point is not None else self._selected_scroll_target()
        if drop_point is None:
            drop_point = self._default_insert_point()
        new_nodes = M.instantiate_nodes(template, self.store.doc, cascade_step=self.insert_counter, center_constraints=True)
        embedded = self._embed_new_nodes(new_nodes, target)
        if not embedded:
            self._position_new_nodes_at(new_nodes, drop_point)
        self.insert_counter += 1
        label = MOD.LIBRARY_ITEMS_BY_ID.get(item_id, {}).get("label", "模块")
        if len(new_nodes) == 1:
            self.store.finish_edit()
            self.store.mutate(lambda doc: doc["nodes"].extend(new_nodes), f"添加{label}", selection=[new_nodes[0]["id"]], reason="structure")
            QTimer.singleShot(0, lambda: self.canvas.setFocus(Qt.FocusReason.OtherFocusReason))
            self.show_toast(f"已添加「{label}」到长页内，随页面一起滚动" if embedded else f"已添加「{label}」，可在右侧修改内容与外观", 3400 if embedded else 2400)
        else:
            self.store.finish_edit()
            ids = [n["id"] for n in new_nodes]
            self.store.mutate(lambda doc: doc["nodes"].extend(new_nodes), f"添加{label}", selection=ids, reason="structure")
            QTimer.singleShot(0, lambda: self.canvas.setFocus(Qt.FocusReason.OtherFocusReason))
            self.show_toast(f"已添加「{label}」到长页内：{len(new_nodes)} 个可单独修改的模块" if embedded else f"已添加「{label}」：{len(new_nodes)} 个可单独修改的模块", 3400 if embedded else 2400)

    def save_template_from_selection(self) -> None:
        self.store.finish_edit()
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        if not self.store.selection:
            self.show_toast("先在画布上选中要复用的模块（Shift 可多选）。")
            return
        nodes, bounds = M.relative_nodes(self.store.doc, self.store.selection)
        if not nodes:
            return
        default_name = f"我的组合 {len(self.templates) + 1}"
        name, ok = QInputDialog.getText(self, "存为复用模板", "给这个模板起个名字：", QLineEdit.EchoMode.Normal, default_name)
        if not ok:
            return
        name = (name or "").strip() or default_name
        try:
            self.storage.add_template(name, nodes)
            self.templates = self.storage.load_templates()
        except Exception as exc:
            QMessageBox.warning(self, "保存模板失败", f"无法写入模板库：\n{exc}")
            return
        self.templates_panel.set_templates(self.templates)
        self._switch_left_tab(1)
        self.show_toast(f"已存为模板「{name}」；在「模板」页随时插入", 3400)

    def insert_template(self, template_id: str, drop_point: QPointF | None = None) -> None:
        template = next((t for t in self.templates if t["id"] == template_id), None)
        if not template:
            return
        self.store.finish_edit()
        target = self.canvas.scroll_drop_context(drop_point) if drop_point is not None else self._selected_scroll_target()
        if drop_point is None:
            drop_point = self._default_insert_point()
        new_nodes = M.instantiate_nodes(template["nodes"], self.store.doc, cascade_step=self.insert_counter, center_constraints=True)
        embedded = self._embed_new_nodes(new_nodes, target)
        if not embedded:
            self._position_new_nodes_at(new_nodes, drop_point)
        self.insert_counter += 1
        if not new_nodes:
            return
        ids = [n["id"] for n in new_nodes]
        self.store.mutate(lambda doc: doc["nodes"].extend(new_nodes), f'插入模板「{template["name"]}」', selection=ids, reason="structure")
        self.show_toast(f'已插入模板「{template["name"]}」到长页内：{len(new_nodes)} 个模块' if embedded else f'已插入模板「{template["name"]}」：{len(new_nodes)} 个模块', 3400 if embedded else 3000)
        QTimer.singleShot(0, lambda: self.canvas.setFocus(Qt.FocusReason.OtherFocusReason))

    def rename_template(self, template_id: str) -> None:
        template = next((t for t in self.templates if t["id"] == template_id), None)
        if not template:
            return
        current = str(template.get("name", "未命名组合"))
        name, ok = QInputDialog.getText(self, "重命名模板", "给模板起个新名字：", QLineEdit.EchoMode.Normal, current)
        if not ok:
            return
        clean = (name or "").strip()[:60]
        if not clean:
            self.show_toast("模板名称不能为空，仍保留原名称。", 2600)
            return
        if clean == current:
            return
        try:
            renamed = self.storage.rename_template(template_id, clean)
            if renamed is None:
                raise ValueError("模板可能已被删除")
            self.templates = self.storage.load_templates()
            self.templates_panel.set_templates(self.templates)
        except Exception as exc:
            QMessageBox.warning(self, "重命名失败", f"无法写入模板库：\n{exc}")
            return
        self.show_toast(f'已将模板重命名为「{renamed["name"]}」', 2800)

    def delete_template(self, template_id: str) -> None:
        template = next((t for t in self.templates if t["id"] == template_id), None)
        if not template:
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除模板")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f'确定删除模板「{template["name"]}」吗？')
        box.setInformativeText("只会从「模板」页移除，不会影响已经放进画布的模块。")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.button(QMessageBox.StandardButton.Yes).setText("删除")
        box.button(QMessageBox.StandardButton.Cancel).setText("取消")
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            self.storage.delete_template(template_id)
            self.templates = self.storage.load_templates()
            self.templates_panel.set_templates(self.templates)
        except Exception as exc:
            QMessageBox.warning(self, "删除失败", str(exc))

    # ================================================================== 示例 / 工程 / 新建 / 导入
    def open_gallery(self) -> None:
        examples = self.storage.list_examples()
        if not examples:
            QMessageBox.information(self, "示例库", "示例文件暂时缺失。\n你仍然可以新建空白布局，从左侧模块开始。")
            return
        dialog = GalleryDialog(self, examples, self.storage.load_example)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.chosen:
            return
        if not self._confirm_leave_current():
            return
        try:
            doc = self.storage.load_example(dialog.chosen["file"])
        except Exception as exc:
            QMessageBox.warning(self, "载入示例失败", f"无法读取示例：\n{exc}")
            return
        self._replace_document(doc, project_id=None, dirty=False, save_status="example",
                               toast_text=f'已打开示例「{dialog.chosen.get("title", "示例")}」；改完记得点「保存工程」。')

    def open_projects_dialog(self) -> None:
        while True:
            dialog = ProjectsDialog(self, self.storage)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            action = dialog.action
            if action == "new":
                self.new_blank()
                return
            if action == "import":
                self.import_json()
                return
            if action == "open":
                pid = dialog.project_id
                if not self._confirm_leave_current():
                    continue
                try:
                    doc = self.storage.load_project(pid)
                except Exception as exc:
                    QMessageBox.warning(self, "打开失败", f"无法读取工程：\n{exc}")
                    continue
                self._replace_document(doc, project_id=pid, dirty=False, save_status="saved",
                                       toast_text=f'已打开工程「{doc["meta"]["name"]}」')
                return

    def new_blank(self) -> None:
        if not self._confirm_leave_current():
            return
        doc = M.create_blank_document()
        self._replace_document(doc, project_id=None, dirty=False, save_status="new",
                               toast_text="已新建空白画布。从左侧选模块开始布置，或点「示例」找参考。")

    def import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入布局 JSON", str(self.storage.exports_dir),
                                              "布置工坊布局 (*.json *.cui.json);;所有文件 (*.*)")
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            doc = M.normalise_document(raw)
        except (M.LayoutError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "导入失败", f"这个文件不是可用的布置工坊布局：\n{exc}")
            return
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", f"无法读取 JSON 文件：\n{exc}")
            return
        if not self._confirm_leave_current():
            return
        self._replace_document(doc, project_id=None, dirty=True, save_status="dirty",
                               toast_text=f'已导入「{doc["meta"]["name"]}」；保存后会存入你的工程库。')
        QTimer.singleShot(300, lambda: self._write_draft(silent=True))

    # ================================================================== 导出 / 复制 / AI
    def _ask_save_path(self, title: str, default_path: str, file_filter: str, must_end: str) -> str | None:
        path, _ = QFileDialog.getSaveFileName(self, title, default_path, file_filter)
        if not path:
            return None
        if not path.lower().endswith((".png", ".svg", ".json", ".md")) and must_end:
            path += must_end
        return path

    def export_png(self, scale: int = 1, *, pixel: bool = False) -> None:
        name = self.store.doc["meta"].get("name") or "未命名布局"
        suffix = ("-像素风.png" if pixel else ".png") if scale == 1 else f"@{scale}x.png"
        default_path = self.storage.default_export_file(name, suffix)
        title = "导出像素风 PNG（关闭抗锯齿）" if pixel else "导出 PNG 图片"
        path = self._ask_save_path(title, default_path, "PNG 图片 (*.png)", ".png")
        if not path:
            return
        if not path.lower().endswith(".png"):
            path += ".png"
        try:
            image = DocumentRenderer.render_to_image(self.store.doc, scale, pixel=pixel)
            ok = image.save(path, "PNG")
            if not ok:
                raise OSError("写入 PNG 失败。")
        except Exception as exc:
            self.storage.log(f"导出 PNG 失败：{exc}")
            QMessageBox.warning(self, "导出失败", f"无法导出 PNG：\n{exc}")
            return
        w, h = image.width(), image.height()
        style_label = "像素风 PNG（无抗锯齿）" if pixel else "PNG"
        self.show_toast(f"已导出{style_label}：{w} × {h} 像素 → {Path(path).name}", 3600)

    def export_svg(self) -> None:
        name = self.store.doc["meta"].get("name") or "未命名布局"
        default_path = self.storage.default_export_file(name, ".svg")
        path = self._ask_save_path("导出 SVG 矢量图", default_path, "SVG 矢量图 (*.svg)", ".svg")
        if not path:
            return
        if not path.lower().endswith(".svg"):
            path += ".svg"
        try:
            svg = DocumentRenderer.export_svg(self.store.doc)
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(svg)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", f"无法导出 SVG：\n{exc}")
            return
        self.show_toast(f"已导出 SVG 矢量图 → {Path(path).name}", 3400)

    def export_json(self) -> None:
        doc = copy.deepcopy(self.store.doc)
        doc["meta"]["updatedAt"] = M.now_iso()
        try:
            doc = M.normalise_document(doc)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", f"布局校验失败：\n{exc}")
            return
        name = doc["meta"].get("name") or "未命名布局"
        default_path = self.storage.default_export_file(name, ".cui.json")
        path = self._ask_save_path("导出布局 JSON", default_path, "布置工坊布局 (*.cui.json *.json)", ".cui.json")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".cui.json"
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=2, allow_nan=False)
                fh.write("\n")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", f"无法写入文件：\n{exc}")
            return
        self.show_toast(f"已导出布局 JSON → {Path(path).name}，可直接交给 AI 阅读", 3600)

    def open_ai_dialog(self) -> None:
        # 对话框只读且是模态的，无需复制整份工程（里面可能嵌着数MB自己的图片）。
        # 有选区时默认只交接选区及其内嵌子节点；用户仍可在窗内切回整个工程/完整版。
        dialog = AiHandoffDialog(self, self.store.doc, self.storage, selected_ids=list(self.store.selection))
        dialog.exec()

    def copy_compact_ai_brief(self) -> None:
        """省 token 的一键复制：有选区只交接选区（含内嵌子节点），否则整个工程。"""
        ids = list(self.store.selection) or None
        try:
            text = M.build_ai_compact(self.store.doc, selected_ids=ids)
        except ValueError as exc:
            self.show_toast(str(exc), 3000)
            return
        QApplication.clipboard().setText(text)
        scope = f"仅选中 {len(ids)} 个节点（含内嵌子节点）" if ids else "整个工程"
        self.show_toast(f"已复制精简 AI 交接 · {scope} · {len(text):,} 字符（无完整 JSON）", 3600)

    def copy_ai_brief(self) -> None:
        text = M.build_ai_brief(self.store.doc)
        QApplication.clipboard().setText(text)
        self.show_toast("已复制完整 AI 交接说明（Markdown + 完整 JSON）", 3200)

    def copy_json(self) -> None:
        QApplication.clipboard().setText(json.dumps(self.store.doc, ensure_ascii=False, indent=2))
        self.show_toast("已复制布局 JSON 到剪贴板", 2800)

    def show_shortcuts(self) -> None:
        ShortcutsDialog(self).exec()

    # ================================================================== 屏幕比例
    def open_screen_dialog(self) -> None:
        screen = self.store.doc["screen"]
        dialog = ScreenDialog(self, screen["width"], screen["height"])
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.chosen:
            return
        new_w, new_h, new_name = dialog.chosen
        self.store.finish_edit()
        if new_w == screen["width"] and new_h == screen["height"] and new_name == screen.get("name"):
            return
        new_doc = M.rebase_for_screen(self.store.snapshot(), new_w, new_h, new_name)

        def apply(doc):
            doc.clear()
            doc.update(new_doc)

        if self.store.mutate(apply, "调整屏幕画布", reason="all"):
            self.store.finish_edit()
            QTimer.singleShot(0, self._after_screen_change)
            self.show_toast(f"画布已切换为 {new_w} × {new_h}（{C.ratio_label(new_w, new_h)}）", 3000)

    def _after_screen_change(self) -> None:
        self.canvas.fit_to_view()
        self._update_ratio_button()
        self._update_status_left()

    # ================================================================== 属性栏命令 / 图片
    def _on_inspector_command(self, command: str) -> None:
        if command == "save_template":
            self.save_template_from_selection()
        elif command == "duplicate":
            self.canvas.setFocus()
            self.canvas.duplicate_selection()
        elif command == "delete":
            self.canvas.setFocus()
            self.canvas.delete_selected()
        elif command == "group":
            self.canvas.group_selection()
        elif command == "ungroup":
            self.canvas.ungroup_selection()
        elif command == "embed_in_scroll":
            self.canvas.show_embed_scroll_menu()
        elif command == "exit_solo":
            self.store.exit_group_member_edit()
            self.canvas.setFocus()
        elif command.startswith("edit_member:"):
            self.store.edit_group_member(command.split(":", 1)[1])
            self.canvas.setFocus()
        elif command == "layer_search":
            self._switch_left_tab(2)
            self.layers_panel.focus_search()
        elif command == "open_ai":
            self.open_ai_dialog()
        elif command == "copy_brief":
            self.copy_ai_brief()
        elif command == "copy_json":
            self.copy_json()
        elif command == "background_from_node":
            self.use_selected_image_as_background()
        elif command in ("slot_grid_col_plus", "slot_grid_row_plus", "slot_grid_reset", "slot_grid_explode"):
            self.inspector._on_slot_grid_command(command)
        elif command == "slot_grid_refresh":
            self.inspector.rebuild()

    def use_selected_image_as_background(self) -> None:
        """v1.3.0：把自己的图片层移入背景，而不是另做一个藏在后面的重复层。一次mutate、可撤销。"""
        node_id = self.inspector.current_id
        node = self.store.node(node_id) if node_id else None
        if node is None or node["type"] != "image" or not node.get("props", {}).get("src"):
            self.show_toast("请先选中一张已导入的图片层，再点「设为画布背景」。")
            return
        name = node["name"]
        src = node["props"]["src"]
        # 前景图片的显示方式/整层不透明度沿用到背景，避免换到后面突然裁切方式或浓淡变了。
        fit_map = {"contain": "contain", "cover": "cover", "fill": "stretch"}
        image_fit = fit_map.get(node["props"].get("fit", "contain"), "contain")
        try:
            image_opacity = max(0, min(100, int(round(float(node["style"].get("opacity", 100))))))
        except (TypeError, ValueError):
            image_opacity = 100
        self.store.finish_edit()

        def apply(doc):
            doc["nodes"][:] = [n for n in doc["nodes"] if n["id"] != node_id]
            bg = doc["screen"]["background"]
            bg["image"] = src
            bg["imageFit"] = image_fit
            bg["imageOpacity"] = image_opacity

        if self.store.mutate(apply, "将图片设为画布背景", selection=[], reason="structure"):
            QTimer.singleShot(60, self.inspector.reveal_background_controls)
            self.show_toast(f"已将「{name}」移到所有模块后方作为自定义背景；右侧可改显示方式、不透明度或移除，Ctrl+Z可撤销。", 4200)

    def _read_image_file(self, path: str, *, show_errors: bool = True):
        """读取/校验一张本地图片，返回(data_url, QImage)或None。对话框可弹原因；拖放批量时静默跳过。"""
        extension = Path(path).suffix.lower()
        mime = IMAGE_TYPES.get(extension)
        if not mime:
            if show_errors:
                QMessageBox.warning(self, "不支持的图片", "请选择 PNG / JPG / WebP / BMP / GIF 图片。")
            return None
        try:
            raw = Path(path).read_bytes()
        except OSError as exc:
            if show_errors:
                QMessageBox.warning(self, "读取失败", str(exc))
            return None
        if len(raw) > 6 * 1024 * 1024:
            if show_errors:
                QMessageBox.warning(self, "图片太大", "单张图片请控制在 6 MB 以内（图片会嵌入工程 JSON，太大影响打开和 AI 阅读）。")
            return None
        data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        decoded = DocumentRenderer.decode_image(data_url)
        if decoded is None or decoded.isNull():
            if show_errors:
                QMessageBox.warning(self, "图片无法解析", "这张图片可能已损坏，换一张试试。")
            return None
        return data_url, decoded

    def _new_image_item(self, path: str, data_url: str, decoded) -> dict:
        # 新建独立图片层：按原始像素尺寸摆入，过大时等比缩到画布72%内；不放大低分辨率像素画。
        item = MOD.build_item("base_image")[0]
        iw, ih = max(1, decoded.width()), max(1, decoded.height())
        sw, sh = self.store.doc["screen"]["width"], self.store.doc["screen"]["height"]
        factor = min(1.0, max(8.0, sw * 0.72) / iw, max(8.0, sh * 0.72) / ih)
        item["frame"]["width"] = max(8, round(iw * factor))
        item["frame"]["height"] = max(8, round(ih * factor))
        stem = Path(path).stem or "图片"
        item["name"] = ("导入图片 · " + stem)[:80]
        item["props"].update({"src": data_url, "alt": stem, "fit": "contain"})
        item["style"].update(CLEAR_IMAGE_STYLE)
        return item

    def import_image_paths(self, paths, *, drop_point: QPointF | None = None, show_errors: bool = False) -> int:
        """对话框/拖入共用的导入：可一次导入多张，每张是独立可选图层，一次导入只占一步撤销。"""
        loaded = []
        for raw_path in paths:
            path = str(raw_path)
            payload = self._read_image_file(path, show_errors=show_errors)
            if payload is not None:
                loaded.append((path, payload[0], payload[1]))
        if not loaded:
            if paths:
                self.show_toast("未导入：只支持 PNG / JPG / WebP / BMP / GIF 图片，单张≤6MB且需能正常解码。", 4200)
            return 0
        self.store.finish_edit()
        target = self.canvas.scroll_drop_context(drop_point) if drop_point is not None else None
        new_nodes = []
        for index, (path, data_url, decoded) in enumerate(loaded):
            item = self._new_image_item(path, data_url, decoded)
            placed = M.instantiate_nodes([item], self.store.doc, cascade_step=self.insert_counter, center_constraints=True)
            self.insert_counter += 1
            if drop_point is not None and target is None:
                # 多张一起拖入时以落点为中心扇出小错位，避免完全重叠；位置仍夹在画布内。
                self._position_new_nodes_at(placed, QPointF(float(drop_point.x()) + index * 14, float(drop_point.y()) + index * 14))
            new_nodes.extend(placed)
        embedded = self._embed_new_nodes(new_nodes, target)
        ids = [node["id"] for node in new_nodes]
        label = "导入图片" if len(new_nodes) == 1 else f"导入{len(new_nodes)}张图片"
        if not self.store.mutate(lambda doc: doc["nodes"].extend(new_nodes), label, selection=ids, reason="structure"):
            return 0
        skipped = len(paths) - len(loaded)
        if len(new_nodes) == 1:
            decoded = loaded[0][2]
            message = f"已导入 {decoded.width()}×{decoded.height()} 图片为新图层：透明底、保留原图透明/半透明通道；右侧可调大小与不透明度。"
        else:
            message = f"已导入 {len(new_nodes)} 张图片为独立图层：透明底、保留原图透明/半透明通道。"
        if skipped:
            message += f" 已跳过 {skipped} 个不支持/损坏/过大的文件。"
        if embedded:
            message = f"已把 {len(new_nodes)} 张图片放入长页内，随正文一起滚动；点选图片可调页面内坐标。" if len(new_nodes) > 1 else "已把图片放入长页内，随正文一起滚动；右侧 X/Y 是页面内容坐标。"
        self.show_toast(message, 3800)
        return len(new_nodes)

    def background_choice_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.setObjectName("backgroundChoiceMenu")
        solid = menu.addAction(icons.icon("palette", "#8ceacc", 16), "纯色背景 · 自定义颜色…")
        solid.setData("solid")
        image = menu.addAction(icons.icon("image", "#dcc8ff", 16), "图片背景 · 选择本地图片…")
        image.setData("image")
        menu.setToolTip("自定义画布背景：任意纯色，或自己的本地图片")
        return menu

    def _exec_background_menu(self, menu: QMenu):
        return menu.exec(self.background_button.mapToGlobal(QPoint(0, self.background_button.height())))

    def customize_background(self) -> None:
        menu = self.background_choice_menu()
        action = self._exec_background_menu(menu)
        if action is None:
            return
        if action.data() == "solid":
            self.choose_solid_background()
        elif action.data() == "image":
            self.pick_image("background")

    def choose_solid_background(self) -> None:
        bg = self.store.doc["screen"]["background"]
        current = parse_color(str(bg.get("from") or "#0b1118"))
        chosen = QColorDialog.getColor(current, self, "选择纯色背景 · 任意颜色与透明度",
                                       QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if chosen.isValid():
            self.set_solid_background(qcolor_to_hex(chosen))

    def set_solid_background(self, color: str) -> bool:
        color = str(color).lower()
        self.store.finish_edit()

        def apply(doc):
            bg = doc["screen"]["background"]
            bg["type"] = "solid"
            bg["from"] = color

        if not self.store.mutate(apply, f"设置自定义纯色背景 {color}", reason="property"):
            return False
        self.store.set_selection([])
        QTimer.singleShot(0, self.inspector.rebuild)
        self.show_toast(f"已设为自定义纯色背景 {color}；右侧可继续改颜色和透明度，也可叠加自定义图片。", 4200)
        return True

    def pick_image(self, target: str) -> None:
        dialog_title = {"background": "选择自定义背景图片 · 自己的本地图片", "new": "选择自己的图片 · 添加为图片层", "node": "选择自己的图片 · 更换图片层"}.get(target, "选择图片")
        path, _ = QFileDialog.getOpenFileName(self, dialog_title, "", "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;所有文件 (*.*)")
        if not path:
            return
        if target == "new":
            self.import_image_paths([path], show_errors=True)
            return
        payload = self._read_image_file(path, show_errors=True)
        if payload is None:
            return
        data_url, _decoded = payload
        self.store.finish_edit()
        if target == "node":
            node_id = self.inspector.current_id
            if not node_id:
                return

            def apply(doc):
                node = M.get_node(doc, node_id)
                if node is not None:
                    first_image = not node["props"].get("src")
                    node["props"]["src"] = data_url
                    if first_image:
                        # 原来只是空占位：第一次导入时去掉默认深底/圆角/描边，半透明 PNG 不会被裁或补底。
                        node["style"].update(CLEAR_IMAGE_STYLE)
                    if not node["props"].get("alt") or node["props"].get("alt") == "图片说明":
                        node["props"]["alt"] = Path(path).stem

            label = "导入模块图片"
        else:
            def apply(doc):
                doc["screen"]["background"]["image"] = data_url

            label = "选择背景图片"
        if self.store.mutate(apply, label, reason="property"):
            if target == "background":
                # 自己的背景已生效：切到画布设置并把右侧滚到预览/显示方式/不透明度，用户不用猜去哪里调。
                self.store.set_selection([])
                # 画布设置含条件区域（有无背景图时预览/适配控件不同），普通属性sync不会重建，必须显式rebuild。
                QTimer.singleShot(0, self.inspector.rebuild)
                # 等Qt重新布局/更新滚动范围后再定位，否则刚重建时max仍为0，会停在顶部。
                QTimer.singleShot(60, self.inspector.reveal_background_controls)
                self.show_toast("已设为自定义背景：自己的图片已嵌入工程并画在所有模块后方；右侧可改填满/完整显示/拉伸与不透明度。", 4200)
            else:
                QTimer.singleShot(0, self.inspector.rebuild)
                self.show_toast("图片已嵌入工程；保存后离线也能打开", 3200)
