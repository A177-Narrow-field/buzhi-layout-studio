from __future__ import annotations

import copy
import re
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import get_app

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from app import catalog as C
from app import model as M
from app import modules as MOD
from app.main_window import MainWindow
from app.painting import DocumentRenderer
from app.storage import Storage


class GeometryAndHierarchyV164Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()  # 字体度量需要 QGuiApplication；这里不创建主窗口、不落盘。

    def test_scrollbar_side_offsets_defaults_normalization_and_metrics(self):
        node = MOD.build_item("base_scroll")[0]
        props = node["props"]
        self.assertEqual((props["scrollbarSide"], props["scrollbarOffsetX"], props["scrollbarOffsetY"]), ("right", 0, 0))
        self.assertEqual(M.normalise_node(copy.deepcopy(node)), node)
        rect = QRectF(0, 0, 360, 300)
        right = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual((right["track"].x(), right["track"].y(), right["track"].width(), right["track"].height()), (336, 16, 8, 268))
        self.assertEqual((right["body"].x(), right["body"].width()), (16, 312))
        props["scrollbarSide"] = "left"
        left = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual((left["track"].x(), left["body"].x(), left["body"].width()), (16, 32, 312))
        self.assertEqual(left["track"], QRectF(16, 16, 8, 268))
        props.update({"scrollbarWidth": 16, "scrollbarGap": 10, "scrollbarOffsetX": 6, "scrollbarOffsetY": 30})
        placed = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual((placed["track"].x(), placed["track"].y(), placed["track"].width()), (22, 46, 16))
        # v1.6.6：文字列避让轨道实际位置。左侧轨道右缘38 + 间距10 → 正文从48起，净宽296。
        self.assertEqual((placed["track"].bottom(), placed["body"].x(), placed["body"].width()), (284, 48, 296))
        props["scrollbarSide"] = "right"
        right_placed = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual(right_placed["track"].x(), 360 - 16 - 16 + 6)
        # 右侧轨道向页边右移后，左边留给文字的空间相应变大：334 - 间距10 - 左pad16 = 308。
        self.assertEqual((right_placed["body"].x(), right_placed["body"].width()), (16, 308))
        props["scrollbarOffsetY"] = -10
        raised = DocumentRenderer.scroll_metrics(props, rect)
        self.assertEqual((raised["track"].top(), raised["track"].bottom(), raised["track"].height()), (6, 284, 278))
        props["scrollbarOffsetX"] = 99999
        self.assertEqual(DocumentRenderer.scroll_metrics(props, rect)["track"].right(), 360)
        props["showScrollbar"] = False
        hidden = DocumentRenderer.scroll_metrics(props, rect)
        self.assertTrue(hidden["track"].isEmpty())
        self.assertEqual((hidden["body"].x(), hidden["body"].width()), (16, 328))
        raw = MOD.build_item("base_scroll")[0]
        raw["props"].update({"scrollbarSide": "somewhere", "scrollbarOffsetX": 999999, "scrollbarOffsetY": -999999})
        normalized = M.normalise_node(raw)["props"]
        self.assertEqual((normalized["scrollbarSide"], normalized["scrollbarOffsetX"], normalized["scrollbarOffsetY"]), ("right", 20000, -20000))

    def test_parent_metadata_validation_and_legacy_normalization(self):
        scroll = MOD.build_item("base_scroll")[0]
        button = MOD.build_item("base_button")[0]
        other = MOD.build_item("base_panel")[0]
        button["parentId"] = scroll["id"]
        old = copy.deepcopy(scroll)
        self.assertNotIn("parentId", old)
        self.assertEqual(M.normalise_node(old), old)
        doc = M.create_blank_document()
        doc["nodes"] = [scroll, button]
        normalized = M.normalise_document(doc)
        self.assertEqual(normalized["nodes"][1]["parentId"], scroll["id"])
        self.assertEqual(M.scroll_children(normalized, scroll["id"]), [normalized["nodes"][1]])
        self.assertEqual([n["id"] for n in M.top_level_nodes(normalized)], [scroll["id"]])
        # 悬空引用、普通模块充当父级、自己引用自己都不能留下孤儿关系。
        bad = M.create_blank_document()
        child = copy.deepcopy(button)
        child["parentId"] = "missing_parent"
        panel_child = copy.deepcopy(button)
        panel_child["id"] = "child_of_panel"
        panel_child["parentId"] = other["id"]
        self_ref = copy.deepcopy(other)
        self_ref["id"] = "self_parent"
        self_ref["parentId"] = "self_parent"
        scroll_child = copy.deepcopy(scroll)
        scroll_child["id"] = "scroll_not_parent"
        scroll_child["parentId"] = scroll["id"]
        bad["nodes"] = [scroll, other, child, panel_child, self_ref, scroll_child]
        clean = M.normalise_document(bad)
        for node in clean["nodes"][2:]:
            self.assertNotIn("parentId", node)

    def test_duplicate_copy_paste_templates_and_delete_include_descendants(self):
        scroll = MOD.build_item("base_scroll")[0]
        child = MOD.build_item("base_button")[0]
        child.update({"id": "inside_child", "parentId": scroll["id"]})
        child["frame"].update({"x": 31, "y": 225})
        doc = M.create_blank_document()
        doc["nodes"] = [scroll, child]
        # 复制长页：副本必须带子模块，子模块挂在副本下且页面内坐标不变。
        copy_ids = M.duplicate_nodes(doc, [scroll["id"]], offset=18)
        self.assertEqual(copy_ids, [doc["nodes"][-2]["id"]])
        new_parent, new_child = doc["nodes"][-2:]
        self.assertEqual((new_parent["frame"]["x"], new_parent["frame"]["y"]), (scroll["frame"]["x"] + 18, scroll["frame"]["y"] + 18))
        self.assertEqual(new_child["parentId"], new_parent["id"])
        self.assertEqual((new_child["frame"]["x"], new_child["frame"]["y"]), (31, 225))
        self.assertEqual(len(M.scroll_children(doc, new_parent["id"])), 1)
        # 复制副本后删掉它：子模块一同消失，还能用一次撤销整体恢复。
        before = len(doc["nodes"])
        M.delete_nodes(doc, [new_parent["id"]])
        self.assertEqual(len(doc["nodes"]), before - 2)
        self.assertEqual([n["id"] for n in doc["nodes"]], [scroll["id"], child["id"]])
        # 复制原长页 -> 粘贴得到完整层级，位置偏移而子模块局部坐标保持。
        payload = M.copy_payload(doc, [scroll["id"]])
        self.assertEqual([n["id"] for n in payload["nodes"]], [scroll["id"], child["id"]])
        pasted = M.paste_payload(doc, payload, 0)
        self.assertEqual(len(pasted), 2)
        pasted_parent, pasted_child = doc["nodes"][-2:]
        self.assertNotIn(pasted_parent["id"], (scroll["id"], child["id"]))
        self.assertEqual(pasted_child["parentId"], pasted_parent["id"])
        self.assertEqual((pasted_child["frame"]["x"], pasted_child["frame"]["y"]), (31, 225))
        self.assertEqual((pasted_parent["frame"]["x"], pasted_parent["frame"]["y"]), (scroll["frame"]["x"] + 18, scroll["frame"]["y"] + 18))
        # 只复制子模块会回到原长页下并稍微错开，不会变成画布顶层。
        only = M.copy_payload(doc, [child["id"]])
        pasted_child_ids = M.paste_payload(doc, only, 1)
        copy_of_child = M.get_node(doc, pasted_child_ids[0])
        self.assertEqual(copy_of_child["parentId"], scroll["id"])
        self.assertEqual((copy_of_child["frame"]["x"], copy_of_child["frame"]["y"]), (31 + 36, 225 + 36))
        # 存为模板再实例化：原长页的两个子模块都跟随新父长页，不变成顶层孤儿。
        nodes, bounds = M.relative_nodes(doc, [scroll["id"]])
        self.assertEqual(len(nodes), 3)
        self.assertEqual(bounds["width"], scroll["frame"]["width"])
        template_parent = nodes[0]
        self.assertEqual(template_parent["frame"]["x"], 0)
        self.assertEqual([n["parentId"] for n in nodes[1:]], [template_parent["id"]] * 2)
        fresh = M.instantiate_nodes(nodes, doc, cascade_step=1)
        self.assertEqual(len(fresh), 3)
        self.assertEqual([n["parentId"] for n in fresh[1:]], [fresh[0]["id"]] * 2)
        self.assertEqual(sorted(((n["frame"]["x"], n["frame"]["y"]) for n in fresh[1:])), [(31, 225), (67, 261)])

    def test_same_ratio_rebase_scales_children_while_other_ratio_leaves_page_coordinates(self):
        scroll = MOD.build_item("base_scroll")[0]
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": scroll["id"], "constraints": {"h": "center", "v": "bottom"}})
        child["frame"].update({"x": 31, "y": 225, "width": 100, "height": 40})
        doc = M.create_blank_document()
        doc["nodes"] = [scroll, child]
        doubled = M.rebase_for_screen(doc, 3840, 2160)
        self.assertEqual(doubled["nodes"][1]["frame"], {"x": 62, "y": 450, "width": 200, "height": 80})
        wider = M.rebase_for_screen(doc, 1920, 1200)
        after = wider["nodes"][1]
        self.assertEqual(after["frame"], child["frame"])
        self.assertEqual(after["parentId"], scroll["id"])
        self.assertEqual(after["constraints"], child["constraints"])


