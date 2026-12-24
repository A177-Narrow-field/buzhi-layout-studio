# -*- coding: utf-8 -*-
"""数据模型测试：规范化、编辑操作、约束适配、模板与 AI 交接。只依赖标准库 + app。"""
from __future__ import annotations

import copy
import json
import unittest

from qt_test_utils import ROOT  # noqa: F401  (同时把工程根加入 sys.path)

from app import catalog as C
from app import model as M


def _node(t="panel", name="测试", x=100, y=80, w=200, h=100, *, h_anchor="left", v_anchor="top", **kw):
    over = {"name": name, "frame": {"x": x, "y": y, "width": w, "height": h},
            "constraints": {"h": h_anchor, "v": v_anchor}}
    over.update(kw)
    return C.create_node(t, over)


class NormaliseTests(unittest.TestCase):
    def test_blank_document_is_valid_and_independent(self):
        a = M.create_blank_document("甲")
        b = M.create_blank_document("乙")
        self.assertEqual(a["format"], "cuihom.ui-layout")
        self.assertEqual(a["version"], 1)
        self.assertEqual((a["screen"]["width"], a["screen"]["height"]), (1920, 1080))
        self.assertEqual(a["nodes"], [])
        a["screen"]["background"]["from"] = "#000000"
        self.assertNotEqual(a["screen"]["background"]["from"], b["screen"]["background"]["from"])
        self.assertEqual(M.normalise_document(a)["format"], C.FORMAT)

    def test_invalid_envelopes_raise_readable_layout_error(self):
        good = M.create_blank_document()
        cases = [
            ("not a dict", []),
            ("wrong format", {**good, "format": "other"}),
            ("version zero", {**good, "version": 0}),
            ("version bool", {**good, "version": True}),
            ("future version", {**good, "version": 99}),
            ("nodes not list", {**good, "nodes": {}}),
            ("too many nodes", {**good, "nodes": [{"type": "panel"} for _ in range(M.MAX_NODES + 1)]}),
            ("unknown type", {**good, "nodes": [{"type": "magic"}]}),
            ("no screen", {k: v for k, v in good.items() if k != "screen"}),
        ]
        for label, raw in cases:
            with self.subTest(label), self.assertRaises(M.LayoutError):
                M.normalise_document(raw)

    def test_screen_size_bounds_and_rounding(self):
        # 数值会被夹到合法范围并取整；完全缺失或非数字才报错。
        for w, h, expected in [(63, 540, (64, 540)), (9000, 540, (8192, 540)), (960, 1, (960, 64)),
                               (961, 541, (961, 541)), ("640.6", 360, (641, 360))]:
            with self.subTest(size=(w, h)):
                raw = M.create_blank_document()
                raw["screen"].update({"width": w, "height": h})
                doc = M.normalise_document(raw)
                self.assertEqual((doc["screen"]["width"], doc["screen"]["height"]), expected)
        for w, h in [(None, 540), ("wide", 360), (float("nan"), 360)]:
            with self.subTest(bad=(w, h)), self.assertRaises(M.LayoutError):
                raw = M.create_blank_document()
                raw["screen"].update({"width": w, "height": h})
                M.normalise_document(raw)

    def test_node_defaults_clamps_and_dedup_ids(self):
        raw = M.create_blank_document()
        raw["nodes"] = [
            {"id": "same", "type": "button", "frame": {"x": "oops", "y": 1e9, "width": 1, "height": 999999}, "style": {"bevelStyle": "engraved"}},
            {"id": "same", "type": "slot", "props": {"count": "5", "assetId": "dragon"}, "style": {"fill": "red", "radius": -8}},
            {"id": "bad id with spaces", "type": "label", "props": {"fontSize": 9999, "fontWeight": 1000, "lineHeight": "nan"}},
            {"id": "only_stem_ok", "type": "shape", "props": {"shape": "hexagram"}},
        ]
        doc = M.normalise_document(raw)
        a, b, c, d = doc["nodes"]
        self.assertEqual(len({n["id"] for n in doc["nodes"]}), 4)
        self.assertEqual(a["id"], "same")
        self.assertNotEqual(b["id"], "same")
        self.assertEqual(a["frame"]["x"], 0)  # 非数字回默认值
        self.assertEqual(a["frame"]["y"], 100000)
        self.assertEqual((a["frame"]["width"], a["frame"]["height"]), (M.MIN_SIZE, 20000))
        self.assertEqual(b["props"]["assetId"], "")
        self.assertEqual(b["props"]["count"], 5)
        self.assertEqual(b["style"]["fill"], C.DEFAULT_STYLE["slot"]["fill"])
        self.assertEqual(b["style"]["radius"], 0)
        self.assertTrue(b["lockAspect"])  # slot 默认锁定比例
        self.assertFalse(a["lockAspect"])
        self.assertEqual(a["style"]["bevelStyle"], "soft")  # 未知边线风格回退柔和，旧文件缺省也补 soft
        self.assertEqual(b["style"]["bevelStyle"], "soft")
        self.assertEqual(c["props"]["fontSize"], 300)
        self.assertEqual(c["props"]["fontWeight"], 900)
        self.assertEqual(c["props"]["lineHeight"], C.DEFAULT_PROPS["label"]["lineHeight"])  # 非法数字回退默认值
        self.assertEqual(d["props"]["shape"], "rect")
        self.assertEqual(d["id"], "only_stem_ok")

    def test_colors_accept_rrggbbaa_and_reject_garbage(self):
        raw = M.create_blank_document()
        raw["nodes"] = [{"id": "n1", "type": "panel", "style": {"fill": "#11223380", "fill2": "", "border": "#xyz"}}]
        doc = M.normalise_document(raw)
        s = doc["nodes"][0]["style"]
        self.assertEqual(s["fill"], "#11223380")
        self.assertEqual(s["fill2"], "")
        self.assertEqual(s["border"], C.DEFAULT_STYLE["panel"]["border"])
        self.assertTrue(M.is_color("#aabbcc"))
        self.assertTrue(M.is_color("#aabbccdd"))
        self.assertFalse(M.is_color("#abcd"))
        self.assertFalse(M.is_color(None))

    def test_meta_strings_and_background_normalised(self):
        raw = M.create_blank_document()
        raw["meta"]["name"] = "   "
        raw["meta"]["description"] = 123
        raw["screen"]["background"] = {"type": "neon", "from": "blue", "to": "#010203", "angle": 999, "imageOpacity": -5}
        doc = M.normalise_document(raw)
        self.assertEqual(doc["meta"]["name"], "未命名布局")
        self.assertEqual(doc["meta"]["description"], "123")
        bgd = doc["screen"]["background"]
        self.assertEqual(bgd["type"], C.DEFAULT_BACKGROUND["type"])
        self.assertEqual(bgd["from"], C.DEFAULT_BACKGROUND["from"])
        self.assertEqual(bgd["to"], "#010203")
        self.assertEqual(bgd["angle"], 360)
        self.assertEqual(bgd["imageOpacity"], 0)

    def test_background_image_fit_normalised_and_described_for_ai(self):
        # v1.3.0：旧稿缺 imageFit → cover（旧观感）；合法值保留；非法/错类型回 cover。
        self.assertEqual(C.DEFAULT_BACKGROUND["imageFit"], "cover")
        raw = M.create_blank_document("自定义背景适配")
        doc = M.normalise_document(raw)
        self.assertEqual(doc["screen"]["background"]["imageFit"], "cover")
        for fit in ("cover", "contain", "stretch"):
            raw["screen"]["background"].update({"image": "data:image/png;base64,AAAA", "imageFit": fit, "imageOpacity": 65})
            doc = M.normalise_document(raw)
            self.assertEqual(doc["screen"]["background"]["imageFit"], fit)
            brief = M.build_ai_brief(doc)
            self.assertIn("自定义背景图片", brief)
            self.assertIn("不透明度 65%", brief)
            self.assertIn(dict(C.BG_IMAGE_FIT_CHOICES)[fit], brief)
        for bad in ("fill", "slice", None, 123, []):
            raw["screen"]["background"]["imageFit"] = bad
            self.assertEqual(M.normalise_document(raw)["screen"]["background"]["imageFit"], "cover")
        # 透明底色+图片仍有意义：AI应知道底色透明但图片在；无图片时不乱写自定义背景。
        raw["screen"]["background"].update({"type": "transparent", "imageFit": "contain"})
        brief = M.build_ai_brief(M.normalise_document(raw))
        self.assertIn("透明底色", brief)
        self.assertIn("自定义背景图片", brief)
        raw["screen"]["background"]["image"] = ""
        brief = M.build_ai_brief(M.normalise_document(raw))
        self.assertNotIn("自定义背景图片", brief)

    def test_ai_brief_lightweight_summary_and_reuses_complete_json(self):
        # v1.3.1：对话框可只预览摘要；完整 JSON 可复用同一份序列化结果，默认输出不变。
        doc = M.normalise_document(M.create_blank_document("交接说明轻量摘要"))
        full = M.build_ai_brief(doc)
        summary = M.build_ai_brief(doc, include_json=False)
        self.assertIn("## 5. 完整布局 JSON", full)
        self.assertIn('"format": "cuihom.ui-layout"', full)
        self.assertNotIn("## 5. 完整布局 JSON", summary)
        self.assertNotIn('"format": "cuihom.ui-layout"', summary)
        self.assertIn("完整 JSON 见「布局 JSON」页", summary)
        self.assertIn("这里是交接说明摘要", summary)
        self.assertNotIn("下面的 JSON 可以被程序直接读取", summary)
        self.assertIn("下面的 JSON 可以被程序直接读取", full)
        pretty = json.dumps(doc, ensure_ascii=False, indent=2)
        reused = M.build_ai_brief(doc, pretty_json=pretty)
        self.assertIn("```json\n" + pretty + "\n```", reused)
        self.assertEqual(reused, full)

    def test_ai_compact_whole_is_index_and_selection_has_diff_fields_only(self):
        # 省 token 交接：全工程只给定位索引；选中后只给该节点（及内嵌子节点）的精简差异字段。
        scroll = C.create_node("scroll", {"name": "长页", "props": {"content": "正文" * 300}})
        child = C.create_node("label", {"name": "长页内标签",
                                         "props": {"text": "子节点正文" * 50}, "note": "子节点备注" * 30})
        child["parentId"] = scroll["id"]  # create_node 不接收 parentId，按规范化格式补上内嵌关系
        label = C.create_node("label", {"name": "主标题", "frame": {"x": 11, "y": 22, "width": 330, "height": 44},
                                         "props": {"text": "标题" * 100, "color": "#123456", "fontSize": 31},
                                         "note": "备注" * 90})
        shape = C.create_node("shape", {"name": "背景块", "frame": {"x": 0, "y": 0, "width": 400, "height": 200},
                                         "style": {"fill": "#abcdef", "fill2": "", "radius": 9}, "rotation": 15})
        image = C.create_node("image", {"name": "占位图片"})
        raw = M.create_blank_document("精简交接测试")
        raw["meta"].update({"useCase": "用途" * 500, "description": "说明" * 500})
        raw["nodes"] = [shape, label, scroll, child, image]
        doc = M.normalise_document(raw)
        image_node = next(n for n in doc["nodes"] if n["type"] == "image")
        image_node["props"]["src"] = "data:image/png;base64," + "QUJD" * 5000
        before = copy.deepcopy(doc)

        index = M.build_ai_compact(doc)
        self.assertIn("全工程节点索引", index)
        self.assertNotIn("所选节点（精简 JSON Lines", index)
        self.assertIn("不含样式/属性", index)
        self.assertNotIn("```jsonl", index)
        self.assertNotIn("QUJDQUJDQUJDQUJD", index)
        self.assertNotIn("正文" * 100, index)  # 索引中的短备注/long text 被裁剪
        index_lines = index.split("```text\n", 1)[1].split("\n```", 1)[0].splitlines()
        self.assertEqual(len(index_lines), 5)
        self.assertTrue(index_lines[0].startswith(shape["id"] + " | shape | "))
        self.assertIn("旋转15°", index_lines[0])
        self.assertNotIn('"style"', "\n".join(index_lines))

        selected = M.build_ai_compact(doc, selected_ids=[label["id"]], max_note=20, max_text=30, max_meta=25)
        self.assertIn("仅选中区域（含内嵌子节点）", selected)
        self.assertIn("请求 1 个，实列 1/5 个节点", selected)
        selected_lines = selected.split("```jsonl\n", 1)[1].split("\n```", 1)[0].splitlines()
        self.assertEqual(len(selected_lines), 1)
        item = json.loads(selected_lines[0])
        self.assertEqual(item["id"], label["id"])
        self.assertNotIn(shape["id"], selected)
        self.assertEqual(item["frame"], [11, 22, 330, 44])
        self.assertEqual(item["props"]["color"], "#123456")
        self.assertEqual(item["props"]["fontSize"], 31)
        self.assertTrue(item["props"]["text"].endswith("…"))
        self.assertLessEqual(len(item["props"]["text"]), 30)
        self.assertTrue(item["note"].endswith("…"))
        self.assertLessEqual(len(item["note"]), 20)
        self.assertNotIn("lineHeight", item["props"])  # 默认属性不重复写入
        self.assertNotIn("style", item)  # label 的默认样式完全未改

        nested = M.build_ai_compact(doc, selected_ids=[scroll["id"]])
        nested_ids = [json.loads(line)["id"] for line in
                      nested.split("```jsonl\n", 1)[1].split("\n```", 1)[0].splitlines()]
        self.assertEqual(nested_ids, [scroll["id"], child["id"]])  # 内嵌子节点自动跟随，保持绘制顺序
        self.assertIn("请求 1 个，实列 2/5 个节点", nested)
        self.assertNotIn("正文" * 100, nested)

        shape_item = json.loads(M.build_ai_compact(doc, selected_ids=[shape["id"]]).split("```jsonl\n", 1)[1].split("\n```", 1)[0])
        self.assertEqual(shape_item["rotation"], 15)
        self.assertEqual(shape_item["style"]["fill"], "#abcdef")  # 只保留非默认差异，包括显式空 fill2
        self.assertEqual(shape_item["style"]["fill2"], "")
        self.assertNotIn("opacity", shape_item["style"])
        image_text = M.build_ai_compact(doc, selected_ids=[image["id"]])
        self.assertNotIn("QUJDQUJDQUJDQUJD", image_text)
        self.assertIn("dataURL", image_text)
        self.assertIn("已省略", image_text)

        with self.assertRaises(ValueError):
            M.build_ai_compact(doc, selected_ids=["不存在的节点"])
        self.assertEqual(doc, before, "精简交接不能修改原工程")
        self.assertGreater(len(selected), 0)
        self.assertLess(len(index), len(M.build_ai_brief(doc, include_json=False)))

    def test_square_corner_and_button_hotkey_normalisation(self):
        # 直角是显式选择：即使旧工程/滑动值留着 radius>0，也必须画成四边方正。
        self.assertEqual([key for key, _label in C.CORNER_CHOICES], ["square", "round", "cut"])
        raw = M.create_blank_document("边角与按键")
        raw["nodes"] = [
            {"type": "button", "style": {"corner": "square", "radius": 26}, "props": {"label": "存点", "hotkey": " Ctrl+E ", "action": "save_point"}},
            {"type": "panel", "style": {"corner": "triangle", "radius": 8}},
            {"type": "button", "props": {"label": "长键", "hotkey": "K" * 60}},
            {"type": "button", "style": {"corner": "cut", "radius": 12}},
        ]
        doc = M.normalise_document(raw)
        button, invalid, long_key, cut = doc["nodes"]
        self.assertEqual((button["style"]["corner"], button["style"]["radius"]), ("square", 26))
        self.assertEqual(button["props"]["hotkey"], " Ctrl+E ")
        self.assertEqual((invalid["style"]["corner"], invalid["style"]["radius"]), ("square", 8))  # 非法枚举回默认直角
        self.assertEqual(len(long_key["props"]["hotkey"]), 24)  # 超长截断
        self.assertEqual((cut["style"]["corner"], cut["style"]["radius"]), ("cut", 12))
        self.assertIn("直角（四边方正）", M._describe_style(button))
        self.assertIn("按键提示（键帽标注，不是实际热键实现）： Ctrl+E", M._describe_content(button))
        self.assertEqual(C.create_node("button")["props"]["hotkey"], "")  # 旧的按钮预设/示例默认不带键帽
        self.assertIn("按键提示（键帽标注，不是实际热键实现）", M.build_ai_brief(doc))
        self.assertEqual(M.normalise_document(doc), doc)

    def test_normalise_does_not_share_mutable_defaults(self):
        raw = M.create_blank_document()
        raw["nodes"] = [{"type": "panel"}, {"type": "panel"}]
        doc = M.normalise_document(raw)
        doc["nodes"][0]["style"]["fill"] = "#000000"
        self.assertNotEqual(doc["nodes"][0]["style"]["fill"], doc["nodes"][1]["style"]["fill"])


