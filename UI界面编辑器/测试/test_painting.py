# -*- coding: utf-8 -*-
"""渲染与导出测试（离屏 Qt）：PNG 像素、透明背景、SVG 合法性与回归点。"""
from __future__ import annotations

import copy
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from qt_test_utils import ROOT, get_app  # noqa: F401

from app import catalog as C
from app import model as M
from app import painting
from app.painting import DocumentRenderer, parse_color
from app.storage import Storage


class ColorTests(unittest.TestCase):
    def test_parse_color_supports_rrggbb_and_rrggbbaa(self):
        c = parse_color("#112233")
        self.assertEqual((c.red(), c.green(), c.blue(), c.alpha()), (17, 34, 51, 255))
        c = parse_color("#11223380")
        self.assertEqual((c.red(), c.green(), c.blue()), (17, 34, 51))
        self.assertAlmostEqual(c.alpha(), 128, delta=1)
        self.assertTrue(parse_color("#abcdef00").alpha() == 0)
        # 非法值回退，不让 AI 写的坏颜色导致渲染崩溃
        self.assertTrue(parse_color("not-a-color", "#123456").isValid())
        self.assertEqual(parse_color("not-a-color", "#123456").name(), "#123456")


class ImageRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()
        cls.storage = Storage(tempfile.mkdtemp(prefix="buzhi_test_paint_"))
        cls.examples = [(e, cls.storage.load_example(e["file"])) for e in cls.storage.list_examples()]

    def test_all_examples_render_expected_size_and_are_not_blank(self):
        self.assertEqual(len(self.examples), 6)
        for e, doc in self.examples:
            with self.subTest(e["title"]):
                img = DocumentRenderer.render_to_image(doc, 1.0)
                self.assertEqual((img.width(), img.height()), (doc["screen"]["width"], doc["screen"]["height"]))
                self.assertFalse(img.isNull())
                # 抽若干点，确认不是全透明 / 纯黑
                alpha_values = [img.pixelColor(x, y).alpha() for x in (10, img.width() // 2, img.width() - 10)
                                for y in (10, img.height() // 2, img.height() - 10)]
                if "HUD" in e["title"]:
                    self.assertTrue(any(a == 0 for a in alpha_values))   # 透明画布
                    self.assertGreater(img.pixelColor(60, 60).alpha(), 200)  # 但任务面板内部不透明
                else:
                    self.assertTrue(all(a == 255 for a in alpha_values))
                self.assertGreater(len({img.pixelColor(x, y).rgb() for x in range(0, img.width(), max(1, img.width() // 20))
                                        for y in range(0, img.height(), max(1, img.height() // 20))}), 4)

    def test_hud_keeps_transparent_pixels(self):
        hud = next(doc for e, doc in self.examples if "HUD" in e["title"])
        img = DocumentRenderer.render_to_image(hud, 1.0)
        for pt in ((0, 0), (img.width() - 1, 0), (img.width() - 1, img.height() - 1), (240, 150)):
            self.assertEqual(img.pixelColor(*pt).alpha(), 0, f"pixel {pt} 应透明")
        # (16,16) 正落在面板的切角缺口上仍透明；面板内部是 96% 不透明度的深色底。
        self.assertEqual(img.pixelColor(16, 16).alpha(), 0)
        self.assertGreater(img.pixelColor(60, 60).alpha(), 200)

    def test_two_x_render_is_double_resolution(self):
        doc = next(d for e, d in self.examples if "星港" in e["title"])
        img = DocumentRenderer.render_to_image(doc, 2.0)
        self.assertEqual((img.width(), img.height()), (1920, 1080))
        self.assertEqual(img.pixelColor(100, 100).alpha(), 255)

    def test_explicit_square_corner_and_button_hotkey_in_png_and_svg(self):
        """v1.1.0：直角忽略半径（直角不是把圆角调到0的隐藏技巧）；按键提示在 PNG/SVG 都是独立键帽。"""
        doc = M.create_blank_document("直角与键帽")
        doc["screen"].update({"width": 320, "height": 140})
        doc["screen"]["background"].update({"type": "transparent", "image": ""})
        node = C.create_node("button", {
            "frame": {"x": 20, "y": 24, "width": 220, "height": 56},
            "style": {"fill": "#cc8844", "fill2": "", "border": "#00000000", "borderWidth": 0, "shadow": False,
                      "bevel": False, "radius": 26, "corner": "square", "opacity": 100},
            "props": {"label": "存点", "icon": "", "hotkey": "", "textColor": "#ffffff", "fontSize": 18, "letterSpacing": 0},
        })
        doc["nodes"] = [node]
        square = DocumentRenderer.render_to_image(doc, 1.0)
        # 圆角26会把左上角切空；显式直角即使 radius仍为26也应完整填充。
        self.assertEqual(square.pixelColor(21, 25).alpha(), 255)
        self.assertEqual(square.pixelColor(21, 25).name(), "#cc8844")
        round_doc = copy.deepcopy(doc)
        round_doc["nodes"][0]["style"]["corner"] = "round"
        rounded = DocumentRenderer.render_to_image(round_doc, 1.0)
        self.assertEqual(rounded.pixelColor(21, 25).alpha(), 0)
        # 无键帽 vs 有键帽：右侧键帽区域必须实际绘制，且旧按钮不带键帽也不变。
        without = bytes(square.constBits())
        node["props"]["hotkey"] = "E"
        with_key = DocumentRenderer.render_to_image(doc, 1.0)
        self.assertNotEqual(bytes(with_key.constBits()), without)
        changed = 0
        for x in range(190, 233):
            for y in range(38, 66):
                if with_key.pixelColor(x, y) != square.pixelColor(x, y):
                    changed += 1
        self.assertGreater(changed, 20)
        svg = DocumentRenderer.export_svg(doc)
        root = ET.fromstring(svg)
        texts = [t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text")]
        self.assertIn("存点", texts)
        self.assertIn("E", texts)
        self.assertRegex(svg, r'<rect[^>]+fill="#000000" fill-opacity="0\.169"[^>]+stroke="#ffffff"[^>]+stroke-opacity="0\.667"')
        self.assertNotRegex(svg, r'\b(?:fill|stroke|stop-color|flood-color)="#[0-9a-fA-F]{8}"')
        # 切角/圆角/默认旧示例仍然正常导出 SVG，不让新枚举影响旧样式。
        for e, sample in self.examples:
            with self.subTest(e["title"]):
                ET.fromstring(DocumentRenderer.export_svg(sample))

    def test_pixel_render_has_hard_edges_and_exports_all_examples(self):
        """Minecraft 参考用的像素风导出：椭圆边缘只有全透明/全不透明，不是半透明羽化。"""
        doc = M.create_blank_document("像素风测试")
        doc["screen"]["background"]["type"] = "transparent"
        node = C.create_node("shape", {"frame": {"x": 10, "y": 10, "width": 60, "height": 40}})
        node["props"]["shape"] = "ellipse"
        node["style"].update({"fill": "#ffcc00", "fill2": "", "border": "#00000000",
                              "borderWidth": 0, "shadow": False, "radius": 0})
        doc["nodes"] = [node]
        normal = DocumentRenderer.render_to_image(doc, 1.0)
        pixel = DocumentRenderer.render_to_image(doc, 1.0, pixel=True)
        normal_alpha = {normal.pixelColor(x, y).alpha() for x in range(normal.width()) for y in range(normal.height())}
        pixel_alpha = {pixel.pixelColor(x, y).alpha() for x in range(pixel.width()) for y in range(pixel.height())}
        self.assertGreater(len(normal_alpha), 10)  # 普通导出有抗锯齿过渡
        self.assertEqual(pixel_alpha, {0, 255})  # 像素风硬边，保留透明画布
        self.assertEqual(pixel.pixelColor(30, 30).name(), "#ffcc00")
        # 像素开关不改普通导出；五份示例都能像素风渲染，尺寸/透明内容正常。
        normal_again = DocumentRenderer.render_to_image(doc, 1.0)  # 保持对象存活，constBits 视图不悬空
        self.assertEqual(bytes(normal_again.constBits()), bytes(normal.constBits()))
        for e, sample in self.examples:
            with self.subTest(e["title"]):
                img = DocumentRenderer.render_to_image(sample, 1.0, pixel=True)
                self.assertEqual((img.width(), img.height()),
                                 (sample["screen"]["width"], sample["screen"]["height"]))
                self.assertFalse(img.isNull())
        hud = next(doc for e, doc in self.examples if "HUD" in e["title"])
        smooth = DocumentRenderer.render_to_image(hud, 1.0)
        hard = DocumentRenderer.render_to_image(hud, 1.0, pixel=True)
        self.assertEqual(hard.pixelColor(0, 0).alpha(), 0)
        self.assertNotEqual(bytes(hard.constBits()), bytes(smooth.constBits()))

    def test_vanilla_gray_controls_have_hard_bevel_in_png_and_svg(self):
        """原版灰控件：浅灰凸起亮/暗带和凹入槽位的方向必须正确，PNG 与 SVG 都保留。"""
        vanilla = next(doc for _e, doc in self.examples if doc["meta"]["name"] == "原版灰 · 工作台与背包")
        img = DocumentRenderer.render_to_image(vanilla, 1.0, pixel=True)
        color = lambda x, y: img.pixelColor(x, y).name()
        self.assertEqual([color(300, y) for y in range(41, 46)], ["#000000", "#ffffff", "#ffffff", "#c6c6c6", "#c6c6c6"])
        self.assertEqual([color(300, y) for y in range(323, 328)], ["#c6c6c6", "#555555", "#555555", "#000000", "#293b2e"])
        self.assertEqual([color(x, 100) for x in range(222, 226)], ["#000000", "#ffffff", "#ffffff", "#c6c6c6"])
        self.assertEqual([color(380, y) for y in (56, 57, 58, 59, 70, 71, 72, 73)],
                         ["#000000", "#ffffff", "#ffffff", "#c6c6c6", "#c6c6c6", "#555555", "#555555", "#000000"])
        # 空白合成格第 2 行第 2 列 (257,133) 18×18：上/左暗 #373737，中心 #8B8B8B，下/右白。
        self.assertEqual((color(260, 133), color(260, 134), color(260, 135)), ("#373737", "#373737", "#8b8b8b"))
        self.assertEqual((color(257, 138), color(258, 138), color(259, 138)), ("#373737", "#373737", "#8b8b8b"))
        self.assertEqual((color(260, 149), color(260, 150)), ("#ffffff", "#ffffff"))
        self.assertEqual((color(273, 138), color(274, 138)), ("#ffffff", "#ffffff"))
        svg = DocumentRenderer.export_svg(vanilla)
        self.assertGreater(svg.count('fill="#373737"'), 0)
        self.assertGreater(svg.count('fill="#555555"'), 0)
        self.assertIn("bevelclip", svg)
        self.assertGreater(svg.count('fill="#000000"'), 0)
        # 普通导出仍保留抗锯齿柔和样子，不能把默认风格替换成硬边。
        smooth = DocumentRenderer.render_to_image(vanilla, 1.0)
        self.assertNotEqual(bytes(img.constBits()), bytes(smooth.constBits()))

    def test_preview_pixmap_fits_within_box(self):
        doc = self.examples[1][1]
        pix = DocumentRenderer.render_to_pixmap(doc, 452, 212)
        self.assertFalse(pix.isNull())
        self.assertLessEqual(pix.width(), 452)
        self.assertLessEqual(pix.height(), 212)
        self.assertGreater(pix.width(), 100)

    def test_nodes_preview_transparent_and_nonempty(self):
        doc = self.examples[0][1]
        nodes = doc["nodes"][9:14]
        pix = DocumentRenderer.render_nodes_preview(nodes, 224, 122)
        self.assertFalse(pix.isNull())
        self.assertGreater(pix.width(), 0)
        self.assertGreater(pix.height(), 0)
        # 空模板至少返回一张透明图，不崩
        empty = DocumentRenderer.render_nodes_preview([], 100, 50)
        self.assertEqual((empty.width(), empty.height()), (100, 50))
        self.assertEqual(empty.toImage().pixelColor(0, 0).alpha(), 0)

    def test_invisible_nodes_are_skipped_by_default_but_drawable_for_export(self):
        doc = M.create_blank_document("可见性")
        doc["screen"]["background"]["type"] = "transparent"  # 透明底才能分辨是否绘制了隐藏节点
        doc["nodes"] = [C.create_node("shape", {"frame": {"x": 20, "y": 20, "width": 120, "height": 80},
                                                 "style": {"fill": "#ff0000", "fill2": "", "shadow": False, "borderWidth": 0, "radius": 0},
                                                 "visible": False})]
        visible_img = DocumentRenderer.render_to_image(doc, 1.0)
        self.assertEqual(visible_img.pixelColor(50, 50).alpha(), 0)
        all_img = DocumentRenderer.render_to_image(doc, 1.0, only_visible=False)
        self.assertEqual(all_img.pixelColor(50, 50).name(), "#ff0000")
        svg = DocumentRenderer.export_svg(doc)
        self.assertNotIn('data-node-id="%s"' % doc["nodes"][0]["id"], svg)


    def test_custom_background_fit_modes_transparent_base_png_and_svg(self):
        """v1.3.0：自己的背景图在透明底色上也画；cover/contain/stretch几何真实不同，alpha/opacity保留，SVG有对应适配。"""
        import base64
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QColor, QImage, QPainter
        art = QImage(20, 10, QImage.Format.Format_ARGB32)
        art.fill(QColor(0, 0, 0, 0))
        painter = QPainter(art)
        for index, color in enumerate(("#ff0000", "#00ff00", "#0000ff", "#ffff00")):
            painter.fillRect(index * 5, 0, 5, 10, QColor(color))
        painter.end()
        buffer = QBuffer()
        self.assertTrue(buffer.open(QIODevice.OpenModeFlag.WriteOnly))
        self.assertTrue(art.save(buffer, "PNG"))
        data_url = "data:image/png;base64," + base64.b64encode(bytes(buffer.data())).decode("ascii")
        buffer.close()
        doc = M.create_blank_document("自定义背景适配")
        doc["screen"].update({"width": 100, "height": 100})
        doc["screen"]["background"].update({"type": "transparent", "image": data_url, "imageOpacity": 100, "imageFit": "cover"})

        # cover（旧默认）：等比铺满100x100画布，源图放大到200x100，左右各裁50；可见的是源中间绿/蓝。
        cover = DocumentRenderer.render_to_image(M.normalise_document(doc), 1.0)
        self.assertEqual(cover.pixelColor(10, 50).name(), "#00ff00")
        self.assertEqual(cover.pixelColor(10, 10).name(), "#00ff00")
        self.assertEqual(cover.pixelColor(60, 50).name(), "#0000ff")
        self.assertEqual(cover.pixelColor(10, 50).alpha(), 255)

        # contain：等比缩到100x50、垂直居中(25..75)，上下透明；四色带各25px完整保留。
        contain_doc = copy.deepcopy(doc)
        contain_doc["screen"]["background"]["imageFit"] = "contain"
        contain = DocumentRenderer.render_to_image(M.normalise_document(contain_doc), 1.0)
        self.assertEqual(contain.pixelColor(10, 10).alpha(), 0)
        self.assertEqual(contain.pixelColor(60, 50).name(), "#0000ff")
        self.assertEqual(contain.pixelColor(10, 50).name(), "#ff0000")
        self.assertEqual(contain.pixelColor(90, 50).name(), "#ffff00")

        # stretch：非等比铺满整高整宽，四条色带各25px并覆盖到y=10。
        stretch_doc = copy.deepcopy(doc)
        stretch_doc["screen"]["background"]["imageFit"] = "stretch"
        stretch = DocumentRenderer.render_to_image(M.normalise_document(stretch_doc), 1.0)
        self.assertEqual(stretch.pixelColor(10, 10).name(), "#ff0000")
        self.assertEqual(stretch.pixelColor(30, 10).name(), "#00ff00")
        self.assertEqual(stretch.pixelColor(60, 90).name(), "#0000ff")
        self.assertEqual(stretch.pixelColor(90, 90).name(), "#ffff00")

        # 自定义背景图自己的不透明度：透明画布上alpha128，颜色仍是源颜色（半透明区不补底）。
        faded_doc = copy.deepcopy(doc)
        faded_doc["screen"]["background"]["imageOpacity"] = 50
        faded = DocumentRenderer.render_to_image(M.normalise_document(faded_doc), 1.0)
        pixel = faded.pixelColor(10, 50)
        self.assertTrue(125 <= pixel.alpha() <= 131, pixel.alpha())
        self.assertEqual(pixel.name(), "#00ff00")

        # SVG：透明底色不再提前return吞掉图片；三种适配分别映射slice/meet/none，opacity保留。
        for fit, aspect in (("cover", "xMidYMid slice"), ("contain", "xMidYMid meet"), ("stretch", "none")):
            svg_doc = copy.deepcopy(doc)
            svg_doc["screen"]["background"].update({"imageFit": fit, "imageOpacity": 50})
            svg = DocumentRenderer.export_svg(M.normalise_document(svg_doc))
            self.assertIn("data:image/png;base64,", svg)
            self.assertIn(f'preserveAspectRatio="{aspect}"', svg)
            self.assertIn('opacity="0.50"', svg)
            ET.fromstring(svg)


class SvgExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()
        cls.storage = Storage(tempfile.mkdtemp(prefix="buzhi_test_svg_"))
        cls.examples = [(e, cls.storage.load_example(e["file"])) for e in cls.storage.list_examples()]

    def test_every_example_exports_wellformed_parseable_svg(self):
        for e, doc in self.examples:
            with self.subTest(e["title"]):
                svg = DocumentRenderer.export_svg(doc)
                root = ET.fromstring(svg)
                self.assertTrue(root.tag.endswith("svg"))
                w, h = doc["screen"]["width"], doc["screen"]["height"]
                self.assertEqual(root.attrib["width"], str(w))
                self.assertEqual(root.attrib["height"], str(h))
                self.assertEqual(root.attrib["viewBox"], f"0 0 {w} {h}")
                for node in doc["nodes"]:
                    if node["visible"]:
                        self.assertIn(f'data-node-id="{node["id"]}"', svg)
                # 所有节点透明度 / 样式数据不包含非法 XML 控制字符
                ET.fromstring(svg)

    def test_eight_digit_colors_are_split_into_rgb_and_opacity(self):
        # 回归：早期版本把 #RRGGBBAA 直接写进 SVG fill/stroke，导出图会出现大片黑色。
        for e, doc in self.examples:
            svg = DocumentRenderer.export_svg(doc)
            self.assertEqual(re.findall(r'\b(?:fill|stroke|stop-color|flood-color)="#[0-9a-fA-F]{8}"', svg), [], e["title"])
        # 半透明示例色确实产生 opacity 属性
        doc = M.create_blank_document("透明度")
        doc["nodes"] = [C.create_node("panel", {"name": "半透明", "frame": {"x": 20, "y": 20, "width": 200, "height": 100},
                                                  "style": {"fill": "#11223380", "fill2": "#44556640", "border": "#aabbcc50", "borderWidth": 2}})]
        svg = DocumentRenderer.export_svg(doc)
        self.assertIn('stop-opacity="0.502"', svg)   # 渐变端点透明度
        self.assertIn('stop-opacity="0.251"', svg)
        self.assertIn('stroke-opacity="0.314"', svg)
        self.assertNotIn("stop-color-opacity", svg)
        self.assertNotIn("#11223380", svg)
        # 纯色半透明填充（无渐变）直接写 fill-opacity
        doc["nodes"][0]["style"]["fill2"] = ""
        doc["nodes"][0]["style"]["fill"] = "#11223380"
        solid_svg = DocumentRenderer.export_svg(doc)
        self.assertIn('fill="#112233" fill-opacity="0.502"', solid_svg)

    def test_svg_ellipse_uses_local_gradient_coordinates(self):
        # 回归：椭圆在 <g transform="translate(x,y)"> 中绘制，渐变坐标必须是局部的 0..w。
        doc = M.create_blank_document("椭圆渐变")
        doc["nodes"] = [C.create_node("shape", {"name": "星球", "frame": {"x": 640, "y": 120, "width": 300, "height": 300},
                                                 "props": {"shape": "ellipse"},
                                                 "style": {"fill": "#224466", "fill2": "#88ccaa", "gradientAngle": 135, "borderWidth": 0}})]
        svg = DocumentRenderer.export_svg(doc)
        root = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        ellipse = next(p for p in root.findall(f".//{ns}path") if p.attrib.get("fill", "").startswith("url(#g"))
        self.assertRegex(ellipse.attrib["fill"], r"^url\(#g\d+\)$")
        self.assertTrue(ellipse.attrib["d"].startswith("M") and ellipse.attrib["d"].endswith("Z") and ellipse.attrib["d"].count("C") == 4)
        gid = ellipse.attrib["fill"][5:-1]
        grad = next(g for g in root.iter(f"{ns}linearGradient") if g.attrib["id"] == gid)
        for key in ("x1", "x2", "y1", "y2"):
            v = float(grad.attrib[key])
            self.assertGreaterEqual(v, -0.01)
            self.assertLessEqual(v, 300.01)

    def test_svg_text_is_escaped_and_has_no_script_execution(self):
        doc = M.create_blank_document("转义 <测试> & \"引号\"")
        doc["nodes"] = [C.create_node("label", {"name": "x", "frame": {"x": 0, "y": 0, "width": 400, "height": 60},
                                                  "props": {"text": '<script>alert("x")</script> & 中文'}})]
        svg = DocumentRenderer.export_svg(doc)
        root = ET.fromstring(svg)
        texts = "".join(t.text or "" for t in root.iter("{http://www.w3.org/2000/svg}text"))
        self.assertIn("<script>alert", texts)
        self.assertNotIn("<script>alert", svg.split("<text", 1)[1])  # 作为文本被转义，而不是新的 script 元素
        self.assertNotIn("{http://www.w3.org/2000/svg}script", svg)

    def test_svg_qt_renderer_can_render_without_black_blobs(self):
        # QtSvg 能加载并渲染六个示例；检查“意外纯黑”：06 的黑色数值槽是设计填充，
        # 所以拿 Qt PNG 的同坐标作期望——PNG 不是黑的像素，SVG 不应突然变成纯黑（旧版 alpha 写错的回归）。
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer
        for e, doc in self.examples:
            with self.subTest(e["title"]):
                svg = DocumentRenderer.export_svg(doc)
                renderer = QSvgRenderer()
                self.assertTrue(renderer.load(bytearray(svg.encode("utf-8"))), e["title"])
                self.assertTrue(renderer.isValid())
                img = QImage(doc["screen"]["width"], doc["screen"]["height"], QImage.Format.Format_ARGB32)
                img.fill(0)
                p = QPainter(img)
                renderer.render(p)
                p.end()
                # 只统计“参考 PNG 明明是亮色/透明，SVG 却近似纯黑”的像素；有意画的黑槽/黑字不计。
                expected = DocumentRenderer.render_to_image(doc, 1.0)
                black = 0
                total = 0
                for x in range(0, img.width(), 8):
                    for y in range(0, img.height(), 8):
                        c = img.pixelColor(x, y)
                        want = expected.pixelColor(x, y)
                        if c.alpha() > 250:
                            total += 1
                            intentionally_dark = want.alpha() < 250 or max(want.red(), want.green(), want.blue()) < 16
                            if c.red() < 3 and c.green() < 3 and c.blue() < 3 and not intentionally_dark:
                                black += 1
                self.assertLess(black / max(1, total), 0.03, f"{e['title']} 存在异常黑色块 {black}/{total}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