class GuiV164Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_v164_")
        self.storage = Storage(str(Path(self._tmp.name) / "用户数据"))
        self.win = MainWindow(self.storage)
        self.win.resize(1460, 920)
        self.win.show()
        self.pump(8)
        QTest.qWait(100)
        self.pump(3)

    def tearDown(self):
        try:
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

    def binding(self, scope, path, kind=None):
        return next(b["widget"] for b in self.win.inspector.bindings
                    if b["scope"] == scope and b["path"] == path and (kind is None or b["kind"] == kind))

    def load_nodes(self, nodes, select=None, mode=None):
        doc = M.create_blank_document()
        doc["nodes"] = nodes
        self.win.store.load(doc, project_id=None, dirty=False, save_status="new")
        if select is not None:
            self.win.store.set_selection(select)
        if mode:
            self.win.inspector.set_mode(mode)
        QTest.qWait(140)
        self.pump(5)

    def make_scroll_with_children(self, rotation=0, scroll_y=40):
        scroll = MOD.build_item("base_scroll")[0]
        scroll["frame"].update({"x": 360, "y": 180, "rotation": rotation})
        scroll["props"].update({"scrollY": scroll_y})
        child = MOD.build_item("base_button")[0]
        child.update({"parentId": scroll["id"], "name": "页面内按钮"})
        child["frame"].update({"x": 44, "y": 94, "width": 156, "height": 44})
        button2 = MOD.build_item("base_progress")[0]
        button2.update({"parentId": scroll["id"], "name": "页面内进度"})
        button2["frame"].update({"x": 40, "y": 152, "width": 220, "height": 40})
        return scroll, child, button2

    def wheel(self, doc_point, delta, modifiers=Qt.KeyboardModifier.NoModifier):
        canvas = self.win.canvas
        local = canvas.doc_to_widget(QPointF(*doc_point))
        event = QWheelEvent(QPointF(local), QPointF(canvas.mapToGlobal(local.toPoint())), QPoint(), QPoint(0, delta),
                            Qt.MouseButton.NoButton, modifiers, Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(canvas, event)
        self.pump(3)

    def test_scrollbar_png_and_svg_follow_side_offsets_and_colors(self):
        for side, offx, offy, color_a, color_b in (("right", 5, 30, "#0000ff", "#ff00ff"), ("left", 6, 12, "#00ff00", "#ff8800")):
            with self.subTest(side=side):
                node = MOD.build_item("base_scroll")[0]
                node["frame"].update({"x": 100, "y": 100, "width": 360, "height": 300})
                node["style"].update({"fill": "#000000", "fill2": "", "borderWidth": 0, "radius": 0, "shadow": False, "bevel": False})
                node["props"].update({"title": "", "subtitle": "", "scrollY": 70, "scrollbarSide": side, "scrollbarWidth": 16, "scrollbarGap": 8,
                                      "scrollbarRadius": 0, "scrollbarOffsetX": offx, "scrollbarOffsetY": offy,
                                      "scrollbarTrack": color_a, "scrollbarThumb": color_b, "scrollbarThumbStyle": "flat"})
                m = DocumentRenderer.scroll_metrics(node["props"], QRectF(0, 0, 360, 300))
                doc = M.create_blank_document()
                doc["nodes"] = [node]
                image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
                local_track, local_thumb = m["track"], m["thumb"]
                track = local_track.translated(100, 100)
                thumb = local_thumb.translated(100, 100)
                self.assertEqual((track.x(), track.y(), track.width(), track.height()),
                                 (433, 146, 16, 238) if side == "right" else (122, 128, 16, 256))
                # 逐像素核对轨道与滑块的位置（solid硬边，无抗锯齿）。
                for color, rect in ((QColor(color_a), track), (QColor(color_b), thumb)):
                    pts = [(x, y) for y in range(100, 400) for x in range(100, 460) if image.pixelColor(x, y).rgb() == color.rgb()]
                    self.assertTrue(pts)
                    self.assertEqual((min(x for x, y in pts), max(x for x, y in pts), min(y for x, y in pts), max(y for x, y in pts)),
                                     (round(rect.left()), round(rect.right()) - 1, round(rect.top()), round(rect.bottom()) - 1))
                svg = DocumentRenderer.export_svg(doc)
                self.assertIn(f'fill="{color_a}"', svg)
                self.assertIn(f'fill="{color_b}"', svg)
                self.assertIn(f'd="M{local_track.x():.2f},{local_track.y():.2f}', svg)
                self.assertIn(f'd="M{local_thumb.x():.2f},{local_thumb.y():.2f}', svg)

    def test_child_extends_scroll_range_but_hidden_child_does_not(self):
        scroll = MOD.build_item("base_scroll")[0]
        scroll["props"].update({"title": "", "subtitle": "", "content": ""})
        rect = QRectF(0, 0, 360, 300)
        empty = DocumentRenderer.scroll_metrics(scroll["props"], rect, [])
        self.assertEqual((empty["total_h"], empty["max_scroll"]), (0, 0))
        self.assertEqual(empty["thumb"], empty["track"])
        child = MOD.build_item("base_button")[0]
        child["parentId"] = scroll["id"]
        child["frame"].update({"x": 20, "y": 385, "width": 120, "height": 40})
        m = DocumentRenderer.scroll_metrics(scroll["props"], rect, [child])
        self.assertEqual((m["text_h"], m["child_bottom"], m["total_h"], m["max_scroll"]), (0, 425, 425, 157))
        self.assertLess(m["thumb"].height(), m["track"].height())
        scroll["props"]["scrollY"] = 157
        bottom = DocumentRenderer.scroll_metrics(scroll["props"], rect, [child])
        self.assertAlmostEqual(bottom["thumb"].bottom(), bottom["track"].bottom(), places=3)
        hidden = copy.deepcopy(child)
        hidden["visible"] = False
        self.assertEqual(DocumentRenderer.scroll_metrics(scroll["props"], rect, [hidden])["max_scroll"], 0)
        rotated = copy.deepcopy(child)
        rotated["frame"].update({"x": 20, "y": 300, "width": 100, "height": 20})
        rotated["rotation"] = 90
        self.assertAlmostEqual(DocumentRenderer.scroll_metrics(scroll["props"], rect, [rotated])["child_bottom"], 360, places=3)

    def test_nested_module_png_clips_to_body_scrolls_with_content_and_svg_is_equivalent(self):
        scroll = MOD.build_item("base_scroll")[0]
        scroll["frame"].update({"x": 100, "y": 100})
        scroll["style"].update({"radius": 0, "shadow": False, "borderWidth": 0})
        scroll["props"].update({"title": "", "subtitle": "", "content": "", "showScrollbar": False, "scrollbarWidth": 8})
        child = MOD.build_item("base_shape")[0]
        child.update({"parentId": scroll["id"], "name": "页面内红色卡片"})
        child["frame"].update({"x": 20, "y": 230, "width": 60, "height": 80})
        child["style"].update({"fill": "#ff0000", "fill2": "", "borderWidth": 0, "radius": 0, "corner": "square", "bevel": False, "shadow": False})
        doc = M.create_blank_document()
        doc["nodes"] = [scroll, child]
        m0 = DocumentRenderer.scroll_metrics(scroll["props"], QRectF(0, 0, 360, 300), [child])
        self.assertEqual((m0["total_h"], m0["max_scroll"], m0["body"].top()), (310, 42, 16))

        def red_box(image):
            pts = [(x, y) for y in range(100, 400) for x in range(100, 460) if image.pixelColor(x, y).name() == "#ff0000"]
            return (len(pts), min(x for x, y in pts), max(x for x, y in pts), min(y for x, y in pts), max(y for x, y in pts)) if pts else None

        for pixel in (False, True):
            with self.subTest(pixel=pixel):
                image = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel)
                box = red_box(image)
                # 像素风为硬边精确外框；普通抗锯齿在四边各收约1px纯色，位置容差同为1px。
                tolerance = 0.01 if pixel else 1.05
                for actual, expected in zip(box[1:3], (136, 195)):
                    self.assertAlmostEqual(actual, expected, delta=tolerance)
                for actual, expected in zip((box[3], box[4]), (346, 383)):
                    self.assertAlmostEqual(actual, expected, delta=tolerance)
                self.assertLess(box[0], 60 * 50)
                scroll["props"]["scrollY"] = 42
                moved = red_box(DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=pixel))
                for actual, expected in zip(moved[1:3], (136, 195)):
                    self.assertAlmostEqual(actual, expected, delta=tolerance)
                for actual, expected in zip((moved[3], moved[4]), (304, 383)):
                    self.assertAlmostEqual(actual, expected, delta=tolerance)
                self.assertGreater(moved[0], box[0] * 1.8)  # 完整露出后面积明显比裁切时大
                self.assertGreater(moved[0], 2800 if not pixel else 3500)
                scroll["props"]["scrollY"] = 0
        svg0 = DocumentRenderer.export_svg(doc)
        self.assertEqual(svg0.count(f'data-node-id="{child["id"]}"'), 1)
        self.assertIn('<g clip-path="url(#scrollclip', svg0)
        self.assertIn('transform="translate(16.00,16.00)"', svg0)
        self.assertIn('fill="#ff0000"', svg0)
        scroll["props"]["scrollY"] = 42
        svg1 = DocumentRenderer.export_svg(doc)
        self.assertIn('transform="translate(16.00,-26.00)"', svg1)
        child["visible"] = False
        hidden_svg = DocumentRenderer.export_svg(doc)
        self.assertNotIn(f'data-node-id="{child["id"]}"', hidden_svg)
        self.assertIsNone(red_box(DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)))

    def test_all_nested_painter_types_intersect_clip_and_never_cover_header_or_leak_below_page(self):
        # 回归：按钮、面板、滑块等绘制时设置自己的圆角裁切，必须与父长页正文裁切相交而不是替换它。
        # 用「同一页面有/无子模块」的像素差判断；父表面和背景保持不变，因此任何差异都在正文视口外。
        module_types = ("base_panel", "base_button", "base_label", "base_slot", "base_image", "base_progress", "base_slider", "base_shape",
                        "mc_panel", "mc_button", "mc_label", "mc_slot", "mc_image", "mc_progress", "mc_slider", "mc_shape")
        for typ in module_types:
            with self.subTest(type=typ):
                try:
                    child = MOD.build_item(typ)[0]
                except KeyError:
                    continue  # 该风格没有对应类型的模板时无需渲染
                scroll = MOD.build_item("base_scroll")[0]
                scroll["frame"].update({"x": 40, "y": 40, "width": 360, "height": 300})
                scroll["props"].update({"content": "", "title": "固定标题", "subtitle": "固定副标题", "showScrollbar": False})
                scroll["style"].update({"shadow": False, "radius": 0, "bevel": False, "borderWidth": 0})
                child["parentId"] = scroll["id"]
                child["style"]["shadow"] = True
                doc = M.create_blank_document()
                doc["screen"]["background"] = {"type": "transparent", "from": "#00000000", "to": "", "angle": 90, "image": "", "imageOpacity": 100, "imageFit": "cover"}
                doc["nodes"] = [scroll]
                baseline = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
                m = DocumentRenderer.scroll_metrics(scroll["props"], QRectF(0, 0, 360, 300), [])
                body_left, body_top, body_right, body_bottom = m["body"].left() + 40, m["body"].top() + 40, m["body"].right() + 40, m["body"].bottom() + 40
                for content_y in (-30, 280):
                    # 内容坐标 -30 会从正文顶部探进固定标题区；280 向下越过正文底和整张长页。
                    child["frame"]["y"] = content_y
                    rendered = DocumentRenderer.render_to_image(doc, 1.0, background=False, pixel=True)
                    leaks = []
                    for y in range(30, 361):
                        for x in range(30, 411):
                            if rendered.pixelColor(x, y) != baseline.pixelColor(x, y):
                                if not (body_left < x < body_right and body_top < y < body_bottom):
                                    leaks.append((x, y))
                    self.assertEqual(leaks[:8], [], f"{typ} 在内容Y={content_y}时越过正文裁切")

    def test_library_click_and_explicit_drop_embed_into_selected_long_page_only_on_body(self):
        scroll, first, _second = self.make_scroll_with_children()
        # 用当前滚动偏移40的可见正文中心插入：保存的Y应包含偏移，视觉上就在当前看得到的正文中央。
        scroll["props"]["scrollY"] = 40
        self.load_nodes([scroll], [scroll["id"]], mode="simple")
        f = scroll["frame"]
        m = DocumentRenderer.scroll_metrics(scroll["props"], QRectF(0, 0, f["width"], f["height"]), [])
        self.win.library_panel.default_text_enabled = True
        self.win.add_library_item("base_button")
        self.pump(4)
        doc = self.win.store.doc
        button = next(n for n in doc["nodes"] if n["type"] == "button")
        self.assertEqual(button["parentId"], scroll["id"])
        self.assertEqual(self.win.store.selection, [button["id"]])
        self.assertAlmostEqual(button["frame"]["y"] + button["frame"]["height"] / 2, m["body"].height() / 2 + 40, delta=20)
        # 当前选中子按钮时再点库项，不应误塞进按钮；它成为新的顶层模块。
        self.win.add_library_item("base_progress")
        self.pump(3)
        progress = next(n for n in self.win.store.doc["nodes"] if n["type"] == "progress")
        self.assertNotIn("parentId", progress)
        # 重新选长页，按落点拖入一个滑块：转换正文坐标并挂到长页。
        self.load_nodes([scroll, first, *[n for n in self.win.store.doc["nodes"] if n["id"] not in (scroll["id"], first["id"])]], [scroll["id"]])
        m = DocumentRenderer.scroll_metrics(scroll["props"], QRectF(0, 0, f["width"], f["height"]), M.scroll_children(self.win.store.doc, scroll["id"]))
        wanted_content_y = m["offset"] + 75
        drop = QPointF(f["x"] + m["body"].left() + 180, f["y"] + m["body"].top() - m["offset"] + wanted_content_y)
        self.win.add_library_item("base_slider", drop_point=drop)
        self.pump(4)
        slider = next(n for n in self.win.store.doc["nodes"] if n["type"] == "slider")
        self.assertEqual(slider["parentId"], scroll["id"])
        self.assertAlmostEqual(slider["frame"]["x"] + slider["frame"]["width"] / 2, 180, delta=1)
        self.assertAlmostEqual(slider["frame"]["y"] + slider["frame"]["height"] / 2, m["offset"] + 75, delta=1)
        # 在长页头部/外部放：不属于正文视口，保留为普通顶层模块。
        for point in (QPointF(f["x"] + 4, f["y"] + 4), QPointF(f["x"] + f["width"] + 80, f["y"] + 200)):
            before = len(self.win.store.doc["nodes"])
            self.win.add_library_item("base_shape", drop_point=point)
            self.pump(3)
            added = self.win.store.node(self.win.store.doc["nodes"][-1]["id"])
            self.assertEqual(len(self.win.store.doc["nodes"]), before + 1)
            self.assertNotIn("parentId", added)
            self.assertNotEqual(added["type"], "scroll")
        # 不能把另一个长页嵌套进长页：保持普通顶层。
        self.win.store.set_selection([scroll["id"]])
        self.win.add_library_item("base_scroll")
        self.pump(3)
        self.assertNotIn("parentId", self.win.store.doc["nodes"][-1])

    def test_canvas_hits_drag_selected_child_and_its_bounds_follow_parent_rotation_and_scroll(self):
        scroll, child, other = self.make_scroll_with_children(rotation=17, scroll_y=35)
        self.load_nodes([scroll, child, other])
        canvas = self.win.canvas
        t = canvas._child_widget_transform(child)
        self.assertIsNotNone(t)
        center = t.map(QPointF(child["frame"]["width"] / 2, child["frame"]["height"] / 2))
        self.assertAlmostEqual(center.x(), canvas._node_center_widget(child).x(), places=4)
        self.assertEqual(canvas._hit_node(center), child["id"])
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, center.toPoint())
        self.pump(4)
        self.assertEqual(self.win.store.selection, [child["id"]])
        centers = canvas._handle_centers(child)
        self.assertAlmostEqual(centers["nw"].x(), t.map(QPointF(0, 0)).x(), places=4)
        self.assertAlmostEqual(centers["se"].y(), t.map(QPointF(child["frame"]["width"], child["frame"]["height"])).y(), places=4)
        polygon = canvas._child_widget_polygon(child)
        self.assertTrue(polygon.containsPoint(center, Qt.FillRule.OddEvenFill))
        # 滚出视口后同一位置不再命中内嵌按钮，而命中父长页。
        self.win.store.mutate(lambda doc: doc["nodes"][0]["props"].__setitem__("scrollY", 220), "测试滚动", reason="property")
        self.pump(3)
        self.assertEqual(canvas._hit_node(center), scroll["id"])
        # 右侧图层把内嵌项缩进放在父长页下面，而不是当直属图层。
        layers = self.win.layers_panel
        rows = layers._layer_nodes()
        self.assertEqual([r[0]["id"] for r in rows], [scroll["id"], other["id"], child["id"]])
        self.assertEqual([r[1] for r in rows], [0, 1, 1])
        layers.refresh()
        self.pump(2)
        row_parent = layers.rows[scroll["id"]]
        row_child = layers.rows[child["id"]]
        self.assertGreater(row_child.layout().contentsMargins().left(), row_parent.layout().contentsMargins().left())
        self.assertIn("内嵌于长页", row_child.name_label.toolTip())

    def test_child_inspector_edits_page_coordinates_and_canvas_drag_moves_relative_to_parent(self):
        scroll, child, other = self.make_scroll_with_children()
        self.load_nodes([scroll, child, other], [child["id"]], mode="simple")
        self.assertTrue(any("页面内容坐标" in label.text() for label in self.win.inspector.content.findChildren(QLabel)))
        x = self.binding("node", "frame.x", "unit")
        y = self.binding("node", "frame.y", "unit")
        x.spin.setValue(73)
        y.spin.setValue(118)
        self.win.store.finish_edit()
        self.pump(4)
        changed = self.win.store.node(child["id"])
        self.assertEqual((changed["frame"]["x"], changed["frame"]["y"]), (73, 118))
        self.assertEqual((scroll["frame"]["x"], scroll["frame"]["y"]), (360, 180))
        # 在画布上直接拖动子模块：父长页不动，局部坐标随拖动变化，并保留 parentId。
        canvas = self.win.canvas
        history_before = len(self.win.store.past)
        start = canvas._child_widget_transform(changed).map(QPointF(changed["frame"]["width"] / 2, changed["frame"]["height"] / 2))
        dx, dy = round(48 * canvas.zoom), round(24 * canvas.zoom)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start.toPoint())
        self.pump(1)
        for k in range(1, 5):
            QTest.mouseMove(canvas, start.toPoint() + QPoint(round(dx * k / 4), round(dy * k / 4)))
            self.pump(1)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start.toPoint() + QPoint(dx, dy))
        self.pump(5)
        moved = self.win.store.node(child["id"])
        self.assertEqual(moved["parentId"], scroll["id"])
        self.assertAlmostEqual(moved["frame"]["x"], 73 + 48, delta=2)
        self.assertAlmostEqual(moved["frame"]["y"], 118 + 24, delta=2)
        parent_frame = self.win.store.node(scroll["id"])["frame"]
        self.assertEqual(tuple(parent_frame[k] for k in ("x", "y", "width", "height")), (360, 180, 380, 300))
        self.assertEqual(len(self.win.store.past), history_before + 1)
        self.assertIn("移动", self.win.store.past[-1]["label"])

    def test_wheel_scrolls_hovered_page_over_child_without_selection_while_ctrl_only_zooms(self):
        scroll, child, other = self.make_scroll_with_children(scroll_y=25)
        scroll["props"]["content"] = "\n".join(f"滚轮线性测试第 {i} 行" for i in range(40))
        self.load_nodes([scroll, child, other])
        canvas = self.win.canvas
        # 用子按钮中心：v1.9.1 悬停在长页内嵌模块上就滚父长页，不再要求先选中。
        point = canvas._child_widget_transform(child).map(QPointF(child["frame"]["width"] / 2, child["frame"]["height"] / 2))
        doc_point = canvas.widget_to_doc(point)
        unselected_zoom = canvas.zoom
        self.wheel((doc_point.x(), doc_point.y()), -120)
        after_scroll = self.win.store.node(scroll["id"])["props"]["scrollY"]
        self.assertAlmostEqual(after_scroll, 25 + 120.0 / unselected_zoom, places=2)
        self.assertEqual(canvas.zoom, unselected_zoom)
        self.assertEqual(len(self.win.store.past), 0)
        # 之后即使选中长页，也沿用同一套线性滚动，连续轮次合并为一步撤销。
        self.win.store.set_selection([scroll["id"]])
        self.pump(3)
        start_zoom = canvas.zoom
        self.wheel((doc_point.x(), doc_point.y()), -120)
        second_scroll = self.win.store.node(scroll["id"])["props"]["scrollY"]
        self.assertGreater(second_scroll, after_scroll)
        self.assertEqual(canvas.zoom, start_zoom)
        self.assertEqual(len(self.win.store.past), 0)
        after_scroll = second_scroll
        self.wheel((doc_point.x(), doc_point.y()), -120)
        self.assertGreater(self.win.store.node(scroll["id"])["props"]["scrollY"], after_scroll)
        self.win.store.finish_edit()
        self.assertEqual(len(self.win.store.past), 1)
        self.assertEqual(self.win.store.undo_label, "滚动长页内容")
        scroll_before_zoom = self.win.store.node(scroll["id"])["props"]["scrollY"]
        # Ctrl + 向上滚轮：优先缩放画布，不改变长页滚动位置；锚点在指针处。
        self.wheel((doc_point.x(), doc_point.y()), 120, Qt.KeyboardModifier.ControlModifier)
        self.assertGreater(canvas.zoom, start_zoom * 1.1)
        self.assertEqual(self.win.store.node(scroll["id"])["props"]["scrollY"], scroll_before_zoom)
        self.assertEqual(len(self.win.store.past), 1)
        zoomed = canvas.zoom
        # Ctrl+向下滚轮缩回，同样不动长页。
        self.wheel((doc_point.x(), doc_point.y()), -120, Qt.KeyboardModifier.ControlModifier)
        self.assertLess(canvas.zoom, zoomed)
        self.assertEqual(self.win.store.node(scroll["id"])["props"]["scrollY"], scroll_before_zoom)
        # 普通区域不按 Ctrl 仍是直接缩放，不回归用户原来习惯。
        plain_zoom = canvas.zoom
        self.wheel((1000, 800), 120)
        self.assertGreater(canvas.zoom, plain_zoom)

    def test_inspector_adjusts_scrollbar_position_live_and_resets_top(self):
        scroll, child, other = self.make_scroll_with_children(scroll_y=30)
        self.load_nodes([scroll, child, other], [scroll["id"]], mode="simple")
        side = self.binding("node", "props.scrollbarSide", "select")
        self.assertIn("左侧", side.itemText(side.findData("left")))
        side.setCurrentIndex(side.findData("left"))
        self.pump(4)
        self.assertEqual(self.win.store.node(scroll["id"])["props"]["scrollbarSide"], "left")
        # v1.9.0：精简直接给出字体、字号、行高和内边距；高级滚动条偏移、显示开关、滚动位置仍在完整模式。
        simple_paths = {b["path"] for b in self.win.inspector.bindings if b["scope"] == "node"}
        for path in ("props.scrollbarSide", "props.scrollbarWidth", "props.fontFamily", "props.fontSize", "props.titleSize", "props.backgroundOpacity"):
            self.assertIn(path, simple_paths)
        for advanced in ("props.scrollbarOffsetX", "props.scrollbarOffsetY", "props.scrollY", "props.showScrollbar"):
            self.assertNotIn(advanced, simple_paths)
        self.assertFalse(any(b.text() == "回到长页顶部" for b in self.win.inspector.content.findChildren(QPushButton)))
        self.win.inspector.set_mode("full")
        QTest.qWait(120)
        self.pump(4)
        ox = self.binding("node", "props.scrollbarOffsetX", "unit")
        oy = self.binding("node", "props.scrollbarOffsetY", "unit")
        ox.spin.setValue(9)
        oy.spin.setValue(18)
        self.win.store.finish_edit()
        self.pump(4)
        props = self.win.store.node(scroll["id"])["props"]
        self.assertEqual((props["scrollbarOffsetX"], props["scrollbarOffsetY"]), (9, 18))
        metrics = DocumentRenderer.scroll_metrics(props, QRectF(0, 0, scroll["frame"]["width"], scroll["frame"]["height"]), self.win.canvas._children_of(scroll))
        self.assertEqual((metrics["side"], metrics["track"].x()), ("left", 16 + 9))
        self.assertEqual(metrics["track"].y(), 16 + 18)
        self.assertAlmostEqual(metrics["body"].x(), metrics["track"].right() + props["scrollbarGap"], places=3)
        self.assertAlmostEqual(metrics["body"].right(), scroll["frame"]["width"] - 16, places=3)
        self.assertIn("左侧", self.binding("node", "props.scrollbarSide", "select").itemText(1))
        self.assertTrue(any("水平微调" in label.text() or "向右为正" in label.text() for label in self.win.inspector.content.findChildren(QLabel)))
        reset = next(b for b in self.win.inspector.content.findChildren(QPushButton) if b.text() == "回到长页顶部")
        reset.click()
        self.pump(4)
        self.assertEqual(self.win.store.node(scroll["id"])["props"]["scrollY"], 0)
        self.assertEqual(self.win.store.undo_label, "回到长页顶部")


if __name__ == "__main__":
    unittest.main()