class EditOperationTests(unittest.TestCase):
    def setUp(self):
        self.doc = M.create_blank_document("编辑测试")
        self.nodes = [
            _node("panel", "底板", 100, 100, 160, 100, h_anchor="left", v_anchor="top"),
            _node("button", "次按钮", 300, 100, 100, 50, h_anchor="center", v_anchor="top"),
            _node("label", "文案", 450, 100, 100, 30, h_anchor="right", v_anchor="top"),
        ]
        self.doc["nodes"] = self.nodes

    def test_copy_paste_relative_cascade_and_new_ids(self):
        ids = [n["id"] for n in self.nodes]
        before = copy.deepcopy(self.doc)
        payload = M.copy_payload(self.doc, ids[:2])
        self.assertEqual(payload["origin"], [100, 100])
        self.assertEqual([n["frame"]["x"] for n in payload["nodes"]], [0, 200])
        self.assertEqual(payload["nodes"][0]["constraints"], {"h": "left", "v": "top"})
        pasted = M.paste_payload(self.doc, payload, cascade=0)
        self.assertEqual(len(pasted), 2)
        self.assertTrue(set(pasted).isdisjoint(ids))
        self.assertEqual(self.doc["nodes"][-2]["frame"]["x"], 118)
        self.assertEqual(self.doc["nodes"][-2]["frame"]["y"], 118)
        pasted2 = M.paste_payload(self.doc, payload, cascade=1)
        self.assertEqual(self.doc["nodes"][-2]["frame"]["x"], 136)
        self.assertEqual(len({n["id"] for n in self.doc["nodes"]}), 7)
        # 原文档中除新增节点外的内容不变
        self.assertEqual(self.doc["nodes"][:3], before["nodes"])

    def test_duplicate_and_delete(self):
        ids = [self.nodes[0]["id"]]
        copied = M.duplicate_nodes(self.doc, ids, offset=24)
        self.assertEqual(len(copied), 1)
        self.assertEqual(self.doc["nodes"][-1]["name"], "底板 副本")
        self.assertEqual(self.doc["nodes"][-1]["frame"]["x"], 124)
        self.assertNotIn(copied[0], {n["id"] for n in self.doc["nodes"][:-1]})
        left = M.delete_nodes(self.doc, [self.nodes[1]["id"], copied[0]])
        self.assertEqual(left, [self.nodes[0]["id"], self.nodes[2]["id"]])
        self.assertEqual(len(self.doc["nodes"]), 2)

    def test_nudge_skips_locked(self):
        self.nodes[0]["locked"] = True
        M.nudge_nodes(self.doc, [n["id"] for n in self.nodes], 10, -4)
        self.assertEqual((self.nodes[0]["frame"]["x"], self.nodes[0]["frame"]["y"]), (100, 100))
        self.assertEqual((self.nodes[1]["frame"]["x"], self.nodes[1]["frame"]["y"]), (310, 96))

    def test_reorder_single_and_multi(self):
        a, b, c = [n["id"] for n in self.nodes]
        self.assertTrue(M.reorder_nodes(self.doc, [a], 1))
        self.assertEqual([n["id"] for n in self.doc["nodes"]], [b, a, c])
        self.assertTrue(M.reorder_nodes(self.doc, [c], -1))
        self.assertEqual([n["id"] for n in self.doc["nodes"]], [b, c, a])
        # 选择两个相邻节点上移：它们保持内部顺序并整体跨过 a
        self.assertTrue(M.reorder_nodes(self.doc, [b, c], 1))
        self.assertEqual([n["id"] for n in self.doc["nodes"]], [a, b, c])
        self.assertFalse(M.reorder_nodes(self.doc, [c], 1))
        self.assertFalse(M.reorder_nodes(self.doc, [a], -1))
        self.assertFalse(M.reorder_nodes(self.doc, [a], 5))

    def test_set_constraints_validation(self):
        ids = [n["id"] for n in self.nodes]
        self.assertTrue(M.set_constraints(self.doc, ids, "h", "stretch"))
        self.assertTrue(all(n["constraints"]["h"] == "stretch" for n in self.nodes))
        self.assertFalse(M.set_constraints(self.doc, ids, "h", "diagonal"))
        self.assertFalse(M.set_constraints(self.doc, ids, "v", "sideways"))
        self.assertFalse(M.set_constraints(self.doc, ids, "h", "stretch"))

    def test_align_nodes_to_selection_and_canvas(self):
        ids = [n["id"] for n in self.nodes]
        self.assertTrue(M.align_nodes(self.doc, ids, "top"))
        self.assertTrue(all(n["frame"]["y"] == 100 for n in self.nodes))
        self.assertTrue(M.align_nodes(self.doc, ids, "left"))
        self.assertTrue(all(n["frame"]["x"] == 100 for n in self.nodes))
        self.assertTrue(M.align_nodes(self.doc, ids, "right"))
        # 参照组边界是最左 100、最右 260（左对齐后它们已叠在同一列）
        self.assertTrue(all(n["frame"]["x"] + n["frame"]["width"] == 260 for n in self.nodes))
        single = [self.nodes[0]["id"]]
        self.assertTrue(M.align_nodes(self.doc, single, "bottom", to_canvas=True))
        self.assertEqual(self.nodes[0]["frame"]["y"], 1080 - 100)
        self.assertEqual(self.nodes[0]["constraints"]["v"], "bottom")
        self.nodes[0]["locked"] = True
        self.assertFalse(M.align_nodes(self.doc, single, "top", to_canvas=True))
        self.assertTrue(M.align_nodes(self.doc, single, "unknown") is False)

    def test_distribute_equal_gaps_and_requires_three(self):
        self.doc["nodes"] = [_node("label", "A", 10, 10, 20, 20), _node("label", "B", 100, 10, 40, 20),
                             _node("label", "C", 250, 10, 30, 20)]
        ids = [n["id"] for n in self.doc["nodes"]]
        self.assertTrue(M.distribute_nodes(self.doc, ids, "h"))
        xs = [n["frame"]["x"] for n in self.doc["nodes"]]
        self.assertEqual(xs, [10, 120, 250])
        self.assertEqual(xs[1] - xs[0] - 20, xs[2] - xs[1] - 40)
        self.assertFalse(M.distribute_nodes(self.doc, ids[:2], "h"))
        self.assertTrue(M.distribute_nodes(self.doc, ids, "v"))
        self.assertEqual([n["frame"]["y"] for n in self.doc["nodes"]], [10, 10, 10])
        self.assertFalse(M.distribute_nodes(self.doc, ids, "z"))

    def test_selection_bounds_and_selected_nodes_ignore_invalid_ids(self):
        picked = M.selected_nodes(self.doc, [self.nodes[2]["id"], "missing", self.nodes[0]["id"]])
        self.assertEqual([n["id"] for n in picked], [self.nodes[0]["id"], self.nodes[2]["id"]])
        bounds = M.selection_bounds(self.doc, [self.nodes[0]["id"], self.nodes[2]["id"]])
        self.assertEqual(bounds, {"x": 100, "y": 100, "width": 450, "height": 100})
        self.assertIsNone(M.selection_bounds(self.doc, ["missing"]))
        self.assertIsNone(M.copy_payload(self.doc, []))


