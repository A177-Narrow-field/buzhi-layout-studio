# -*- coding: utf-8 -*-
"""原生画布视图（QWidget）：绘制屏幕画布、选择框、缩放手柄、参考线，处理拖动 / 缩放 / 平移。

这里不创建任何子窗口或 WebView。所有像素都由 QPainter 画在这个 QWidget 上。
"""
from __future__ import annotations

import copy
import math

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QCursor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRegion, QShortcut, QTransform)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import catalog as C
from . import model as M
from . import theme
from .library import LIBRARY_MIME, TEMPLATE_MIME
from .painting import DocumentRenderer, make_font, parse_color
from .state import EditorStore

HANDLE_DIRS = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
CORNER_HANDLES = {"nw", "ne", "se", "sw"}
MIN_SIZE = 8.0
# v1.7.1：四角向外的旋转热区是从角点沿对角线伸出的长方形（仅命中，不绘制）。
# 宽度是横向全宽；长边从角点量起；角点附近仍优先留给缩放手柄。
ROTATE_BAR_REACH = 28.0
ROTATE_BAR_WIDTH = 20.0
HANDLE_HIT_HALF = 6.5
ROTATE_CURSOR_SIZE = 32
ROTATE_CURSOR_SCALE = 0.8


class CanvasView(QWidget):
    zoomChanged = Signal(float)
    toastRequested = Signal(str)
    nodeDoubleClicked = Signal(str)
    escapePressed = Signal()
    libraryItemDropped = Signal(str, object)   # 库项 id + 画布控件坐标 QPointF
    templateDropped = Signal(str, object)      # 用户模板 id + 画布控件坐标 QPointF
    filesDropped = Signal(list, object)        # 本地文件路径列表 + 画布控件坐标 QPointF
    contextCommandRequested = Signal(str)       # 右键菜单里需要主窗口/Inspector协作的命令

    def __init__(self, store: EditorStore, parent=None):
        super().__init__(parent)
        self.store = store
        self.setObjectName("canvasView")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 220)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAcceptDrops(True)  # 图片文件、左侧模块/模板卡片可直接拖进来

        self.zoom = 1.0
        self.origin = QPointF(0, 0)
        self.fit_mode = True
        self.preview = False
        # v1.9.0：整页布局模式只投影到临时绘制文档，不改 frame.height / scrollY。
        # None=普通画布或滚动预览；设置 id=把该未旋转长页完整展开供布置内容。
        self.scroll_edit_id: str | None = None
        self._scroll_edit_view = None
        self._view_doc_cache = None
        self.show_grid = False
        self.snap_enabled = True
        self.guides: list[dict] = []
        self.marquee = None
        # v1.13.0：Alt+左键拖出的保留框（文档坐标）。松开后不消失，可拖八个手柄调整，
        # 每次都只选中被它完整包住的顶层模块/完整组合；与普通松开即消失的 marquee 分开。
        self.selection_frame: QRectF | None = None
        self._frame_selection_updating = False
        self.drag: dict | None = None
        self.space_down = False
        self._hover_handle_name = None
        self._hover_rotate_name = None
        self._rotation_cursor_cache = None
        self.clipboard: dict | None = None
        self.paste_cascade = 0

        self._nudge_timer = QTimer(self)
        self._nudge_timer.setSingleShot(True)
        self._nudge_timer.timeout.connect(self._finish_nudge)
        self._march_phase = 0
        self._march_timer = QTimer(self)
        self._march_timer.setInterval(70)
        self._march_timer.timeout.connect(self._advance_march)

        self.store.changed.connect(self._on_store_changed)
        self.store.selectionChanged.connect(self._on_selection_changed)
        self._install_shortcuts()

    # ------------------------------------------------------------------ 快捷键
    def _shortcut(self, seq: str, callback) -> None:
        shortcut = QShortcut(QKeySequence(seq), self)
        shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
        shortcut.activated.connect(callback)

    def _install_shortcuts(self) -> None:
        # Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z 由 MainWindow 统一接管（含正在输入的属性框），
        # 这样一次属性编辑或一次拖动始终只回退一步，不会只在文字框里撤几个字。
        self._shortcut("Delete", self.delete_selected)
        self._shortcut("Backspace", self.delete_selected)
        self._shortcut("Ctrl+C", self.copy_selection)
        self._shortcut("Ctrl+X", self.cut_selection)
        self._shortcut("Ctrl+V", self.paste_clipboard)
        self._shortcut("Ctrl+D", self.duplicate_selection)
        self._shortcut("Ctrl+A", self.select_all)
        self._shortcut("Ctrl+G", self.group_selection)
        self._shortcut("Ctrl+Shift+G", self.ungroup_selection)
        self._shortcut("Ctrl+F", lambda: self.contextCommandRequested.emit("layer_search"))
        self._shortcut("Ctrl+]", lambda: self.reorder_selection(1))
        self._shortcut("Ctrl+[", lambda: self.reorder_selection(-1))
        self._shortcut("Ctrl+=", lambda: self.zoom_by(1.15))
        self._shortcut("Ctrl+-", lambda: self.zoom_by(1 / 1.15))
        self._shortcut("Ctrl+0", self.fit_to_view)

    # ------------------------------------------------------------------ 视图
    def document(self) -> dict:
        return self.store.doc

    def _view_doc(self) -> dict:
        """当前画布用于绘制的文档；整页布局时仅在副本上展开长页。"""
        if not self.scroll_edit_id:
            return self.store.doc
        if self._view_doc_cache is not None:
            return self._view_doc_cache
        page = self.store.node(self.scroll_edit_id)
        if page is None or page.get("type") != "scroll" or abs(float(page.get("rotation", 0) or 0)) > 0.001:
            self.scroll_edit_id = None
            return self.store.doc
        doc = copy.deepcopy(self.store.doc)
        node = M.get_node(doc, self.scroll_edit_id)
        f = node["frame"]
        rect = QRectF(0, 0, f["width"], f["height"])
        bounds = DocumentRenderer.scroll_metrics(node["props"], rect, M.scroll_children(self.store.doc, node["id"]))
        # 多出来的 auto_max_scroll 正是固定窗口装不下的内容；加到绘制副本后整页可见。
        f["height"] = f["height"] + bounds["auto_max_scroll"]
        node["props"]["scrollY"] = 0
        node["props"].pop("scrollHold", None)
        # 小窗口时 scroll_metrics 会把超大 contentPadding 夹到 min(W,H)；展开后若用原数值，
        # 内边距会突然变大、正文列变窄重排，甚至新增高度都不够到底。冻结原始视口的有效值。
        node["props"]["contentPadding"] = bounds["pad"]
        # 整页布局不显示滚动条；保留原宽度参与布局，正文列绝不因此变宽跳字。
        for key in ("scrollbarTrack", "scrollbarThumb", "scrollbarBorder"):
            node["props"][key] = "#00000000"
        node["props"]["scrollbarBorderWidth"] = 0
        node["props"]["scrollbarThumbStyle"] = "flat"
        sw, sh = float(doc["screen"]["width"]), float(doc["screen"]["height"])
        doc["screen"]["width"] = max(sw, float(f["x"] + f["width"]) + 44.0)
        doc["screen"]["height"] = max(sh, float(f["y"] + f["height"]) + 44.0)
        self._view_doc_cache = doc
        return doc

    def _invalidate_view_doc(self) -> None:
        self._view_doc_cache = None

    def _projected_scroll_node(self, parent: dict) -> dict:
        if self.scroll_edit_id and parent.get("id") == self.scroll_edit_id:
            projected = M.get_node(self._view_doc(), parent["id"])
            if projected is not None:
                return projected
        return parent

    def scroll_edit_supported(self, node: dict | None) -> bool:
        return bool(node and node.get("type") == "scroll" and node.get("visible", True)
                    and abs(float(node.get("rotation", 0) or 0)) < 0.001)

    def set_scroll_edit_mode(self, node_id: str | None) -> bool:
        """进入/退出整页布局。只切视图，不写文档、不产生撤销步骤。"""
        self.store.finish_edit()
        if node_id and not self.scroll_edit_supported(self.store.node(node_id)):
            node_id = None
        if node_id == self.scroll_edit_id:
            return bool(node_id)
        self.drag = None
        self.guides = []
        self.marquee = None
        self.selection_frame = None
        self._hover_handle_name = None
        self._hover_rotate_name = None
        if self.scroll_edit_id:
            self.scroll_edit_id = None
            self._invalidate_view_doc()
            self._restore_scroll_edit_view()
            self._set_default_cursor()
            self.update()
            return False
        if not node_id:
            return False
        self.scroll_edit_id = node_id
        self._scroll_edit_view = {"zoom": self.zoom, "origin": QPointF(self.origin), "fit": self.fit_mode}
        self._invalidate_view_doc()
        self._fit_scroll_edit_page(node_id)
        self._set_default_cursor()
        self.update()
        return True

    def _restore_scroll_edit_view(self) -> None:
        old = self._scroll_edit_view
        self._scroll_edit_view = None
        if old is None:
            return
        self.fit_mode = bool(old["fit"])
        if self.fit_mode:
            # 整页布局期间窗口可能改过大小；重新按当前画布适配，不能恢复旧尺寸的数值。
            self.fit_to_view()
        else:
            self.zoom, self.origin = old["zoom"], QPointF(old["origin"])
            self._clamp_origin()
            self.zoomChanged.emit(self.zoom)
            self.update()

    def _fit_scroll_edit_page(self, node_id: str) -> None:
        """整页布局进入时把完整长页（含视口外内容）放入视图，而不是只适应原始屏幕。"""
        projected = M.get_node(self._view_doc(), node_id)
        if projected is None:
            return
        f = projected["frame"]
        margin_x, margin_y = 48.0, 52.0
        avail_w = max(120.0, self.width() - margin_x * 2)
        avail_h = max(100.0, self.height() - margin_y * 2 - 30.0)
        self.zoom = max(0.1, min(2.0, min(avail_w / max(1.0, f["width"]), avail_h / max(1.0, f["height"]))))
        cx, cy = f["x"] + f["width"] / 2.0, f["y"] + f["height"] / 2.0
        self.origin = QPointF(self.width() / 2.0 - cx * self.zoom, self.height() / 2.0 - cy * self.zoom)
        self.fit_mode = True
        self.zoomChanged.emit(self.zoom)
        self.update()

    def _canvas_rect(self) -> QRectF:
        screen = self._view_doc()["screen"]
        return QRectF(self.origin.x(), self.origin.y(), screen["width"] * self.zoom, screen["height"] * self.zoom)

    # ------------------------------------------------------------------ 拖入（图片文件 / 库模块 / 模板）
    @staticmethod
    def _is_image_drop_path(path: str) -> bool:
        return path.lower().rsplit(".", 1)[-1] in {"png", "jpg", "jpeg", "webp", "bmp", "gif"} if "." in path else False

    def _accept_drag_payload(self, mime) -> bool:
        """只接受本软件卡片MIME或至少一个本地图片；普通文本/工程JSON不乱接。"""
        if mime.hasFormat(LIBRARY_MIME) or mime.hasFormat(TEMPLATE_MIME):
            return True
        if mime.hasUrls():
            return any(url.isLocalFile() and self._is_image_drop_path(url.toLocalFile()) for url in mime.urls())
        return False

    def dragEnterEvent(self, event) -> None:
        if self._accept_drag_payload(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._accept_drag_payload(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        point = QPointF(event.position())
        if mime.hasFormat(LIBRARY_MIME):
            item_id = bytes(mime.data(LIBRARY_MIME)).decode("utf-8", "replace").strip()
            if item_id:
                self.libraryItemDropped.emit(item_id, point)
                event.acceptProposedAction()
                return
        if mime.hasFormat(TEMPLATE_MIME):
            template_id = bytes(mime.data(TEMPLATE_MIME)).decode("utf-8", "replace").strip()
            if template_id:
                self.templateDropped.emit(template_id, point)
                event.acceptProposedAction()
                return
        if mime.hasUrls():
            paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
            if any(self._is_image_drop_path(path) for path in paths):
                self.filesDropped.emit(paths, point)
                event.acceptProposedAction()
                return
        event.ignore()

    def doc_to_widget(self, point: QPointF) -> QPointF:
        return QPointF(self.origin.x() + point.x() * self.zoom, self.origin.y() + point.y() * self.zoom)

    def widget_to_doc(self, point: QPointF) -> QPointF:
        return QPointF((point.x() - self.origin.x()) / self.zoom, (point.y() - self.origin.y()) / self.zoom)

    def frame_to_widget(self, frame: dict) -> QRectF:
        return QRectF(self.origin.x() + frame["x"] * self.zoom, self.origin.y() + frame["y"] * self.zoom,
                      frame["width"] * self.zoom, frame["height"] * self.zoom)

    # ------------------------------------------------------------------ 内嵌长页的几何桥接
    def _parent_of(self, node: dict | None):
        parent_id = M.node_parent_id(node)
        return self.store.node(parent_id) if parent_id else None

    def _children_of(self, parent: dict) -> list[dict]:
        return M.scroll_children(self.store.doc, parent["id"])

    def _point_in_node_local(self, node: dict, doc_point: QPointF) -> QPointF | None:
        """把画布设计坐标投到顶层节点自身未旋转的局部坐标；不在外框内返回 None。"""
        f = node["frame"]
        cx, cy = f["x"] + f["width"] / 2.0, f["y"] + f["height"] / 2.0
        dx, dy = doc_point.x() - cx, doc_point.y() - cy
        angle = float(node.get("rotation", 0) or 0)
        if angle:
            rad = math.radians(angle)
            dx, dy = dx * math.cos(rad) + dy * math.sin(rad), -dx * math.sin(rad) + dy * math.cos(rad)
        lx, ly = cx + dx, cy + dy
        if f["x"] <= lx <= f["x"] + f["width"] and f["y"] <= ly <= f["y"] + f["height"]:
            return QPointF(lx, ly)
        return None

    def _child_content_point(self, parent: dict, doc_point: QPointF) -> QPointF | None:
        """设计坐标 → 长页正文内容坐标（已含当前滚动偏移），含父长页旋转的逆变换。"""
        # 命中必须用绘制投影：整页布局里正文在原始 frame 下方仍然存在，才能在那里拖放。
        projected = self._projected_scroll_node(parent)
        local = self._point_in_node_local(projected, doc_point)
        if local is None:
            return None
        f = projected["frame"]
        pf = QRectF(0, 0, f["width"], f["height"])
        m = DocumentRenderer.scroll_metrics(projected["props"], pf, self._children_of(parent))
        px, py = local.x() - f["x"], local.y() - f["y"]
        if not m["body"].contains(QPointF(px, py)):
            return None
        return QPointF(px - m["body"].left(), py - m["body"].top() + m["offset"])

    def _hold_embedded_scroll(self, doc: dict, parent_id: str) -> None:
        """嵌入模块几何编辑让内容变短时，暂存当前滚动位置以内的底部范围。"""
        parent = M.get_node(doc, parent_id)
        if parent is None or parent.get("type") != "scroll":
            return
        props = parent["props"]
        try:
            raw = max(0.0, float(props.get("scrollY", 0) or 0))
        except (TypeError, ValueError):
            return
        if raw <= 0:
            return
        probe = dict(props)
        probe.pop("scrollHold", None)
        f = parent["frame"]
        metrics = DocumentRenderer.scroll_metrics(probe, QRectF(0, 0, f["width"], f["height"]),
                                                   M.scroll_children(doc, parent_id))
        if raw > metrics["auto_max_scroll"] + 0.01:
            props["scrollHold"] = round(max(raw, float(props.get("scrollHold", 0) or 0)), 2)

    def _scroll_widget_repaint_rect(self, parent: dict):
        """滚动只改一张长页正文，重绘该页区域即可，避免复杂工程每次滚轮都全画布重画。"""
        if self.scroll_edit_id and parent.get("id") == self.scroll_edit_id:
            return self.rect()
        f = parent["frame"]
        rect = self._scroll_widget_transform(parent).mapRect(QRectF(0, 0, f["width"], f["height"]))
        return rect.adjusted(-3, -3, 3, 3).toAlignedRect().intersected(self.rect())

    def _scroll_widget_transform(self, parent: dict) -> QTransform:
        """父长页未旋转的局部坐标 (0..w, 0..h) → 控件像素坐标。"""
        f = parent["frame"]
        t = QTransform()
        t.translate(self.origin.x(), self.origin.y())
        t.scale(self.zoom, self.zoom)
        t.translate(float(f["x"]), float(f["y"]))
        angle = float(parent.get("rotation", 0) or 0)
        if angle:
            t.translate(f["width"] / 2.0, f["height"] / 2.0)
            t.rotate(angle)
            t.translate(-f["width"] / 2.0, -f["height"] / 2.0)
        return t

    def _child_widget_transform(self, node: dict) -> QTransform | None:
        """内嵌模块自身未旋转局部坐标 (0..w, 0..h) → 控件像素坐标，含父长页旋转、滚动和子旋转。"""
        parent = self._parent_of(node)
        if parent is None:
            return None
        t = self._scroll_widget_transform(parent)
        projected = self._projected_scroll_node(parent)
        pf = projected["frame"]
        m = DocumentRenderer.scroll_metrics(projected["props"], QRectF(0, 0, pf["width"], pf["height"]), self._children_of(parent))
        f = node["frame"]
        t.translate(m["body"].left() + float(f["x"]), m["body"].top() - m["offset"] + float(f["y"]))
        angle = float(node.get("rotation", 0) or 0)
        if angle:
            t.translate(f["width"] / 2.0, f["height"] / 2.0)
            t.rotate(angle)
            t.translate(-f["width"] / 2.0, -f["height"] / 2.0)
        return t

    def _child_widget_polygon(self, node: dict) -> QPolygonF:
        t = self._child_widget_transform(node)
        f = node["frame"]
        if t is None:
            return QPolygonF(self.frame_to_widget(f))
        return t.map(QPolygonF([QPointF(0, 0), QPointF(f["width"], 0), QPointF(f["width"], f["height"]), QPointF(0, f["height"])]))

    def _scroll_body_widget_path(self, parent: dict) -> QPainterPath:
        projected = self._projected_scroll_node(parent)
        pf = projected["frame"]
        m = DocumentRenderer.scroll_metrics(projected["props"], QRectF(0, 0, pf["width"], pf["height"]), self._children_of(parent))
        body = m["body"]
        t = self._scroll_widget_transform(parent)
        polygon = t.map(QPolygonF([body.topLeft(), body.topRight(), body.bottomRight(), body.bottomLeft()]))
        path = QPainterPath()
        path.addPolygon(polygon)
        path.closeSubpath()
        return path

    def _node_center_widget(self, node: dict) -> QPointF:
        t = self._child_widget_transform(node)
        f = node["frame"]
        return t.map(QPointF(f["width"] / 2.0, f["height"] / 2.0)) if t is not None else self.frame_to_widget(f).center()

    def _clamp_origin(self) -> None:
        screen = self._view_doc()["screen"]
        cw = screen["width"] * self.zoom
        ch = screen["height"] * self.zoom
        margin = 72.0
        min_x, max_x = margin - cw, max(margin, self.width() - margin)
        min_y, max_y = margin - ch, max(margin, self.height() - margin)
        self.origin.setX(max(min_x, min(max_x, self.origin.x())))
        self.origin.setY(max(min_y, min(max_y, self.origin.y())))

    def fit_to_view(self) -> None:
        screen = self._view_doc()["screen"]
        sw = float(screen["width"])
        sh = float(screen["height"])
        avail_w = max(120.0, self.width() - 104.0)
        avail_h = max(100.0, self.height() - 104.0)
        self.zoom = max(0.1, min(4.0, min(avail_w / sw, avail_h / sh)))
        self.origin = QPointF((self.width() - sw * self.zoom) / 2.0, (self.height() - sh * self.zoom) / 2.0)
        self.fit_mode = True
        self.zoomChanged.emit(self.zoom)
        self.update()

    def set_zoom(self, new_zoom: float, anchor: QPointF | None = None, *, fit_mode: bool = False) -> None:
        new_zoom = max(0.1, min(4.0, float(new_zoom)))
        if abs(new_zoom - self.zoom) < 0.0001:
            return
        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        anchor_doc = self.widget_to_doc(anchor)
        self.zoom = new_zoom
        self.origin = QPointF(anchor.x() - anchor_doc.x() * new_zoom, anchor.y() - anchor_doc.y() * new_zoom)
        self.fit_mode = fit_mode
        self._clamp_origin()
        self.zoomChanged.emit(self.zoom)
        self.update()

    def zoom_by(self, factor: float) -> None:
        self.set_zoom(self.zoom * factor)

    def _on_selection_changed(self) -> None:
        # 外部选择变化（点图层、Inspector、撤销、粘贴等）不再代表这个保留框的范围：
        # 自动收起框，避免框内显示旧范围却选中了别的模块。拖动框/手柄时由 guard 放行。
        if self.selection_frame is not None and not self._frame_selection_updating:
            self.selection_frame = None
            self._hover_handle_name = None
        self._sync_march()
        self.update()

    def _sync_march(self) -> None:
        active = bool(self.isVisible() and not self.preview
                      and (len(self.store.selection) > 1 or self.marquee is not None or self.selection_frame is not None))
        if active:
            if not self._march_timer.isActive():
                self._march_timer.start()
        else:
            if self._march_timer.isActive():
                self._march_timer.stop()
            self._march_phase = 0

    def _march_region(self):
        region = QRegion()
        if len(self.store.selection) > 1:
            for node_id in self.store.selection:
                node = self.store.node(node_id)
                if node is None:
                    continue
                bounds = M.selection_bounds(self.store.doc, [node_id])
                if not bounds:
                    continue
                local = self.frame_to_widget(bounds)
                outer = local.adjusted(-3, -3, 3, 3).toAlignedRect().intersected(self.rect())
                if outer.isEmpty():
                    continue
                if float(node.get("rotation", 0) or 0):
                    region = region.united(QRegion(outer))
                    continue
                inner = local.adjusted(3, 3, -3, -3).toAlignedRect()
                ring = QRegion(outer)
                if not inner.isEmpty():
                    ring = ring.subtracted(QRegion(inner))
                region = region.united(ring if not ring.isEmpty() else QRegion(outer))
        if self.marquee is not None:
            r = self.marquee
            box = QRectF(self.origin.x() + r.x() * self.zoom, self.origin.y() + r.y() * self.zoom,
                         r.width() * self.zoom, r.height() * self.zoom).adjusted(-4, -4, 4, 4)
            region = region.united(QRegion(box.toAlignedRect().intersected(self.rect())))
        if self.selection_frame is not None:
            box = self._selection_frame_widget_rect().adjusted(-8, -8, 8, 8)
            region = region.united(QRegion(box.toAlignedRect().intersected(self.rect())))
        return region

    def _advance_march(self) -> None:
        if self.preview or (len(self.store.selection) < 2 and self.marquee is None and self.selection_frame is None):
            self._sync_march()
            return
        self._march_phase = (self._march_phase + 1) % 12
        region = self._march_region()
        if not region.isEmpty():
            self.update(region)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_march()

    def hideEvent(self, event) -> None:
        self._march_timer.stop()
        self._march_phase = 0
        super().hideEvent(event)

    def set_preview_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled and self.scroll_edit_id:
            self.set_scroll_edit_mode(None)
        self.preview = enabled
        if self.preview:
            self.store.finish_edit()
            self.drag = None
            self.guides = []
            self.marquee = None
            self.selection_frame = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.fit_to_view()
        else:
            self._set_default_cursor()
        self._sync_march()
        self.update()

    def set_show_grid(self, enabled: bool) -> None:
        self.show_grid = bool(enabled)
        self.update()

    def set_snap_enabled(self, enabled: bool) -> None:
        self.snap_enabled = bool(enabled)

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        # 舞台背景：深墨蓝渐变 + 非常淡的小点
        bg = QLinearGradient(0, 0, 0, self.height())
        bg.setColorAt(0.0, QColor("#0b1016"))
        bg.setColorAt(1.0, QColor("#0a0e13"))
        painter.fillRect(self.rect(), bg)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#17212b"))
        step = 26
        for y in range(14, self.height(), step):
            for x in range(14, self.width(), step):
                painter.drawRect(x, y, 2, 2)

        view_doc = self._view_doc()
        screen = view_doc["screen"]
        canvas_rect = self._canvas_rect()

        # 画布外侧的柔和投影
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(12, 0, -1):
            painter.setBrush(QColor(0, 0, 0, 9))
            shadow_rect = canvas_rect.adjusted(-i * 0.7, i * 0.2 + 4, i * 0.7, i * 0.75 + 4)
            painter.drawRoundedRect(shadow_rect, 5 + i * 0.3, 5 + i * 0.3)

        clip = QPainterPath()
        clip.addRoundedRect(canvas_rect, 4, 4)
        painter.save()
        painter.setClipPath(clip)

        # 透明背景用棋盘格提示
        if screen["background"].get("type") == "transparent":
            base = QColor("#1a2530")
            tile = QColor("#243340")
            painter.fillRect(canvas_rect, base)
            tile_size = 11
            cols = int(math.ceil(canvas_rect.width() / tile_size))
            rows = int(math.ceil(canvas_rect.height() / tile_size))
            for row in range(rows):
                for col in range(cols):
                    if (row + col) % 2 == 0:
                        painter.fillRect(QRectF(canvas_rect.left() + col * tile_size, canvas_rect.top() + row * tile_size, tile_size, tile_size), tile)
        else:
            painter.fillRect(canvas_rect, QColor("#0b1118"))

        # 文档坐标系：背景 + 所有模块
        painter.save()
        painter.translate(self.origin)
        painter.scale(self.zoom, self.zoom)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        DocumentRenderer.paint_document(painter, view_doc, background=True, only_visible=True)

        # 网格
        if self.show_grid and not self.preview:
            grid = float(screen.get("grid", 8) or 8)
            if grid * self.zoom >= 5.0:
                bg_from = screen["background"].get("from", "#000000")
                lum = 0.299 * parse_color(bg_from).red() + 0.587 * parse_color(bg_from).green() + 0.114 * parse_color(bg_from).blue()
                transparent = screen["background"].get("type") == "transparent"
                line_color = QColor(255, 255, 255, 17) if (transparent or lum < 120) else QColor(10, 20, 25, 24)
                pen = QPen(line_color, 1.0)
                pen.setCosmetic(True)
                painter.setPen(pen)
                x = grid
                w, h = float(screen["width"]), float(screen["height"])
                while x < w - 0.001:
                    painter.drawLine(QPointF(x, 0), QPointF(x, h))
                    x += grid
                y = grid
                while y < h - 0.001:
                    painter.drawLine(QPointF(0, y), QPointF(w, y))
                    y += grid
        painter.restore()
        painter.restore()  # clip
        self._paint_scroll_edit_guides(painter)

        # 选择框 / 手柄 / 参考线 / 框选 —— 屏幕坐标绘制，保持线条粗细稳定
        self._paint_selection(painter, canvas_rect)

        # 空画布提示：若已设置自定义背景图片，先让用户看清自己的背景，不用大提示卡遮住预览。
        if not self.store.doc["nodes"] and not self.store.doc["screen"]["background"].get("image"):
            self._paint_empty_hint(painter, canvas_rect)

        painter.end()

    def _paint_scroll_edit_guides(self, painter: QPainter) -> None:
        """整页布局里用实际像素标出固定可见窗口、视口外内容和整页下边界。"""
        if not self.scroll_edit_id or self.preview:
            return
        page = self.store.node(self.scroll_edit_id)
        projected = M.get_node(self._view_doc(), self.scroll_edit_id)
        if page is None or projected is None:
            return
        f, full = page["frame"], projected["frame"]
        t = self._scroll_widget_transform(page)
        window = t.mapRect(QRectF(0, 0, f["width"], f["height"]))
        whole = t.mapRect(QRectF(0, 0, full["width"], full["height"]))
        extra = max(0.0, float(full["height"] - f["height"]))
        accent = QColor("#74e2bd")
        if extra > 0.5:
            outside = QRectF(whole.left(), window.bottom(), whole.width(), extra * self.zoom)
            painter.save()
            painter.setClipRect(t.mapRect(QRectF(5, f["height"], f["width"] - 10, extra)), Qt.ClipOperation.IntersectClip)
            painter.fillRect(outside, QColor(53, 157, 137, 20))
            painter.setPen(QPen(QColor(105, 211, 187, 38), 1))
            step = 18
            start = outside.left() - outside.height()
            while start < outside.right():
                painter.drawLine(QPointF(start, outside.bottom()), QPointF(start + outside.height(), outside.top()))
                start += step
            painter.restore()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(accent, 2.0)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(window)
        if extra > 0.5:
            painter.setPen(QPen(QColor("#a9f5df"), 1.4, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(whole.left(), whole.bottom()), QPointF(whole.right(), whole.bottom()))
        painter.setFont(make_font(11, "sans", 600))
        fm = painter.fontMetrics()

        def badge(text, x, y, bg, fg):
            width = fm.horizontalAdvance(text) + 16
            rect = QRectF(max(4.0, min(self.width() - width - 4.0, x)), max(4.0, y), width, 24)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 5, 5)
            painter.setPen(fg)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)

        badge(f"可见窗口  {f['width']:g} × {f['height']:g}", window.left(), window.top() - 28,
              QColor("#123a31"), QColor("#9cf6dc"))
        if extra > 0.5:
            badge(f"视口外内容 · 预览时滚动查看", window.left(), window.bottom() + 7,
                  QColor(22, 44, 45, 238), QColor("#cdebe5"))
            badge(f"整页全长  {full['height']:g}px", whole.left(), whole.bottom() - 29,
                  QColor("#123a31"), QColor("#9cf6dc"))
        painter.restore()

    def _selection_units(self, nodes: list[dict]) -> list[tuple[str | None, list[dict]]]:
        """把选区拆成选择单位：组合是整组一个单位，普通模块各自一个单位。"""
        grouped: dict[str, list[dict]] = {}
        units: list[tuple[str | None, list[dict]]] = []
        for node in nodes:
            group_id = node.get("groupId")
            if group_id:
                if group_id not in grouped:
                    grouped[group_id] = []
                    units.append((group_id, grouped[group_id]))
                grouped[group_id].append(node)
            else:
                units.append((None, [node]))
        return units

    def _group_widget_rect(self, nodes: list[dict]) -> QRectF:
        """组合所有成员的屏幕外接框；旋转/内嵌成员都取其控件坐标外接框的并集。"""
        parent = self._parent_of(nodes[0])
        if parent is not None:
            rect = self._child_widget_polygon(nodes[0]).boundingRect()
            for node in nodes[1:]:
                rect = rect.united(self._child_widget_polygon(node).boundingRect())
            return rect
        points = [self.doc_to_widget(QPointF(x, y)) for node in nodes
                  for x, y in M.rotated_corners(node["frame"], node.get("rotation", 0))]
        xs = [point.x() for point in points]
        ys = [point.y() for point in points]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def _paint_selection(self, painter: QPainter, canvas_rect: QRectF) -> None:
        if self.preview:
            return
        nodes = self.store.selected_nodes()
        if nodes:
            accent = QColor(theme.ACCENT)
            multi = len(nodes) > 1
            units = self._selection_units(nodes)
            for group_id, unit in units:
                if group_id and len(unit) > 1:
                    # 组合是一个选择单位：只画包住全部成员的一个外框，不再逐个成员描边。
                    rect = self._group_widget_rect(unit)
                    parent = self._parent_of(unit[0])
                    hidden = any(not n.get("visible", True) for n in unit)
                    locked = any(n.get("locked", False) for n in unit)
                    painter.save()
                    if parent is not None:
                        painter.setClipPath(self._scroll_body_widget_path(parent), Qt.ClipOperation.IntersectClip)
                    if hidden:
                        pen = QPen(QColor(130, 150, 160, 170), 1.3, Qt.PenStyle.DashLine)
                    elif locked:
                        pen = QPen(QColor(theme.GOLD), 1.7, Qt.PenStyle.DashLine)
                    else:
                        pen = QPen(accent, 1.9)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(rect.adjusted(-1.5, -1.5, 1.5, 1.5))
                    painter.restore()
                    continue
                for node in unit:
                    rect = self.frame_to_widget(node["frame"])
                    hidden = not node.get("visible", True)
                    locked = node.get("locked", False)
                    parent = self._parent_of(node)
                    painter.save()
                    if parent is not None:
                        # 内嵌模块的选框/手柄只能出现在父长页的可见正文视口内，随滚动一起被裁切。
                        painter.setClipPath(self._scroll_body_widget_path(parent), Qt.ClipOperation.IntersectClip)
                    if hidden:
                        color = QColor(130, 150, 160, 170)
                        pen = QPen(color, 1.2, Qt.PenStyle.DashLine)
                    elif locked:
                        color = QColor(theme.GOLD)
                        pen = QPen(color, 1.5, Qt.PenStyle.DashLine)
                    elif multi:
                        color = QColor("#1d6559")
                        pen = QPen(color, 1.7)
                    else:
                        color = accent
                        pen = QPen(color, 1.5)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    angle = float(node.get("rotation", 0) or 0)
                    if parent is not None:
                        polygon = self._child_widget_polygon(node)
                        painter.drawPolygon(polygon)
                        if multi and not hidden and not locked:
                            flow = QPen(QColor("#a6ffe6"), 1.7, Qt.PenStyle.CustomDashLine)
                            flow.setDashPattern([6.0, 6.0])
                            flow.setDashOffset(-self._march_phase)
                            flow.setCosmetic(True)
                            painter.setPen(flow)
                            painter.drawPolygon(polygon)
                    elif angle:
                        painter.save()
                        painter.translate(rect.center())
                        painter.rotate(angle)
                        local = QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height())
                        painter.drawRect(local)
                        if multi and not hidden and not locked:
                            flow = QPen(QColor("#a6ffe6"), 1.7, Qt.PenStyle.CustomDashLine)
                            flow.setDashPattern([6.0, 6.0])
                            flow.setDashOffset(-self._march_phase)
                            flow.setCosmetic(True)
                            painter.setPen(flow)
                            painter.drawRect(local)
                        painter.restore()
                    else:
                        painter.drawRect(rect)
                        if multi and not hidden and not locked:
                            flow = QPen(QColor("#a6ffe6"), 1.7, Qt.PenStyle.CustomDashLine)
                            flow.setDashPattern([6.0, 6.0])
                            flow.setDashOffset(-self._march_phase)
                            flow.setCosmetic(True)
                            painter.setPen(flow)
                            painter.drawRect(rect)
                    if (len(nodes) == 1 and self.selection_frame is None
                            and node.get("visible", True) and not node.get("locked", False)):
                        self._paint_handles(painter, node)
                    painter.restore()

        # 拖动时的对齐参考线
        if self.guides:
            pen = QPen(QColor("#f6c96e"), 1.0)
            pen.setCosmetic(True)
            painter.setPen(pen)
            for guide in self.guides:
                if guide["axis"] == "x":
                    wx = self.origin.x() + guide["pos"] * self.zoom
                    painter.drawLine(QPointF(wx, canvas_rect.top()), QPointF(wx, canvas_rect.bottom()))
                else:
                    wy = self.origin.y() + guide["pos"] * self.zoom
                    painter.drawLine(QPointF(canvas_rect.left(), wy), QPointF(canvas_rect.right(), wy))

        if self.marquee is not None:
            r = self.marquee
            wr = QRectF(self.origin.x() + r.x() * self.zoom, self.origin.y() + r.y() * self.zoom,
                        r.width() * self.zoom, r.height() * self.zoom)
            pen = QPen(QColor("#9aefd2"), 1.4, Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([5.0, 4.0])
            pen.setDashOffset(-self._march_phase)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(116, 226, 189, 30))
            painter.drawRect(wr)

        if self.selection_frame is not None:
            wr = self._selection_frame_widget_rect()
            pen = QPen(QColor("#8ceacc"), 1.6, Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([6.0, 4.0])
            pen.setDashOffset(-self._march_phase)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor(116, 226, 189, 24))
            painter.drawRect(wr)
            hover = (self.drag.get("handle") if self.drag and self.drag.get("mode") == "frame_resize"
                     else self._hover_handle())
            for direction, center in self._selection_frame_handle_centers().items():
                painter.setPen(QPen(QColor("#0c2822"), 1.4))
                painter.setBrush(QColor(theme.ACCENT_HOVER if direction == hover else "#f1fff9"))
                painter.drawRoundedRect(QRectF(center.x() - 4.5, center.y() - 4.5, 9.0, 9.0), 2.0, 2.0)

    def _paint_handles(self, painter: QPainter, node: dict) -> None:
        centers = self._handle_centers(node)
        hover = self.drag.get("handle") if self.drag and self.drag.get("mode") == "resize" else None
        painter.setPen(QPen(QColor("#0c2822"), 1.4))
        for direction, center in centers.items():
            hovered = direction == hover or self._hover_handle() == direction
            painter.setBrush(QColor(theme.ACCENT_HOVER if hovered else "#f1fff9"))
            painter.drawRoundedRect(QRectF(center.x() - 4.2, center.y() - 4.2, 8.4, 8.4), 2.0, 2.0)

    def _paint_empty_hint(self, painter: QPainter, canvas_rect: QRectF) -> None:
        if canvas_rect.width() < 280 or canvas_rect.height() < 180:
            return
        card_w = min(460.0, canvas_rect.width() - 40)
        card_h = 128.0
        card = QRectF(canvas_rect.center().x() - card_w / 2, canvas_rect.center().y() - card_h / 2, card_w, card_h)
        painter.setPen(QPen(QColor("#304553"), 1.0))
        painter.setBrush(QColor(10, 17, 25, 225))
        painter.drawRoundedRect(card, 14, 14)
        painter.setFont(make_font(17, "sans", 700))
        painter.setPen(QColor("#eef5f1"))
        painter.drawText(QRectF(card.left() + 12, card.top() + 24, card.width() - 24, 28),
                         int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter), "画布还是空的")
        painter.setFont(make_font(12, "sans", 400))
        painter.setPen(QColor("#93a9ac"))
        painter.drawText(QRectF(card.left() + 20, card.top() + 61, card.width() - 40, 44),
                         int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
                         "从左侧「模块」添加面板、按钮或组合模块\n也可以点顶部「示例」，挑一份现成布局开始改")

    # ------------------------------------------------------------------ 几何辅助
    def _handle_centers(self, node: dict) -> dict[str, QPointF]:
        child_transform = self._child_widget_transform(node)
        if child_transform is not None:
            w, h = float(node["frame"]["width"]), float(node["frame"]["height"])
            return {name: child_transform.map(pt) for name, pt in {
                "nw": QPointF(0, 0), "n": QPointF(w / 2.0, 0), "ne": QPointF(w, 0), "e": QPointF(w, h / 2.0),
                "se": QPointF(w, h), "s": QPointF(w / 2.0, h), "sw": QPointF(0, h), "w": QPointF(0, h / 2.0),
            }.items()}
        r = self.frame_to_widget(node["frame"])
        cx, cy = r.center().x(), r.center().y()
        points = {
            "nw": QPointF(r.left(), r.top()), "n": QPointF(cx, r.top()), "ne": QPointF(r.right(), r.top()),
            "e": QPointF(r.right(), cy), "se": QPointF(r.right(), r.bottom()), "s": QPointF(cx, r.bottom()),
            "sw": QPointF(r.left(), r.bottom()), "w": QPointF(r.left(), cy),
        }
        angle = float(node.get("rotation", 0) or 0)
        if not angle:
            return points
        rad = math.radians(angle)
        cos, sin = math.cos(rad), math.sin(rad)
        return {name: QPointF(cx + (p.x() - cx) * cos - (p.y() - cy) * sin,
                              cy + (p.x() - cx) * sin + (p.y() - cy) * cos) for name, p in points.items()}

    def _hover_handle(self):
        return getattr(self, "_hover_handle_name", None)

    def _handle_at(self, pos: QPointF):
        if self.preview or self.selection_frame is not None:
            return None
        nodes = self.store.selected_nodes()
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if not node.get("visible", True) or node.get("locked", False):
            return None
        for direction, center in self._handle_centers(node).items():
            if abs(pos.x() - center.x()) <= 6.5 and abs(pos.y() - center.y()) <= 6.5:
                return direction
        return None

    def _selection_frame_widget_rect(self) -> QRectF:
        """保留框的文档坐标 → 当前画布缩放/平移后的控件坐标。"""
        r = self.selection_frame
        if r is None:
            return QRectF()
        return QRectF(self.origin.x() + r.x() * self.zoom, self.origin.y() + r.y() * self.zoom,
                      r.width() * self.zoom, r.height() * self.zoom)

    def _selection_frame_handle_centers(self) -> dict[str, QPointF]:
        r = self._selection_frame_widget_rect()
        cx, cy = r.center().x(), r.center().y()
        return {
            "nw": QPointF(r.left(), r.top()), "n": QPointF(cx, r.top()), "ne": QPointF(r.right(), r.top()),
            "e": QPointF(r.right(), cy), "se": QPointF(r.right(), r.bottom()), "s": QPointF(cx, r.bottom()),
            "sw": QPointF(r.left(), r.bottom()), "w": QPointF(r.left(), cy),
        }

    def _selection_frame_handle_at(self, pos: QPointF):
        if self.preview or self.selection_frame is None:
            return None
        for direction, center in self._selection_frame_handle_centers().items():
            if abs(pos.x() - center.x()) <= 6.5 and abs(pos.y() - center.y()) <= 6.5:
                return direction
        return None

    def _rotate_handle_at(self, pos: QPointF):
        if self.preview or self.selection_frame is not None:
            return None
        nodes = self.store.selected_nodes()
        if len(nodes) != 1:
            return None
        node = nodes[0]
        if not node.get("visible", True) or node.get("locked", False):
            return None
        # 整页布局只支持未旋转长页；布局中禁用该页的旋转手柄，避免拖到一半退出投影造成跳动。
        # 仍可在完整属性输入旋转角度：一旦非零会自动回到普通视图/预览。
        if self.scroll_edit_id and node["id"] == self.scroll_edit_id:
            return None
        if self._parent_of(node) is not None:
            polygon = self._child_widget_polygon(node)
            if polygon.containsPoint(pos, Qt.FillRule.OddEvenFill):
                return None
            cx, cy = self._node_center_widget(node).x(), self._node_center_widget(node).y()
        else:
            rect = self.frame_to_widget(node["frame"])
            cx, cy = rect.center().x(), rect.center().y()
            rad = math.radians(float(node.get("rotation", 0) or 0))
            cos, sin = math.cos(rad), math.sin(rad)
            dx, dy = pos.x() - cx, pos.y() - cy
            local_x = cx + dx * cos + dy * sin
            local_y = cy - dx * sin + dy * cos
            if rect.left() < local_x < rect.right() and rect.top() < local_y < rect.bottom():
                return None
        centers = self._handle_centers(node)
        best, best_across = None, float("inf")
        for direction in ("nw", "ne", "se", "sw"):
            corner = centers[direction]
            vx, vy = pos.x() - corner.x(), pos.y() - corner.y()
            # 角点周围仍是八向缩放热区；旋转只接到它们之外。
            if abs(vx) <= HANDLE_HIT_HALF and abs(vy) <= HANDLE_HIT_HALF:
                continue
            out_x, out_y = corner.x() - cx, corner.y() - cy
            reach = math.hypot(out_x, out_y)
            if reach <= 0:
                continue
            out_x, out_y = out_x / reach, out_y / reach
            # 把指针投影到「角点→外侧」的长轴与垂直短轴上，命中区是 reach×width 的旋转长方形。
            along = vx * out_x + vy * out_y
            across = abs(vx * out_y - vy * out_x)
            if 0.0 <= along <= ROTATE_BAR_REACH and across <= ROTATE_BAR_WIDTH / 2 and across < best_across:
                best, best_across = direction, across
        return best

    def _rotation_cursor(self) -> QCursor:
        if self._rotation_cursor_cache is not None:
            return self._rotation_cursor_cache
        # v1.7.1：沿用 v1.7.0 的180°翻转、细黑描边与双描边弧线，但整体缩到32×32（约原40px的80%），
        # 不再比系统鼠标指针抢眼。等比例缩小，中心热点仍是(16,16)。
        pixmap = QPixmap(ROTATE_CURSOR_SIZE, ROTATE_CURSOR_SIZE)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(ROTATE_CURSOR_SIZE, ROTATE_CURSOR_SIZE)
        painter.scale(-ROTATE_CURSOR_SCALE, -ROTATE_CURSOR_SCALE)
        arc = QRectF(8, 8, 24, 24)
        for width, color in ((5.2, QColor("#07171c")), (2.5, QColor("#f2fff9"))):
            pen = QPen(color, width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(arc, 95 * 16, 175 * 16)
        arrow = QPolygonF([QPointF(36.5, 29.5), QPointF(21.0, 21.0), QPointF(21.0, 38.0)])
        painter.setPen(QPen(QColor("#07171c"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QColor("#f2fff9"))
        painter.drawPolygon(arrow)
        painter.end()
        self._rotation_cursor_cache = QCursor(pixmap, ROTATE_CURSOR_SIZE // 2, ROTATE_CURSOR_SIZE // 2)
        return self._rotation_cursor_cache

    def _hit_node(self, pos: QPointF):
        p = self.widget_to_doc(pos)
        # 整页布局用投影后的长页边界命中，才能在原视口下方选中、拖动内容。
        for node in reversed(self._view_doc()["nodes"]):
            if node.get("parentId") or not node.get("visible", True):
                continue
            local = self._point_in_node_local(node, p)
            if local is None:
                continue
            if node.get("type") == "scroll":
                f = node["frame"]
                m = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, f["width"], f["height"]), self._children_of(node))
                body_point = QPointF(local.x() - f["x"] - m["body"].left(), local.y() - f["y"] - m["body"].top() + m["offset"])
                if m["body"].contains(QPointF(local.x() - f["x"], local.y() - f["y"])) and not node.get("locked", False):
                    for child in reversed(self._children_of(node)):
                        if not child.get("visible", True):
                            continue
                        cf = child["frame"]
                        cx, cy = cf["width"] / 2.0, cf["height"] / 2.0
                        dx, dy = body_point.x() - cf["x"] - cx, body_point.y() - cf["y"] - cy
                        # 子模块按自己的中心旋转；落在它旋转后的外框且仍在正文视口内才命中。
                        rad = math.radians(float(child.get("rotation", 0) or 0))
                        lx = cx + dx * math.cos(rad) + dy * math.sin(rad)
                        ly = cy - dx * math.sin(rad) + dy * math.cos(rad)
                        if 0 <= lx <= cf["width"] and 0 <= ly <= cf["height"]:
                            return child["id"]
                return node["id"]
            if 0 <= local.x() - node["frame"]["x"] <= node["frame"]["width"] and 0 <= local.y() - node["frame"]["y"] <= node["frame"]["height"]:
                return node["id"]
        return None

    def _snap_lines(self, exclude_ids) -> tuple[list[float], list[float]]:
        screen = self.store.doc["screen"]
        w, h = float(screen["width"]), float(screen["height"])
        xs = [0.0, w / 2.0, w]
        ys = [0.0, h / 2.0, h]
        exclude = set(exclude_ids)
        for node in self.store.doc["nodes"]:
            if node["id"] in exclude or node.get("parentId") or not node.get("visible", True):
                continue
            f = node["frame"]
            xs += [float(f["x"]), float(f["x"] + f["width"] / 2.0), float(f["x"] + f["width"])]
            ys += [float(f["y"]), float(f["y"] + f["height"] / 2.0), float(f["y"] + f["height"])]
        return xs, ys

    @staticmethod
    def _bounds_of_frames(frames) -> dict:
        frames = list(frames)
        left = min(f["x"] for f in frames)
        top = min(f["y"] for f in frames)
        right = max(f["x"] + f["width"] for f in frames)
        bottom = max(f["y"] + f["height"] for f in frames)
        return {"x": left, "y": top, "width": right - left, "height": bottom - top}

    def _snap_move(self, bounds: dict, dx: float, dy: float, exclude_ids) -> tuple[float, float, list[dict]]:
        grid = max(1.0, float(self.store.doc["screen"].get("grid", 8) or 8))
        threshold = 7.0 / self.zoom
        xs, ys = self._snap_lines(exclude_ids)
        guides = []
        best = None
        for edge in (bounds["x"], bounds["x"] + bounds["width"] / 2.0, bounds["x"] + bounds["width"]):
            target = edge + dx
            for cand in xs:
                diff = cand - target
                if abs(diff) <= threshold and (best is None or abs(diff) < abs(best[0])):
                    best = (diff, cand)
        if best is not None:
            dx += best[0]
            guides.append({"axis": "x", "pos": best[1]})
        else:
            dx = round((bounds["x"] + dx) / grid) * grid - bounds["x"]
        best = None
        for edge in (bounds["y"], bounds["y"] + bounds["height"] / 2.0, bounds["y"] + bounds["height"]):
            target = edge + dy
            for cand in ys:
                diff = cand - target
                if abs(diff) <= threshold and (best is None or abs(diff) < abs(best[0])):
                    best = (diff, cand)
        if best is not None:
            dy += best[0]
            guides.append({"axis": "y", "pos": best[1]})
        else:
            dy = round((bounds["y"] + dy) / grid) * grid - bounds["y"]
        return dx, dy, guides

    def _snap_value(self, value: float, candidates, grid: float, threshold: float):
        best = None
        for cand in candidates:
            if abs(cand - value) <= threshold and (best is None or abs(cand - value) < abs(best - value)):
                best = cand
        if best is not None:
            return best, best
        if grid > 0:
            return round(value / grid) * grid, None
        return value, None

    # ------------------------------------------------------------------ 鼠标 / 滚轮 / 键盘
    def _set_default_cursor(self) -> None:
        if self.preview:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif self.space_down:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def _update_hover_cursor(self, pos: QPointF) -> None:
        if self.preview:
            self._set_default_cursor()
            return
        if self.space_down:
            self._hover_handle_name = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        frame_handle = self._selection_frame_handle_at(pos)
        rotate = None if frame_handle else self._rotate_handle_at(pos)
        handle = frame_handle or (None if rotate else self._handle_at(pos))
        if handle != getattr(self, "_hover_handle_name", None) or rotate != getattr(self, "_hover_rotate_name", None):
            self._hover_handle_name = handle
            self._hover_rotate_name = rotate
            self.update()
        if frame_handle is None and self._scrollbar_hit(pos) is not None:
            # 长页内容为空、上下只剩稀疏模块时，直接抓住灰色滑块穿过空白区。
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif handle in ("nw", "se"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif handle in ("ne", "sw"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif handle in ("n", "s"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif handle in ("e", "w"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif rotate:
            self.setCursor(self._rotation_cursor())
        else:
            hit = self._hit_node(pos)
            if hit:
                node = self.store.node(hit)
                self.setCursor(Qt.CursorShape.ArrowCursor if (node and node.get("locked")) else Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)

    def _scroll_node_at_doc(self, point: QPointF):
        """设计坐标处最上层的可见长页（内嵌子模块不拦截，滚轮始终滚动它所在的长页）。"""
        for node in reversed(self._view_doc()["nodes"]):
            if node.get("parentId") or node.get("type") != "scroll" or not node.get("visible", True):
                continue
            if self._point_in_node_local(node, point) is not None:
                return self.store.node(node["id"])
        return None

    def _scroll_node_at_widget(self, pos: QPointF):
        """鼠标位于长页内容上时由它消费滚轮（即使文字上方还叠着其它注记）。"""
        return self._scroll_node_at_doc(self.widget_to_doc(pos))

    def scroll_drop_context(self, doc_point: QPointF) -> dict | None:
        """拖放/插入落点若在长页正文视口内，返回父长页及对应的内容坐标。"""
        parent = self._scroll_node_at_doc(doc_point)
        if parent is None or parent.get("locked", False):
            return None
        content = self._child_content_point(parent, doc_point)
        if content is None:
            return None
        return {"parent": parent, "point": content}

    def scroll_center_content_point(self, parent: dict) -> QPointF:
        """父长页当前可见正文的中心，换算成页面内容坐标（预览含偏移；整页布局为完整内容中心）。"""
        shown = self._projected_scroll_node(parent)
        f = shown["frame"]
        m = DocumentRenderer.scroll_metrics(shown["props"], QRectF(0, 0, f["width"], f["height"]), self._children_of(parent))
        return QPointF(m["body"].width() / 2.0, m["body"].height() / 2.0 + m["offset"])

    def _embed_targets(self) -> list[dict]:
        return [node for node in self.store.doc["nodes"]
                if node.get("type") == "scroll" and not node.get("parentId")
                and node.get("visible", True) and not node.get("locked", False)]

    def _can_embed_selection(self) -> bool:
        if self.store.solo_group_member is not None:
            return False
        nodes = self.store.selected_nodes()
        return bool(nodes and self._embed_targets()
                    and all(node.get("type") != "scroll" and not node.get("parentId")
                            and not node.get("locked", False) for node in nodes))

    def show_embed_scroll_menu(self) -> None:
        """右侧「移入长页…」：在鼠标处列出可选顶层长页。"""
        if self.preview:
            return
        if not self._can_embed_selection():
            nodes = self.store.selected_nodes()
            if any(node.get("parentId") for node in nodes):
                self.toastRequested.emit("所选模块已经在长页里，不需要重复移入。")
            elif any(node.get("type") == "scroll" for node in nodes):
                self.toastRequested.emit("长页本身不能再嵌入另一个长页。")
            elif any(node.get("locked", False) for node in nodes):
                self.toastRequested.emit("所选模块已锁定，请先解锁再移入长页。")
            else:
                self.toastRequested.emit("当前工程没有可用的顶层长页，请先从模块库添加一个「长页」。")
            return
        menu = QMenu(self)
        for parent in self._embed_targets():
            name = parent["name"] if len(parent["name"]) <= 24 else parent["name"][:23] + "…"
            action = menu.addAction(f'移入长页「{name}」')
            action.triggered.connect(lambda checked=False, pid=parent["id"]: self.embed_selection_in_scroll(pid))
        menu.exec(QCursor.pos())

    def embed_selection_in_scroll(self, parent_id: str) -> None:
        """把当前选中的顶层模块/完整组合塞进指定长页当前可见正文的中心。"""
        if self.preview or not self.store.selection:
            return
        parent = self.store.node(parent_id)
        ids = list(self.store.selection)
        nodes = self.store.selected_nodes()
        if parent is None or parent.get("type") != "scroll" or parent.get("parentId"):
            self.toastRequested.emit("找不到目标长页，可能已被删除或移动。")
            return
        if parent.get("locked", False) or not parent.get("visible", True):
            self.toastRequested.emit("目标长页被隐藏或锁定，请先在图层面板解锁/显示它。")
            return
        if any(node.get("type") == "scroll" for node in nodes):
            self.toastRequested.emit("长页本身不能再嵌入另一个长页。")
            return
        if any(node.get("parentId") for node in nodes):
            self.toastRequested.emit("所选模块已经在长页里，不需要重复移入。")
            return
        if any(node.get("locked", False) for node in nodes):
            self.toastRequested.emit("所选模块已锁定，请先解锁再移入长页。")
            return
        point = self.scroll_center_content_point(parent)
        min_x = min(float(node["frame"]["x"]) for node in nodes)
        min_y = min(float(node["frame"]["y"]) for node in nodes)
        max_x = max(float(node["frame"]["x"]) + float(node["frame"]["width"]) for node in nodes)
        max_y = max(float(node["frame"]["y"]) + float(node["frame"]["height"]) for node in nodes)
        width, height = max_x - min_x, max_y - min_y
        f = parent["frame"]
        metrics = DocumentRenderer.scroll_metrics(parent["props"], QRectF(0, 0, f["width"], f["height"]), self._children_of(parent))
        body_width = float(metrics["body"].width())
        left = round(point.x() - width / 2.0)
        left = max(0, min(left, max(0, round(body_width - width)))) if width <= body_width else 0
        top = max(0, round(point.y() - height / 2.0))
        if self.store.mutate(lambda doc: M.embed_nodes(doc, ids, parent_id, left, top),
                             f'移入长页「{parent["name"]}」', selection=ids, reason="structure"):
            count = f"{len(ids)} 个模块" if len(ids) > 1 else "模块"
            self.toastRequested.emit(f'已把{count}移入长页「{parent["name"]}」的当前可见正文；组内相对位置保留，可继续整组拖动。')

    def scroll_node_by(self, node_id: str, pixel_delta: float) -> bool:
        """按内容像素滚动指定长页；不吸附、不跳过任何区间，连续输入合并为一步撤销。"""
        node = self.store.node(node_id)
        if node is None or node.get("type") != "scroll":
            return False
        f = node["frame"]
        bounds = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, f["width"], f["height"]), self._children_of(node))
        current = bounds["offset"]
        # 不把 scrollY 截成两位小数；高精度滚轮、分数缩放后的少量位移也必须逐次累加。
        wanted = max(0.0, min(bounds["max_scroll"], current + float(pixel_delta)))
        if abs(wanted - float(node["props"].get("scrollY", 0) or 0)) < 0.000001:
            return False

        def apply(doc):
            target = M.get_node(doc, node_id)
            if target is not None:
                target_props = target["props"]
                target_props["scrollY"] = wanted
                # 已经滚回真实内容范围：几何编辑暂存的底部范围到此自动收回。
                if "scrollHold" in target_props and wanted <= bounds["auto_max_scroll"] + 0.005:
                    target_props.pop("scrollHold", None)

        changed = self.store.live_edit(apply, key=f"scroll:{node_id}", label="滚动长页内容", reason="property")
        if changed:
            updated = self.store.node(node_id) or node
            region = self._scroll_widget_repaint_rect(updated)
            if not region.isEmpty():
                self.update(region)
        return changed

    def _scrollbar_hit(self, pos: QPointF):
        """当前可滚长页的滚动条命中：整页布局没有滚动条；预览时区分滑块/轨道。"""
        if self.scroll_edit_id:
            return None
        target = self._scrollbar_target(pos)
        if target is None:
            return None
        f = target["frame"]
        local = self._point_in_node_local(target, self.widget_to_doc(pos))
        if local is None:
            return None
        local = QPointF(local.x() - f["x"], local.y() - f["y"])
        bounds = DocumentRenderer.scroll_metrics(target["props"], QRectF(0, 0, f["width"], f["height"]), self._children_of(target))
        if not bounds["show_bar"] or bounds["max_scroll"] <= 0.01:
            return None
        track, thumb = bounds["track"], bounds["thumb"]
        reach = 5.0 / max(0.05, self.zoom)
        if not track.adjusted(-reach, -reach, reach, reach).contains(local):
            return None
        travel = max(0.0, track.height() - thumb.height())
        if travel <= 0.01:
            return None
        return {"node": target, "local": local, "metrics": bounds, "travel": travel,
                "on_thumb": thumb.contains(local)}

    def _drag_scroll(self, pos: QPointF) -> None:
        """拖动滑块或点轨道定位：按轨道可移动的像素线性映射到滚动位置。"""
        drag = self.drag
        node = self.store.node(drag["node_id"])
        if node is None:
            return
        inverse, invertible = self._scroll_widget_transform(node).inverted()
        if not invertible:
            return
        local = inverse.map(QPointF(pos))
        offset = drag["start_offset"] + (local.y() - drag["start_local"].y()) / drag["travel"] * drag["max_scroll"]
        offset = round(max(0.0, min(drag["max_scroll"], offset)), 2)
        current = float(node["props"].get("scrollY", 0) or 0)
        if abs(offset - current) >= 0.01:
            self.scroll_node_by(drag["node_id"], offset - current)

    def _hover_scroll_target(self, pos: QPointF):
        """返回指针下的可滚长页；普通滚轮无需预选，但滚动条点击另走选中门槛。"""
        if self.scroll_edit_id:
            return None
        return self._scroll_node_at_widget(pos)

    def _scrollbar_target(self, pos: QPointF):
        """仅当前选中的长页或其内嵌子模块所属长页可响应条带拖拽/点击。

        滚轮已改为指针到哪里就滚哪里；滚动条命中却不能跟着放开，否则一张未选中的长页
        会抢走覆盖在其条带上的顶层模块点击、手柄拖动，并让每次鼠标移动都白算整页排版。
        """
        if self.scroll_edit_id:
            return None
        target = self._scroll_node_at_widget(pos)
        if target is None or target.get("locked", False):
            return None
        if target["id"] in self.store.selection:
            return target
        for node_id in self.store.selection:
            selected = self.store.node(node_id)
            if selected is not None and selected.get("parentId") == target["id"]:
                return target
        return None

    @staticmethod
    def _wheel_screen_pixels(event) -> float:
        """把滚轮增量统一为有向屏幕像素：正值=向下滚，负值=向上滚。

        v1.9.1：触摸板的 pixelDelta 本来就是屏幕像素；标准鼠标每格 angleDelta=120，
        也按 1:1 作为 120 屏幕像素。子格增量、横向汇报的滚轮与自然滚动只是换算出同一个
        有向量，不再乘字号/行高，也不再为了避开空白或重复格纹改变落点。
        """
        pixel, angle = event.pixelDelta(), event.angleDelta()
        # 高精度设备优先用真实的像素增量；纵向优先，Y 为 0 才接受某些驱动的 X 轴汇报。
        if pixel.y():
            raw = pixel.y()
        elif angle.y():
            raw = angle.y()
        elif pixel.x():
            raw = pixel.x()
        elif angle.x():
            raw = angle.x()
        else:
            return 0.0
        if event.inverted():
            raw = -raw
        # 正向 angleDelta/pixelDelta 表示向上滚，统一后向上返回负值、向下返回正值。
        return -float(raw)

    def wheelEvent(self, event) -> None:
        amount = self._wheel_screen_pixels(event)
        # v1.6.4：Ctrl+滚轮永远缩放（即使指针在长页或内嵌模块上）。
        # v1.9.1：普通滚轮看指针，无需先选中长页；悬停在可滚长页上就直接滚它。
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if amount:
                self.zoom_by_at(1.13 if amount < 0 else 1 / 1.13, event.position())
            event.accept()
            return
        if self.scroll_edit_id:
            # 整页布局里滚轮按屏幕像素移动编辑视区，绝不改预览滚动位置；Ctrl+滚轮仍缩放。
            if amount:
                self.origin.setY(self.origin.y() - amount)
                self.fit_mode = False
                self._clamp_origin()
                self.update()
            event.accept()
            return
        target = self._hover_scroll_target(event.position())
        if target is not None:
            if amount:
                # scrollY 是长页设计坐标；除以画布缩放后，屏幕上的内容恰好移动 amount 像素。
                self.scroll_node_by(target["id"], amount / max(0.01, self.zoom))
            event.accept()
            return
        if amount:
            self.zoom_by_at(1.13 if amount < 0 else 1 / 1.13, event.position())
        event.accept()

    def zoom_by_at(self, factor: float, anchor: QPointF) -> None:
        self.set_zoom(self.zoom * factor, anchor)

    def mousePressEvent(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = event.position()
        is_left = event.button() == Qt.MouseButton.LeftButton
        is_middle = event.button() == Qt.MouseButton.MiddleButton
        if is_middle or (is_left and (self.preview or self.space_down)):
            # 平移用「按下时的原点 + 相对按下点的总位移」求位置，而不是每帧累加增量再夹边界。
            # 旧写法在视图碰到边界时会把超出的位移丢掉，但下一次 move 仍从新的鼠标位置累加，
            # 结果往回拖的第一步画布就跳走一大截（用户看到的就是“有时漂移”）。
            self.store.finish_edit()
            self.drag = {
                "mode": "pan",
                "button": Qt.MouseButton.MiddleButton if is_middle else Qt.MouseButton.LeftButton,
                "start_global": QPointF(event.globalPosition()),
                "start_origin": QPointF(self.origin),
            }
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabMouse()
            event.accept()
            return
        if not is_left or self.preview:
            return
        self.store.finish_edit()
        self.guides = []
        # Alt+左键优先于模块点击、节点手柄与长页滚动条：从任何位置都能拉出保留框。
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.selection_frame = None
            self.marquee = None
            self._hover_handle_name = None
            self._hover_rotate_name = None
            self.store.set_selection([])
            self.drag = {"mode": "selection_frame", "start_doc": self.widget_to_doc(pos), "start": pos, "changed": False}
            self.setCursor(Qt.CursorShape.CrossCursor)
            self._sync_march()
            self.grabMouse()
            self.update()
            event.accept()
            return
        frame_handle = self._selection_frame_handle_at(pos)
        if frame_handle:
            self.marquee = None
            self.drag = {"mode": "frame_resize", "handle": frame_handle, "start": pos,
                         "initial": QRectF(self.selection_frame)}
            if frame_handle in ("nw", "se"):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif frame_handle in ("ne", "sw"):
                self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif frame_handle in ("n", "s"):
                self.setCursor(Qt.CursorShape.SizeVerCursor)
            else:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            self.grabMouse()
            event.accept()
            return
        if self.selection_frame is not None:
            # 其它点击退出保留框但保留当前选区，让拖模块、复制、删除等照常可用。
            self.selection_frame = None
            self._hover_handle_name = None
            self._sync_march()
            self.update()
        bar = self._scrollbar_hit(pos)
        if bar is not None:
            metrics = bar["metrics"]
            track, thumb = metrics["track"], metrics["thumb"]
            start_offset = metrics["offset"]
            if not bar["on_thumb"]:
                # 点轨道空白：先把滑块中心跳到指针，再从该位置开始拖。
                top = max(track.top(), min(track.bottom() - thumb.height(), bar["local"].y() - thumb.height() / 2))
                start_offset = (top - track.top()) / bar["travel"] * metrics["max_scroll"]
            self.drag = {"mode": "scroll", "node_id": bar["node"]["id"],
                         "start_local": bar["local"], "start_offset": start_offset,
                         "travel": bar["travel"], "max_scroll": metrics["max_scroll"], "changed": False}
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.grabMouse()
            if abs(start_offset - float(bar["node"]["props"].get("scrollY", 0) or 0)) >= 0.01:
                self.scroll_node_by(bar["node"]["id"], start_offset - metrics["offset"])
            event.accept()
            return
        rotate_corner = self._rotate_handle_at(pos)
        handle = None if rotate_corner else self._handle_at(pos)
        if handle:
            node = self.store.selected_nodes()[0]
            self.store.begin_edit(f"canvas:resize:{node['id']}", "调整模块尺寸")
            self.drag = {
                "mode": "resize", "handle": handle, "node_id": node["id"],
                "start": pos, "zoom": self.zoom, "initial": copy.deepcopy(node["frame"]),
                "before_bounds": None, "changed": False,
            }
            self.grabMouse()
            event.accept()
            return
        if rotate_corner:
            node = self.store.selected_nodes()[0]
            center = self._node_center_widget(node)
            self.store.begin_edit(f"canvas:rotate:{node['id']}", "旋转模块")
            self.drag = {
                "mode": "rotate", "corner": rotate_corner, "node_id": node["id"],
                "start": pos, "zoom": self.zoom, "center": QPointF(center),
                "initial": float(node.get("rotation", 0) or 0),
                "start_angle": math.atan2(pos.y() - center.y(), pos.x() - center.x()),
                "changed": False,
            }
            self.setCursor(self._rotation_cursor())
            self.grabMouse()
            event.accept()
            return
        hit = self._hit_node(pos)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if hit:
            if shift:
                self.store.toggle_selection(hit)
            elif hit not in self.store.selection:
                self.store.set_selection([hit])
            node = self.store.node(hit)
            if node and node["id"] in self.store.selection and not node.get("locked", False):
                movable = [n for n in self.store.selected_nodes() if n.get("visible", True) and not n.get("locked", False)]
                if movable:
                    self.store.begin_edit("canvas:move", "移动模块")
                    frames = {n["id"]: copy.deepcopy(n["frame"]) for n in movable}
                    self.drag = {
                        "mode": "move", "start": pos, "zoom": self.zoom, "frames": frames,
                        "bounds": self._bounds_of_frames(frames.values()), "changed": False,
                    }
                    self.grabMouse()
            event.accept()
            return
        if not shift:
            self.store.set_selection([])
        self.drag = {
            "mode": "marquee", "start_doc": self.widget_to_doc(pos), "start": pos,
            "base": list(self.store.selection) if shift else [], "changed": False,
        }
        self.marquee = None
        self._sync_march()
        self.grabMouse()
        event.accept()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        if not self.drag:
            self._update_hover_cursor(pos)
            return
        drag = self.drag
        mode = drag["mode"]
        if mode == "pan":
            if not (event.buttons() & drag["button"]):
                # 在窗口外松开/被 Alt+Tab 切走时系统可能吞掉 mouseRelease；下一帧发现按键
                # 已不按下就结束平移，避免鼠标只是移动、画布却跟着一直跑。
                self._end_stale_pan(pos)
                event.accept()
                return
            delta = event.globalPosition() - drag["start_global"]
            self.origin = QPointF(drag["start_origin"].x() + delta.x(),
                                  drag["start_origin"].y() + delta.y())
            self.fit_mode = False
            self._clamp_origin()
            self.update()
            event.accept()
            return
        if mode == "scroll":
            self._drag_scroll(pos)
            event.accept()
            return
        if mode == "move":
            self._drag_move(pos, event.modifiers())
            event.accept()
            return
        if mode == "resize":
            self._drag_resize(pos, event.modifiers())
            event.accept()
            return
        if mode == "rotate":
            self._drag_rotate(pos, event.modifiers() | QApplication.keyboardModifiers())
            event.accept()
            return
        if mode == "selection_frame":
            self._drag_selection_frame(pos)
            event.accept()
            return
        if mode == "frame_resize":
            self._drag_selection_frame_resize(pos)
            event.accept()
            return
        if mode == "marquee":
            self._drag_marquee(pos)
            event.accept()
            return

    def _drag_move(self, pos: QPointF, modifiers) -> None:
        drag = self.drag
        dx = (pos.x() - drag["start"].x()) / drag["zoom"]
        dy = (pos.y() - drag["start"].y()) / drag["zoom"]
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            if abs(dx) >= abs(dy):
                dy = 0.0
            else:
                dx = 0.0
        frames = drag["frames"]
        first = self.store.node(next(iter(frames))) if frames else None
        parent = self._parent_of(first)
        local_dx, local_dy = dx, dy
        if parent is not None:
            # 长页旋转时，鼠标在画布上的位移要先转回父长页的页面坐标，再写入子模块局部 X/Y。
            angle = math.radians(float(parent.get("rotation", 0) or 0))
            local_dx = dx * math.cos(angle) + dy * math.sin(angle)
            local_dy = -dx * math.sin(angle) + dy * math.cos(angle)
            guides = []
            grid = max(1.0, float(self.store.doc["screen"].get("grid", 8) or 8))
            if self.snap_enabled and not (modifiers & Qt.KeyboardModifier.ControlModifier):
                local_dx = round(local_dx / grid) * grid
                local_dy = round(local_dy / grid) * grid
            dx, dy = local_dx, local_dy
        elif self.snap_enabled and not (modifiers & Qt.KeyboardModifier.ControlModifier):
            dx, dy, guides = self._snap_move(drag["bounds"], dx, dy, frames.keys())
        else:
            guides = []

        def apply(doc):
            affected_pages = set()
            for node_id, initial in frames.items():
                node = M.get_node(doc, node_id)
                if node is None:
                    continue
                x = M.clean_number(initial["x"] + dx, -100000, 100000)
                y = M.clean_number(initial["y"] + dy, -100000, 100000)
                node_parent = self._parent_of(node)
                if node_parent is not None:
                    # v1.6.8/1.6.9：上沿不能越过滚动顶部；左右也不能移出正文视口
                    #（横向没有滚动，跑出去就再也抓不回来）。撞边只停住，反向仍可拖回。
                    x_min, x_max = M.embedded_x_bounds(node_parent, node["frame"]["width"], node["frame"]["height"], node.get("rotation", 0))
                    x = max(x_min, min(x_max, x))
                    y = max(M.embedded_y_minimum(node), y)
                    affected_pages.add(node_parent["id"])
                node["frame"]["x"], node["frame"]["y"] = x, y
            for parent_id in affected_pages:
                self._hold_embedded_scroll(doc, parent_id)

        changed = self.store.live_edit(apply, reason="geometry")
        if changed:
            drag["changed"] = True
        self.guides = guides
        self.update()

    def _drag_resize(self, pos: QPointF, modifiers) -> None:
        drag = self.drag
        node = self.store.node(drag["node_id"])
        if node is None:
            return
        initial = drag["initial"]
        handle = drag["handle"]
        dx = (pos.x() - drag["start"].x()) / drag["zoom"]
        dy = (pos.y() - drag["start"].y()) / drag["zoom"]
        parent = self._parent_of(node)
        if parent is not None:
            # 将画布位移转到父长页坐标系；后续按子模块自身角度和局部宽高计算，保持内嵌控件几何正确。
            pa = math.radians(float(parent.get("rotation", 0) or 0))
            dx, dy = dx * math.cos(pa) + dy * math.sin(pa), -dx * math.sin(pa) + dy * math.cos(pa)
        ix, iy, iw, ih = float(initial["x"]), float(initial["y"]), float(initial["width"]), float(initial["height"])
        angle = float(node.get("rotation", 0) or 0)
        if angle:
            rad = math.radians(angle)
            cos, sin = math.cos(rad), math.sin(rad)
            local_dx = dx * cos + dy * sin
            local_dy = -dx * sin + dy * cos
            sx = 1 if "e" in handle else -1 if "w" in handle else 0
            sy = 1 if "s" in handle else -1 if "n" in handle else 0
            nw = max(MIN_SIZE, iw + sx * local_dx)
            nh = max(MIN_SIZE, ih + sy * local_dy)
            if node.get("lockAspect", False) and ih > 0:
                ratio = iw / ih
                if sx and sy:
                    if abs(nw - iw) / iw >= abs(nh - ih) / ih:
                        nh = max(MIN_SIZE, nw / ratio)
                    else:
                        nw = max(MIN_SIZE, nh * ratio)
                elif sx:
                    nw = max(MIN_SIZE, nw)
                    nh = max(MIN_SIZE, nw / ratio)
                else:
                    nh = max(MIN_SIZE, nh)
                    nw = max(MIN_SIZE, nh * ratio)
            shift_x = sx * (nw - iw) / 2
            shift_y = sy * (nh - ih) / 2
            cx = ix + iw / 2 + shift_x * cos - shift_y * sin
            cy = iy + ih / 2 + shift_x * sin + shift_y * cos

            def apply_rotated(doc):
                target = M.get_node(doc, drag["node_id"])
                if target is not None:
                    x = M.clean_number(cx - nw / 2, -100000, 100000)
                    y = M.clean_number(cy - nh / 2, -100000, 100000)
                    # v1.6.8/1.6.9：拉伸/缩放的内嵌模块同样不能越出正文顶部/左右到不可达处。
                    if parent is not None:
                        x_min, x_max = M.embedded_x_bounds(parent, nw, nh, angle)
                        x = max(x_min, min(x_max, x))
                        y = max(M.embedded_rotated_half_extents(nw, nh, angle)[1] - nh / 2, y)
                    target["frame"]["x"], target["frame"]["y"] = x, y
                    target["frame"]["width"] = M.clean_number(nw, MIN_SIZE, 20000)
                    target["frame"]["height"] = M.clean_number(nh, MIN_SIZE, 20000)
                    if parent is not None:
                        self._hold_embedded_scroll(doc, parent["id"])

            if self.store.live_edit(apply_rotated, reason="geometry"):
                drag["changed"] = True
            self.guides = []
            self.update()
            return
        left, top, right, bottom = ix, iy, ix + iw, iy + ih
        if "e" in handle:
            right = ix + iw + dx
        if "w" in handle:
            left = ix + dx
        if "s" in handle:
            bottom = iy + ih + dy
        if "n" in handle:
            top = iy + dy
        grid = max(1.0, float(self.store.doc["screen"].get("grid", 8) or 8))
        threshold = 7.0 / self.zoom
        guides = []
        snap = parent is None and self.snap_enabled and not (modifiers & Qt.KeyboardModifier.ControlModifier)
        if snap:
            xs, ys = self._snap_lines({node["id"]})
            if "e" in handle:
                right, hit = self._snap_value(right, xs, grid, threshold)
                if hit is not None:
                    guides.append({"axis": "x", "pos": hit})
            if "w" in handle:
                left, hit = self._snap_value(left, xs, grid, threshold)
                if hit is not None:
                    guides.append({"axis": "x", "pos": hit})
            if "s" in handle:
                bottom, hit = self._snap_value(bottom, ys, grid, threshold)
                if hit is not None:
                    guides.append({"axis": "y", "pos": hit})
            if "n" in handle:
                top, hit = self._snap_value(top, ys, grid, threshold)
                if hit is not None:
                    guides.append({"axis": "y", "pos": hit})
        # 最小尺寸
        if right - left < MIN_SIZE:
            if "w" in handle:
                left = right - MIN_SIZE
            else:
                right = left + MIN_SIZE
        if bottom - top < MIN_SIZE:
            if "n" in handle:
                top = bottom - MIN_SIZE
            else:
                bottom = top + MIN_SIZE
        x, y, w, h = left, top, right - left, bottom - top
        slot_grid = M.get_slot_grid(node)
        grid_fit = None
        if slot_grid and slot_grid["fixedSize"]:
            # v1.4.0：固定单格大小时，拖动手柄只增减整行/整列，外框吸附到格子大小的整数倍。
            grid_fit = C.fit_slot_grid_to_size(slot_grid, w, h)
            w, h = grid_fit["width"], grid_fit["height"]
            x = right - w if "w" in handle else ix
            y = bottom - h if "n" in handle else iy
        elif node.get("lockAspect", False) and ih > 0:
            ratio = iw / ih
            if handle in CORNER_HANDLES:
                if w / iw >= h / ih:
                    w = max(MIN_SIZE, w)
                    h = w / ratio
                else:
                    h = max(MIN_SIZE, h)
                    w = h * ratio
                x = right - w if "w" in handle else ix
                y = bottom - h if "n" in handle else iy
            elif handle in ("e", "w"):
                h = max(MIN_SIZE, h)
                w = h * ratio
                x = right - w if handle == "w" else ix
                y = iy + (ih - h) / 2.0
            else:
                w = max(MIN_SIZE, w)
                h = w / ratio
                y = bottom - h if handle == "n" else iy
                x = ix + (iw - w) / 2.0

        def apply(doc):
            target = M.get_node(doc, drag["node_id"])
            if target is not None:
                x_value = M.clean_number(x, -100000, 100000)
                y_value = M.clean_number(y, -100000, 100000)
                if parent is not None:
                    x_min, x_max = M.embedded_x_bounds(parent, w, h, 0)
                    x_value = max(x_min, min(x_max, x_value))
                    y_value = max(M.embedded_rotated_half_extents(w, h, 0)[1] - h / 2, y_value)
                target["frame"]["x"], target["frame"]["y"] = x_value, y_value
                target["frame"]["width"] = M.clean_number(max(MIN_SIZE, w), MIN_SIZE, 20000)
                target["frame"]["height"] = M.clean_number(max(MIN_SIZE, h), MIN_SIZE, 20000)
                if grid_fit is not None:
                    grid_now = M.get_slot_grid(target)
                    if grid_now is not None:
                        grid_now["cols"], grid_now["rows"] = grid_fit["cols"], grid_fit["rows"]
                        target["props"]["slotGrid"] = grid_now
                if parent is not None:
                    self._hold_embedded_scroll(doc, parent["id"])

        changed = self.store.live_edit(apply, reason="geometry")
        if changed:
            drag["changed"] = True
        self.guides = guides
        self.update()

    def _drag_rotate(self, pos: QPointF, modifiers) -> None:
        drag = self.drag
        center = drag["center"]
        angle = drag["initial"] + math.degrees(
            math.atan2(pos.y() - center.y(), pos.x() - center.x()) - drag["start_angle"])
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            angle = round(angle / 15.0) * 15.0
        else:
            angle = round(angle, 1)
        angle = ((angle + 180.0) % 360.0) - 180.0
        if angle == -180.0 and drag["initial"] > 0 and drag["initial"] != 180:
            angle = 180.0

        def apply(doc):
            target = M.get_node(doc, drag["node_id"])
            if target is not None:
                target["rotation"] = M.clean_number(angle, -360, 360)
                # v1.7.0：旋转后外接框的宽/高都变了，立即收位，避免斜角穿出正文或贴不到边。
                parent = self._parent_of(target)
                if parent is not None:
                    M.clamp_embedded_frame(target, parent)
                    self._hold_embedded_scroll(doc, parent["id"])

        changed = self.store.live_edit(apply, reason="geometry")
        if changed:
            drag["changed"] = True
        self.update()

    def _apply_selection_frame(self) -> list[str]:
        """按当前保留框重算选区：只收完整包住的顶层模块，组合必须所有成员都在框内。"""
        r = self.selection_frame
        if r is None:
            return []
        ids = M.fully_enclosed_top_level_ids(self.store.doc, {"x": r.x(), "y": r.y(), "width": r.width(), "height": r.height()})
        self._frame_selection_updating = True
        try:
            self.store.set_selection(ids)
        finally:
            self._frame_selection_updating = False
        return ids

    def clear_selection_frame(self) -> bool:
        """退出保留框；不清空已选中的模块，便于随后继续移动/编辑选区。"""
        if self.selection_frame is None:
            return False
        self.selection_frame = None
        self._hover_handle_name = None
        self._hover_rotate_name = None
        if not self.drag:
            self._set_default_cursor()
        self._sync_march()
        self.update()
        return True

    def _drag_selection_frame(self, pos: QPointF) -> None:
        drag = self.drag
        rect = QRectF(drag["start_doc"], self.widget_to_doc(pos)).normalized()
        if rect.width() * self.zoom < 3.0 or rect.height() * self.zoom < 3.0:
            self.selection_frame = None
            self.store.set_selection([])
            self._sync_march()
            self.update()
            return
        self.selection_frame = rect
        self._apply_selection_frame()
        self._sync_march()
        self.update()

    def _drag_selection_frame_resize(self, pos: QPointF) -> None:
        drag = self.drag
        initial = drag["initial"]
        handle = drag["handle"]
        dx = (pos.x() - drag["start"].x()) / self.zoom
        dy = (pos.y() - drag["start"].y()) / self.zoom
        left, top, right, bottom = initial.left(), initial.top(), initial.right(), initial.bottom()
        minimum = 8.0 / self.zoom
        if "w" in handle:
            left = min(right - minimum, left + dx)
        if "e" in handle:
            right = max(left + minimum, right + dx)
        if "n" in handle:
            top = min(bottom - minimum, top + dy)
        if "s" in handle:
            bottom = max(top + minimum, bottom + dy)
        self.selection_frame = QRectF(left, top, right - left, bottom - top).normalized()
        self._apply_selection_frame()
        self._sync_march()
        self.update()

    def _drag_marquee(self, pos: QPointF) -> None:
        drag = self.drag
        current = self.widget_to_doc(pos)
        start = drag["start_doc"]
        rect = QRectF(start, current).normalized()
        if abs(current.x() - start.x()) < 2 / self.zoom and abs(current.y() - start.y()) < 2 / self.zoom:
            self.marquee = None
            self._sync_march()
            self.update()
            return
        self.marquee = rect
        matches = []
        for node in self.store.doc["nodes"]:
            # 画布框选只选直属模块；长页内嵌内容通过点击或图层面板选择，避免把页面坐标误当成画布坐标。
            if node.get("parentId") or not node.get("visible", True):
                continue
            if float(node.get("rotation", 0) or 0):
                f = M.selection_bounds(self.store.doc, [node["id"]])
            else:
                f = node["frame"]
            frame_rect = QRectF(f["x"], f["y"], f["width"], f["height"])
            if rect.intersects(frame_rect):
                matches.append(node["id"])
        wanted = set(drag["base"]) | set(matches)
        ids = [n["id"] for n in self.store.doc["nodes"] if n["id"] in wanted and n.get("visible", True)]
        self.store.set_selection(ids)
        self._sync_march()
        self.update()

    def _end_stale_pan(self, pos: QPointF | None = None) -> None:
        """结束中键/空格平移（正常松开、失焦或发现按键已松开的兜底）。"""
        if not self.drag or self.drag.get("mode") != "pan":
            return
        self.drag = None
        try:
            self.releaseMouse()
        except RuntimeError:
            pass
        self._hover_handle_name = None
        if pos is not None:
            self._update_hover_cursor(pos)
        else:
            self._set_default_cursor()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if not self.drag:
            return
        drag = self.drag
        if drag["mode"] == "pan" and event.button() != drag["button"]:
            # 中键平移中误按/松开别的键不应终止或丢失平移状态。
            event.accept()
            return
        self.drag = None
        self.releaseMouse()
        mode = drag["mode"]
        if mode in ("move", "resize", "rotate", "scroll"):
            self.store.finish_edit()
        elif mode == "marquee":
            self.marquee = None
            self._sync_march()
        elif mode == "selection_frame" and self.selection_frame is not None:
            self._apply_selection_frame()
            self.toastRequested.emit("框选范围已保留：拖动外框的边/角手柄可调整大小；Esc 或点击其它位置退出框选。")
        self.guides = []
        self._hover_handle_name = None
        self._hover_rotate_name = None
        self._update_hover_cursor(event.position())
        self.update()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.preview:
            hit = self._hit_node(event.position())
            if hit:
                node = self.store.node(hit)
                if node is not None and node.get("groupId"):
                    # v1.14.0：双击组合成员进入单独编辑；只选它，不改 groupId、不拆组。
                    self.store.edit_group_member(hit)
                else:
                    self.store.set_selection([hit])
                self.nodeDoubleClicked.emit(hit)
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------------ 右键菜单（v1.4.0）
    def _menu_action(self, menu: QMenu, text: str, callback, *, enabled: bool = True,
                     shortcut: str | None = None, checked: bool | None = None, tip: str | None = None) -> QAction:
        action = QAction(text, menu)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if tip:
            action.setToolTip(tip)
        if checked is not None:
            action.setCheckable(True)
            action.setChecked(bool(checked))
        action.setEnabled(bool(enabled))
        action.triggered.connect(lambda checked_flag=False: callback(checked_flag) if checked is not None else callback())
        menu.addAction(action)
        return action

    def _slot_grid_menu(self, menu: QMenu, node: dict) -> None:
        grid = M.get_slot_grid(node)
        if grid is None:
            self._menu_action(menu, "拉伸成 2×2 物品格阵列", self._ctx_enable_slot_grid)
            return
        self._menu_action(menu, "固定物品格大小", lambda checked: self._ctx_update_grid(fixedSize=bool(checked)),
                          checked=grid["fixedSize"], tip="开：拖手柄只增减整行整列、每格一样大；关：同尺寸格子随外框缩放")
        self._menu_action(menu, "增加一列", lambda: self._ctx_step_grid("cols", 1), enabled=grid["cols"] < C.SLOT_GRID_MAX_COLS)
        self._menu_action(menu, "减少一列", lambda: self._ctx_step_grid("cols", -1), enabled=grid["cols"] > 1)
        self._menu_action(menu, "增加一行", lambda: self._ctx_step_grid("rows", 1), enabled=grid["rows"] < C.SLOT_GRID_MAX_ROWS)
        self._menu_action(menu, "减少一行", lambda: self._ctx_step_grid("rows", -1), enabled=grid["rows"] > 1)
        menu.addSeparator()
        self._menu_action(menu, "设为 1×9 快捷栏格阵", lambda: self._ctx_set_grid_preset(1, 9))
        self._menu_action(menu, "设为 3×9 背包格阵", lambda: self._ctx_set_grid_preset(3, 9))
        menu.addSeparator()
        self._menu_action(menu, "拆成独立格子（每格可单独改内容）", self._ctx_explode_grid)
        self._menu_action(menu, "还原为单个物品格", self._ctx_reset_slot_grid)

    def _make_context_menu(self, pos: QPointF) -> QMenu:
        """构建右键菜单但不弹窗（便于真实事件/测试直接检验同样动作）。"""
        menu = QMenu(self)
        menu.setToolTip("画布右键：常用编辑、图层、锁定隐藏与物品格拉伸")
        hit = self._hit_node(pos) if not self.preview else None
        if hit:
            if hit not in self.store.selection:
                self.store.set_selection([hit])
            nodes = self.store.selected_nodes()
            if not nodes:
                return menu
            count = len(nodes)
            head = menu.addAction(f'已选 {count} 项 · {nodes[0]["name"]}' if count > 1 else f'模块 · {nodes[0]["name"]}')
            head.setEnabled(False)
            menu.addSeparator()
            solo = (self.store.solo_group_member is not None and count == 1
                    and nodes[0]["id"] == self.store.solo_group_member)
            if solo:
                self._menu_action(menu, "完成单独编辑（返回整组）", self.store.exit_group_member_edit)
            elif hit_node := self.store.node(hit):
                if hit_node.get("groupId"):
                    self._menu_action(menu, "单独编辑此成员（保留组合）", lambda: self.store.edit_group_member(hit))
            if solo:
                menu.addSeparator()
            self._menu_action(menu, "复制整组一份" if solo else ("复制一份（创建副本）" if count > 1 else "复制一份"), self.duplicate_selection, shortcut="Ctrl+D")
            self._menu_action(menu, "复制整组" if solo else (f"复制所选 {count} 项" if count > 1 else "复制"), self.copy_selection, shortcut="Ctrl+C")
            self._menu_action(menu, "剪切整组" if solo else (f"剪切所选 {count} 项" if count > 1 else "剪切"), self.cut_selection, shortcut="Ctrl+X")
            self._menu_action(menu, "粘贴", self.paste_clipboard, shortcut="Ctrl+V", enabled=self.clipboard is not None)
            self._menu_action(menu, "删除整组" if solo else (f"删除所选 {count} 项" if count > 1 else "删除"), self.delete_selected, shortcut="Delete")
            menu.addSeparator()
            group_ids = {n.get("groupId") for n in nodes if n.get("groupId")}
            already_grouped = (count >= 2 and len(group_ids) == 1
                               and all(n.get("groupId") == next(iter(group_ids)) for n in nodes))
            if count >= 2 and not already_grouped:
                self._menu_action(menu, "组合为整体", self.group_selection, shortcut="Ctrl+G",
                                  tip="同层级的多个模块（如按钮背景+图标+文字）一起选择、移动、复制、删除")
            if group_ids:
                self._menu_action(menu, "取消组合", self.ungroup_selection, shortcut="Ctrl+Shift+G")
            if self._can_embed_selection():
                embed_menu = menu.addMenu("移入长页（嵌入正文）")
                for parent in self._embed_targets():
                    page_name = parent["name"] if len(parent["name"]) <= 24 else parent["name"][:23] + "…"
                    action = embed_menu.addAction(f'长页「{page_name}」')
                    action.triggered.connect(lambda checked=False, pid=parent["id"]: self.embed_selection_in_scroll(pid))
            if count >= 2 or group_ids:
                menu.addSeparator()
            self._menu_action(menu, "置于顶层", self.bring_selection_to_front)
            self._menu_action(menu, "上移一层", lambda: self.reorder_selection(1), shortcut="Ctrl+]")
            self._menu_action(menu, "下移一层", lambda: self.reorder_selection(-1), shortcut="Ctrl+[")
            self._menu_action(menu, "置于底层", self.send_selection_to_back)
            menu.addSeparator()
            all_visible = all(n.get("visible", True) for n in nodes)
            all_locked = all(n.get("locked", False) for n in nodes)
            self._menu_action(menu, "显示所选" if not all_visible else "隐藏所选", self.toggle_selected_visible)
            self._menu_action(menu, "解锁所选" if all_locked else "锁定所选", self.toggle_selected_locked)
            if count == 1:
                node = nodes[0]
                if node["type"] == "slot":
                    menu.addSeparator()
                    slot_menu = menu.addMenu("物品格阵列（拉伸）")
                    self._slot_grid_menu(slot_menu, node)
                if node["type"] == "image" and node.get("props", {}).get("src") and not solo:
                    menu.addSeparator()
                    self._menu_action(menu, "设为画布背景…", lambda: self.contextCommandRequested.emit("background_from_node"),
                                      tip="把这张自己的图片移到所有模块后面；可Ctrl+Z撤销")
            menu.addSeparator()
            self._menu_action(menu, "存为复用模板…", lambda: self.contextCommandRequested.emit("save_template"))
            self._menu_action(menu, "适应窗口", self.fit_to_view, shortcut="Ctrl+0")
        else:
            self._menu_action(menu, "粘贴", self.paste_clipboard, shortcut="Ctrl+V", enabled=self.clipboard is not None)
            self._menu_action(menu, "全选", self.select_all, shortcut="Ctrl+A")
            menu.addSeparator()
            self._menu_action(menu, "适应窗口", self.fit_to_view, shortcut="Ctrl+0")
            self._menu_action(menu, "实际大小 100%", lambda: self.set_zoom(1.0), shortcut="Ctrl+1")
            menu.addSeparator()
            note = menu.addAction("右键模块：复制 / 剪切 / 删除 / 层级 / 锁定 / 隐藏 / 物品格拉伸")
            note.setEnabled(False)
        return menu

    def contextMenuEvent(self, event) -> None:
        if self.preview:
            return
        menu = self._make_context_menu(QPointF(event.pos()))
        if not menu.isEmpty():
            menu.exec(event.globalPos())

    def _ctx_enable_slot_grid(self) -> None:
        node_id = self.store.selection[0] if len(self.store.selection) == 1 else None
        def apply(doc):
            node = M.get_node(doc, node_id)
            return bool(node and M.enable_slot_grid(node))
        self.store.finish_edit()
        if self.store.mutate(apply, "拉伸物品格阵", reason="property"):
            self.toastRequested.emit("已拉伸成 2 行 × 2 列同尺寸物品格；可继续加行列或拖手柄拉伸。")

    def _ctx_update_grid(self, **changes) -> None:
        node_id = self.store.selection[0] if len(self.store.selection) == 1 else None
        def apply(doc):
            node = M.get_node(doc, node_id)
            return bool(node and M.update_slot_grid(node, **changes))
        self.store.finish_edit()
        if self.store.mutate(apply, "调整物品格阵", reason="property"):
            self.toastRequested.emit("已更新物品格阵列；固定大小时拖手柄按整行整列吸附。")
            if "fixedSize" in changes:
                self.contextCommandRequested.emit("slot_grid_refresh")

    def _ctx_step_grid(self, axis: str, delta: int) -> None:
        node = self.store.node(self.store.selection[0]) if len(self.store.selection) == 1 else None
        grid = M.get_slot_grid(node) if node else None
        if grid is None:
            return
        target = max(1, min(C.SLOT_GRID_MAX_COLS if axis == "cols" else C.SLOT_GRID_MAX_ROWS, grid[axis] + delta))
        if target != grid[axis]:
            self._ctx_update_grid(**{axis: target})

    def _ctx_set_grid_preset(self, rows: int, cols: int) -> None:
        self._ctx_update_grid(rows=rows, cols=cols, fixedSize=True)

    def _ctx_reset_slot_grid(self) -> None:
        node_id = self.store.selection[0] if len(self.store.selection) == 1 else None
        def apply(doc):
            node = M.get_node(doc, node_id)
            return bool(node and M.reset_slot_grid(node))
        self.store.finish_edit()
        if self.store.mutate(apply, "还原单个物品格", reason="property"):
            self.toastRequested.emit("已还原为单个物品格，保留当前单格大小与内容。")

    def _ctx_explode_grid(self) -> None:
        node_id = self.store.selection[0] if len(self.store.selection) == 1 else None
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

    def bring_selection_to_front(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = set(self.store.selection)
        def apply(doc):
            chosen = [n for n in doc["nodes"] if n["id"] in ids]
            rest = [n for n in doc["nodes"] if n["id"] not in ids]
            if doc["nodes"] == rest + chosen:
                return False
            doc["nodes"][:] = rest + chosen
            return True
        if self.store.mutate(apply, "置于顶层", reason="layer"):
            self.toastRequested.emit("已置于顶层")

    def send_selection_to_back(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = set(self.store.selection)
        def apply(doc):
            chosen = [n for n in doc["nodes"] if n["id"] in ids]
            rest = [n for n in doc["nodes"] if n["id"] not in ids]
            if doc["nodes"] == chosen + rest:
                return False
            doc["nodes"][:] = chosen + rest
            return True
        if self.store.mutate(apply, "置于底层", reason="layer"):
            self.toastRequested.emit("已置于底层")

    def toggle_selected_visible(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        nodes = self.store.selected_nodes()
        show = not all(n.get("visible", True) for n in nodes)
        def apply(doc):
            changed = False
            for n in doc["nodes"]:
                if n["id"] in ids and bool(n.get("visible", True)) != show:
                    n["visible"] = show
                    changed = True
            return changed
        if self.store.mutate(apply, "显示所选模块" if show else "隐藏所选模块", reason="layer"):
            self.toastRequested.emit("已显示所选模块" if show else "已隐藏所选模块 · 可在左侧「图层」用眼睛重新显示")

    def toggle_selected_locked(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        nodes = self.store.selected_nodes()
        lock = not all(n.get("locked", False) for n in nodes)
        def apply(doc):
            changed = False
            for n in doc["nodes"]:
                if n["id"] in ids and bool(n.get("locked", False)) != lock:
                    n["locked"] = lock
                    changed = True
            return changed
        if self.store.mutate(apply, "锁定所选模块" if lock else "解锁所选模块", reason="layer"):
            self.toastRequested.emit("已锁定所选模块（右键或图层面板可解锁）" if lock else "已解锁所选模块")

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_down = True
            if not self.drag:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.escapePressed.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            if not self.store.selection:
                return
            step = 10.0 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
            dx, dy = 0.0, 0.0
            if key == Qt.Key.Key_Left:
                dx = -step
            elif key == Qt.Key.Key_Right:
                dx = step
            elif key == Qt.Key.Key_Up:
                dy = -step
            else:
                dy = step
            ids = list(self.store.selection)
            self.store.live_edit(lambda doc: M.nudge_nodes(doc, ids, dx, dy),
                                 key="canvas:nudge", label="微调模块位置", reason="geometry")
            self._nudge_timer.start(520)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_down = False
            if not self.drag:
                self._set_default_cursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event) -> None:
        self.space_down = False
        self._hover_handle_name = None
        if self.drag and self.drag.get("mode") == "pan":
            self._end_stale_pan()
        super().focusOutEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit_mode:
            if self.scroll_edit_id:
                self._fit_scroll_edit_page(self.scroll_edit_id)
            else:
                self.fit_to_view()
        else:
            self._clamp_origin()

    # ------------------------------------------------------------------ Store 回调 / 编辑命令
    def _on_store_changed(self, reason: str) -> None:
        # 任何文档编辑（移动、缩放、撤销、属性修改等）都可能让选区不再等于原框的范围；
        # 收起保留框，避免继续显示一个已过期、与当前选中不一致的范围。纯选择变化不走这里。
        if self.selection_frame is not None:
            self.selection_frame = None
            self._hover_handle_name = None
            self._sync_march()
        self._invalidate_view_doc()
        if reason == "load":
            self.scroll_edit_id = None
            self._scroll_edit_view = None
            self.guides = []
            self.marquee = None
            self.drag = None
            self.fit_mode = True
            self._hover_handle_name = None
            QTimer.singleShot(0, self.fit_to_view)
        elif self.scroll_edit_id and not self.scroll_edit_supported(self.store.node(self.scroll_edit_id)):
            # 长页被旋转/隐藏/删除时自动退出投影并还原进入前的视图，不留下半套模式状态。
            self.scroll_edit_id = None
            self._restore_scroll_edit_view()
        self.update()

    def _finish_nudge(self) -> None:
        if self.store.active_edit and self.store.active_edit.get("key") == "canvas:nudge":
            self.store.finish_edit()

    def delete_selected(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        self.store.mutate(lambda doc: M.delete_nodes(doc, ids), "删除模块", selection=[], reason="structure")
        self.toastRequested.emit(f"已删除 {len(ids)} 个模块 · Ctrl+Z 可撤销")

    def copy_selection(self) -> None:
        if self.preview or not self.store.selection:
            return
        payload = M.copy_payload(self.store.doc, self.store.selection)
        if payload:
            self.clipboard = payload
            self.paste_cascade = 0
            self.toastRequested.emit(f"已复制 {len(payload['nodes'])} 个模块")

    def cut_selection(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        payload = M.copy_payload(self.store.doc, self.store.selection)
        if not payload:
            return
        self.clipboard = payload
        self.paste_cascade = 0
        ids = list(self.store.selection)
        self.store.mutate(lambda doc: M.delete_nodes(doc, ids), "剪切模块", selection=[], reason="structure")
        self.toastRequested.emit(f"已剪切 {len(payload['nodes'])} 个模块")

    def paste_clipboard(self) -> None:
        if self.preview or not self.clipboard:
            return
        new_ids = []

        def apply(doc):
            new_ids.extend(M.paste_payload(doc, self.clipboard, self.paste_cascade))

        if self.store.mutate(apply, "粘贴模块", selection=None, reason="structure"):
            self.store.set_selection(new_ids)
            self.paste_cascade += 1
            self.toastRequested.emit(f"已粘贴 {len(new_ids)} 个模块")

    def duplicate_selection(self) -> None:
        if self.preview or not self.store.selection:
            return
        new_ids = []

        def apply(doc):
            new_ids.extend(M.duplicate_nodes(doc, self.store.selection))

        if self.store.mutate(apply, "复制模块", selection=None, reason="structure"):
            self.store.set_selection(new_ids)
            self.toastRequested.emit(f"已复制出 {len(new_ids)} 个副本")

    def select_all(self) -> None:
        if self.preview:
            return
        ids = [n["id"] for n in self.store.doc["nodes"] if not n.get("parentId") and n.get("visible", True)]
        self.store.set_selection(ids)

    def reorder_selection(self, direction: int) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        if self.store.mutate(lambda doc: M.reorder_nodes(doc, ids, direction),
                             "上移一层" if direction > 0 else "下移一层", reason="layer"):
            self.toastRequested.emit("已上移一层" if direction > 0 else "已下移一层")

    def group_selection(self) -> None:
        """把同层级的多个模块组成一个整体；按钮的背景/图标/文字可一起移动与编辑。"""
        if self.preview or len(self.store.selection) < 2:
            return
        ids = list(self.store.selection)
        self.store.finish_edit()
        try:
            changed = self.store.mutate(lambda doc: M.group_nodes(doc, ids) is not None,
                                        "组合模块", selection=ids, reason="structure")
        except ValueError as exc:
            self.toastRequested.emit(str(exc))
            return
        if changed:
            self.toastRequested.emit(f"已组合 {len(self.store.selection)} 个模块 · 拖动任一成员会整体移动，Ctrl+Shift+G 可取消组合")
        else:
            self.toastRequested.emit("所选模块已经属于同一个组合")

    def ungroup_selection(self) -> None:
        if self.preview or not self.store.selection:
            return
        if self.store.solo_group_member is not None:
            self.store.exit_group_member_edit()
        ids = list(self.store.selection)
        if self.store.mutate(lambda doc: M.ungroup_nodes(doc, ids), "取消组合",
                             selection=ids, reason="structure"):
            self.toastRequested.emit(f"已取消组合，{len(ids)} 个模块恢复为可单独编辑")
        else:
            self.toastRequested.emit("所选模块不在任何组合里")