class ScreenAdaptTests(unittest.TestCase):
    def test_same_ratio_scales_everything_including_typography(self):
        doc = M.create_blank_document()
        doc["screen"].update({"width": 960, "height": 540})
        doc["nodes"] = [
            _node("panel", "面板", 100, 50, 200, 100, style={"radius": 10, "borderWidth": 2, "padding": 12},
                  props={"titleSize": 20, "subtitleSize": 12}),
            _node("label", "文字", 50, 50, 100, 40, props={"fontSize": 14}),
        ]
        doc["screen"]["grid"] = 8
        out = M.rebase_for_screen(doc, 1920, 1080, "1080p")
        p, t = out["nodes"]
        self.assertEqual(p["frame"], {"x": 200, "y": 100, "width": 400, "height": 200})
        self.assertEqual(p["style"]["radius"], 20)
        self.assertEqual(p["style"]["borderWidth"], 4)
        self.assertEqual(p["style"]["padding"], 24)
        self.assertEqual(p["props"]["titleSize"], 40)
        self.assertEqual(p["props"]["subtitleSize"], 24)
        self.assertEqual(t["props"]["fontSize"], 28)
        self.assertEqual(t["frame"]["width"], 200)
        self.assertEqual(out["screen"]["grid"], 16)
        self.assertEqual(out["screen"]["name"], "1080p")
        self.assertEqual((out["screen"]["width"], out["screen"]["height"]), (1920, 1080))
        # 输入文档不被就地修改
        self.assertEqual(doc["nodes"][0]["frame"]["width"], 200)

    def test_same_ratio_small_scale_enforces_minimums(self):
        doc = M.create_blank_document()
        doc["nodes"] = [_node("panel", "小面板", 10, 10, 12, 12, style={"borderWidth": 1}, props={"titleSize": 8})]
        out = M.rebase_for_screen(doc, 480, 270)
        f = out["nodes"][0]["frame"]
        self.assertGreaterEqual(f["width"], M.MIN_SIZE)
        self.assertGreaterEqual(out["nodes"][0]["style"]["borderWidth"], 1)
        self.assertGreaterEqual(out["nodes"][0]["props"]["titleSize"], 6)

    def test_different_ratio_uses_constraints(self):
        doc = M.create_blank_document()
        doc["screen"].update({"width": 1000, "height": 500})
        cases = {
            "left": _node("panel", "靠左", 100, 50, 200, 100, h_anchor="left", v_anchor="top"),
            "center": _node("panel", "居中", 100, 50, 200, 100, h_anchor="center", v_anchor="middle"),
            "right": _node("panel", "靠右", 100, 50, 200, 100, h_anchor="right", v_anchor="bottom"),
            "stretch": _node("panel", "拉伸", 100, 50, 200, 100, h_anchor="stretch", v_anchor="stretch"),
        }
        doc["nodes"] = list(cases.values())
        out = M.rebase_for_screen(doc, 800, 650, "4:5 测试")
        by_name = {n["name"]: n for n in out["nodes"]}
        self.assertEqual(by_name["靠左"]["frame"], {"x": 100, "y": 50, "width": 200, "height": 100})
        self.assertEqual(by_name["居中"]["frame"], {"x": 0, "y": 125, "width": 200, "height": 100})
        # 宽 -200、高 +150：右锚点向左移 200，底锚点向下移 150
        self.assertEqual(by_name["靠右"]["frame"], {"x": -100, "y": 200, "width": 200, "height": 100})
        # 宽度从 200 随 -dw 变为 0，但受最小 8px 保护；高度从 100 拉伸为 250
        self.assertEqual(by_name["拉伸"]["frame"], {"x": 100, "y": 50, "width": 8, "height": 250})
        self.assertGreaterEqual(by_name["拉伸"]["frame"]["width"], M.MIN_SIZE)
        self.assertEqual((out["screen"]["width"], out["screen"]["height"]), (800, 650))
        self.assertEqual(out["screen"]["name"], "4:5 测试")
        # 换比例只改位置/尺寸，不缩放字体
        self.assertEqual(out["nodes"][0]["props"]["titleSize"], cases["left"]["props"]["titleSize"])
        # 尺寸完全没变也不传 name 时返回等值的独立副本
        same = M.rebase_for_screen(out, 800, 650)
        self.assertEqual(same, out)
        self.assertIsNot(same, out)

    def test_template_relative_and_instantiate_centered(self):
        doc = M.create_blank_document()
        doc["screen"].update({"width": 960, "height": 540})
        a = _node("button", "甲", 200, 120, 120, 44, h_anchor="right", v_anchor="bottom")
        b = _node("label", "乙", 220, 172, 180, 24, h_anchor="right", v_anchor="bottom")
        doc["nodes"] = [a, b]
        tpl, bounds = M.relative_nodes(doc, [a["id"], b["id"]])
        self.assertEqual(bounds, {"width": 200, "height": 76})
        self.assertEqual([(n["frame"]["x"], n["frame"]["y"]) for n in tpl], [(0, 0), (20, 52)])
        self.assertTrue(all(n["constraints"] == {"h": "left", "v": "top"} for n in tpl))
        self.assertEqual(len({n["id"] for n in tpl}), 2)
        self.assertNotIn(tpl[0]["id"], {a["id"], b["id"]})
        # 原文档保持原样
        self.assertEqual(doc["nodes"][0]["frame"]["x"], 200)
        self.assertEqual(doc["nodes"][0]["constraints"]["h"], "right")
        new = M.instantiate_nodes(tpl, doc, cascade_step=0, center_constraints=True)
        self.assertEqual(len(new), 2)
        self.assertEqual([(n["frame"]["x"], n["frame"]["y"]) for n in new], [(380, 232), (400, 284)])
        self.assertTrue(all(n["constraints"] == {"h": "center", "v": "middle"} for n in new))
        new2 = M.instantiate_nodes(tpl, doc, cascade_step=2, center_constraints=False)
        self.assertTrue(all(n["constraints"] == {"h": "left", "v": "top"} for n in new2))
        self.assertEqual(new2[0]["frame"]["x"], 408)  # 居中 380 + 级联偏移 2×14
        self.assertEqual(new2[0]["frame"]["y"], 260)  # 居中 232 + 2×14
        self.assertEqual(len({n["id"] for n in new + new2}), 4)
        self.assertEqual(len(doc["nodes"]), 2)  # instantiate_nodes 只返回新节点，不修改文档
        none, nb = M.relative_nodes(doc, [])
        self.assertIsNone(none)
        self.assertIsNone(nb)


class ExamplesAndBriefTests(unittest.TestCase):
    def _examples(self):
        root = ROOT / "示例"
        index = json.loads((root / "index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["format"], "cuihom.ui-examples")
        self.assertEqual(len(index["examples"]), 6)
        # 展示顺序：星港仍为首屏；第2是有格的经典原版灰，第3是浅灰模组风的无格面板，其后才是暗色RPG背包等。
        self.assertEqual([e["title"] for e in index["examples"]], [
            "星港远征 · 主菜单", "原版灰 · 工作台与背包", "浅灰模组 · 契魂台点数面板（无物品格）",
            "旅者行囊 · 背包界面", "静屿 · 偏好设置", "边界之外 · 任务 HUD",
        ])
        self.assertEqual([e["file"] for e in index["examples"]], [
            "01-星港远征-主菜单.cui.json", "05-原版灰-工作台与背包.cui.json", "06-浅灰模组-契魂台点数面板.cui.json",
            "02-旅者行囊-背包界面.cui.json", "03-静屿-偏好设置.cui.json", "04-边界之外-任务HUD.cui.json",
        ])
        docs = {}
        for entry in index["examples"]:
            path = root / entry["file"]
            self.assertTrue(path.is_file(), entry["file"])
            raw = json.loads(path.read_text(encoding="utf-8"))
            doc = M.normalise_document(raw)
            self.assertEqual(doc, raw, f"{entry['file']} 已经是规范格式，normalise 不应再改动")
            docs[entry["title"]] = doc
        return docs

    def test_six_examples_are_valid_and_have_expected_roles(self):
        docs = self._examples()
        self.assertEqual(len(docs), 6)
        by_name = {d["meta"]["name"]: d for d in docs.values()}
        star = by_name["星港远征 · 主菜单"]
        inv = by_name["旅者行囊 · 背包界面"]
        light = by_name["静屿 · 偏好设置"]
        hud = by_name["边界之外 · 任务 HUD"]
        vanilla = by_name["原版灰 · 工作台与背包"]
        gray_mod = by_name["浅灰模组 · 契魂台点数面板（无物品格）"]
        self.assertEqual((star["screen"]["width"], star["screen"]["height"]), (960, 540))
        self.assertEqual((inv["screen"]["width"], inv["screen"]["height"]), (640, 360))
        self.assertEqual((light["screen"]["width"], light["screen"]["height"]), (960, 540))
        self.assertEqual((hud["screen"]["width"], hud["screen"]["height"]), (480, 270))
        self.assertEqual(hud["screen"]["background"]["type"], "transparent")
        self.assertEqual(sum(1 for n in inv["nodes"] if n["type"] == "slot"), 39)  # 27 背包 + 9 快捷栏 + 3 装备
        self.assertEqual(len([n for n in inv["nodes"] if n["type"] == "slot" and n["props"].get("assetId")]), 3 + 16 + 9)
        self.assertFalse(any(n["visible"] for n in inv["nodes"] if n["name"] == "装备栏备注"))
        # 05 真·原版灰参考：640×360、55 节点、凸起面板/按钮 + 46 个凹入 18×18 物品格。
        self.assertEqual(len(vanilla["nodes"]), 55)
        self.assertEqual((vanilla["screen"]["width"], vanilla["screen"]["height"]), (640, 360))
        self.assertEqual(vanilla["screen"]["grid"], 2)
        self.assertTrue(all(n["constraints"] == {"h": "center", "v": "middle"} for n in vanilla["nodes"]))
        slots = [n for n in vanilla["nodes"] if n["type"] == "slot"]
        self.assertEqual(len(slots), 46)  # 9 合成 + 1 产物 + 27 背包 + 9 快捷栏
        self.assertTrue(all(n["style"]["bevelStyle"] == "recessed" and n["frame"]["width"] == n["frame"]["height"] == 18 for n in slots))
        panels = [n for n in vanilla["nodes"] if n["type"] in ("panel", "button")]
        self.assertEqual(len(panels), 2)
        self.assertTrue(all(n["style"]["bevelStyle"] == "raised" and n["style"]["radius"] == 0 for n in panels))
        self.assertTrue(all(n["style"]["shadow"] is False for n in vanilla["nodes"] if "shadow" in n["style"]))
        self.assertIn("不是", vanilla["meta"]["useCase"])
        # 06 v1.0.3 浅灰模组·契魂台点数面板：参照浅灰模组界面，但明确无任何slot物品格。
        # 12节点 = 3个panel(浅灰外框/黑凹条/黑数值槽) + 3个大按钮 + 6个文字。
        self.assertEqual((gray_mod["screen"]["width"], gray_mod["screen"]["height"]), (640, 480))
        self.assertEqual(gray_mod["screen"]["grid"], 2)
        self.assertEqual(gray_mod["screen"]["background"]["type"], "solid")
        self.assertEqual(gray_mod["screen"]["background"]["from"].lower(), "#c6c6c6")
        self.assertEqual(len(gray_mod["nodes"]), 12)
        self.assertFalse(any(n["type"] in ("slot", "image", "progress", "shape") for n in gray_mod["nodes"]))
        gtypes = [n["type"] for n in gray_mod["nodes"]]
        self.assertEqual((gtypes.count("panel"), gtypes.count("button"), gtypes.count("label")), (3, 3, 6))
        self.assertTrue(all(n["constraints"] == {"h": "center", "v": "middle"} for n in gray_mod["nodes"]))
        outer, bar, value_slot = [n for n in gray_mod["nodes"] if n["type"] == "panel"]
        self.assertEqual((outer["style"]["fill"], outer["style"]["fill2"], outer["style"]["bevelStyle"]), ("#c6c6c6", "", "raised"))
        self.assertEqual((bar["style"]["fill"], bar["style"]["bevelStyle"], bar["frame"]["width"], bar["frame"]["height"]), ("#000000", "recessed", 576, 34))
        self.assertEqual((value_slot["style"]["fill"], value_slot["style"]["border"], value_slot["style"]["borderWidth"], value_slot["style"]["bevel"], value_slot["style"]["bevelStyle"]), ("#000000", "#a0a0a0", 3, True, "recessed"))
        gbuttons = [n for n in gray_mod["nodes"] if n["type"] == "button"]
        self.assertEqual([n["props"]["label"] for n in gbuttons], ["存点", "取点", "绑定重生点"])
        self.assertTrue(all(n["style"]["fill"] == "#757575" and n["style"]["fill2"] == "#636363" for n in gbuttons))
        self.assertTrue(all(n["style"]["border"] == "#000000" and n["style"]["borderWidth"] == 2 for n in gbuttons))
        self.assertTrue(all(n["style"]["bevelStyle"] == "raised" and n["style"]["radius"] == 0 for n in gbuttons))
        self.assertTrue(all(n["frame"]["height"] == 56 and n["style"]["shadow"] is False for n in gbuttons))
        self.assertEqual([n["frame"]["width"] for n in gbuttons], [272, 272, 352])
        glabels = [n["props"]["text"] for n in gray_mod["nodes"] if n["type"] == "label"]
        self.assertEqual(glabels, ["契魂台", "经验：0 点", "可存入：240 点", "1", "未绑定重生点", "重生 10 点，不够扣身上 10%"])
        self.assertEqual(gray_mod["nodes"][0]["name"], "契魂台 · 浅灰外框底板")
        self.assertIn("无物品格", gray_mod["meta"]["name"])
        self.assertIn("不加载游戏", gray_mod["meta"]["useCase"])
        # 除“图片”需要用户自备素材外，其余节点类型都在示例里有真实用例
        covered = {n["type"] for d in docs.values() for n in d["nodes"]}
        # v1.6.3 的 scroll 是新增可滚轮长页类型，由 test_v163 专项覆盖；六份既有示例不因新增类型而改写。
        self.assertEqual(covered, set(C.TYPE_META) - {"image", "slider", "scroll"})
        self.assertTrue(all(n["props"]["src"] == "" for d in docs.values() for n in d["nodes"] if n["type"] == "image"))
        self.assertTrue(any(n.get("note") for d in docs.values() for n in d["nodes"]))
        self.assertEqual(len({n["id"] for d in docs.values() for n in d["nodes"]}),
                         sum(len(d["nodes"]) for d in docs.values()))

    def test_examples_adapt_to_same_ratio_resolution(self):
        # 背包整体用 center/middle 约束，放大到 1920×1080 时应整体等比放大，保持相对关系。
        root = ROOT / "示例"
        inv = json.loads((root / "02-旅者行囊-背包界面.cui.json").read_text(encoding="utf-8"))
        out = M.rebase_for_screen(inv, 1920, 1080)
        self.assertTrue(all(n["constraints"] == {"h": "center", "v": "middle"} for n in inv["nodes"]))
        main_old = inv["nodes"][0]["frame"]
        main_new = out["nodes"][0]["frame"]
        self.assertEqual(main_new["x"], main_old["x"] * 3)
        self.assertEqual(main_new["width"], main_old["width"] * 3)
        self.assertEqual(out["nodes"][1]["props"]["titleSize"], inv["nodes"][1]["props"]["titleSize"] * 3)

    def test_ai_brief_contains_sections_and_roundtrip_json(self):
        doc = M.create_blank_document("交接样本")
        doc["meta"]["useCase"] = "给 AI 修改用"
        doc["nodes"] = [_node("button", "唯一按钮", 100, 120, 140, 46,
                              props={"label": "确认出发", "action": "go_now", "tooltip": "启动旅程"},
                              note="这是主按钮说明，必须出现在交接文档里。")]
        text = M.build_ai_brief(doc)
        self.assertIn("交接样本", text)
        self.assertIn("给 AI 修改用", text)
        self.assertIn("唯一按钮", text)
        self.assertIn("确认出发", text)
        self.assertIn("go_now", text)
        self.assertIn("这是主按钮说明", text)
        self.assertIn("```json", text)
        start = text.index("```json") + len("```json")
        end = text.index("```", start)
        parsed = json.loads(text[start:end].strip())
        self.assertEqual(parsed, doc)
        # 打印给 AI 的提示词/数据量信息应当存在且不依赖外部模板文件
        self.assertIn("约束", text)
        self.assertGreater(len(text), 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
