# -*- coding: utf-8 -*-
"""本地存储测试：全部写入临时目录，不接触程序旁真实的用户数据。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qt_test_utils import ROOT

from app import catalog as C
from app import model as M
from app.storage import Storage, sanitize_name


def make_doc(name="测试工程", label="原始按钮"):
    doc = M.create_blank_document(name)
    doc["nodes"] = [C.create_node("button", {"name": "按钮", "frame": {"x": 10, "y": 20, "width": 120, "height": 40},
                                             "props": {"label": label}})]
    return M.normalise_document(doc)


class ProjectStorageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_store_")
        self.tmp = Path(self._tmp.name)
        self.s = Storage(str(self.tmp / "用户数据"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_layout_folders_created_inside_given_data_dir(self):
        for name in ("工程", "备份", "导出"):
            self.assertTrue((self.s.data_dir / name).is_dir())
        self.assertEqual(self.s.data_dir, (self.tmp / "用户数据").resolve())
        self.assertFalse(self.s.portable)  # 测试显式指定目录

    def test_save_names_deduplicate_and_reload(self):
        doc = make_doc("同名工程")
        pid1 = self.s.save_project(doc)
        pid2 = self.s.save_project(doc)
        self.assertEqual(pid1, "同名工程")
        self.assertEqual(pid2, "同名工程-2")
        loaded = self.s.load_project(pid1)
        self.assertEqual(loaded["nodes"][0]["props"]["label"], "原始按钮")
        self.assertEqual(loaded["meta"]["name"], "同名工程")
        infos = self.s.list_projects()
        self.assertEqual({i["id"] for i in infos}, {pid1, pid2})
        self.assertTrue(all(i["nodeCount"] == 1 and i["width"] == 960 for i in infos))

    def test_save_backup_has_previous_version_and_updated_at(self):
        doc = make_doc("备份测试", "第一版")
        pid = self.s.save_project(doc)
        first_raw = (self.s.projects_dir / f"{pid}.json").read_text(encoding="utf-8")
        # 修改并显式备份保存
        doc["nodes"][0]["props"]["label"] = "第二版"
        doc["nodes"][0]["frame"]["x"] = 222
        self.assertEqual(self.s.save_project(doc, pid, backup=True), pid)
        backup_file = self.s.backup_dir / f"{pid}.上一版.json"
        self.assertTrue(backup_file.exists())
        self.assertEqual(json.loads(backup_file.read_text(encoding="utf-8"))["nodes"][0]["props"]["label"], "第一版")
        loaded = self.s.load_project(pid)
        self.assertEqual(loaded["nodes"][0]["props"]["label"], "第二版")
        self.assertEqual(loaded["nodes"][0]["frame"]["x"], 222)
        # updatedAt 是 ISO 格式；同一秒内连续保存允许相等，不强制时间戳必须变化。
        self.assertIsInstance(json.loads(first_raw)["meta"]["updatedAt"], str)
        self.assertGreaterEqual(loaded["meta"]["updatedAt"], json.loads(first_raw)["meta"]["updatedAt"])
        # backup=False 时不覆盖备份
        doc["nodes"][0]["props"]["label"] = "第三版（自动保存）"
        self.s.save_project(doc, pid, backup=False)
        self.assertEqual(json.loads(backup_file.read_text(encoding="utf-8"))["nodes"][0]["props"]["label"], "第一版")
        self.assertEqual(self.s.load_project(pid)["nodes"][0]["props"]["label"], "第三版（自动保存）")
        # 保存用的是规范化副本：返回的原始 doc 序列化内容保持不变
        self.assertEqual(doc["nodes"][0]["props"]["label"], "第三版（自动保存）")
        self.assertEqual(doc["format"], C.FORMAT)

    def test_missing_or_illegal_project_id(self):
        with self.assertRaises(FileNotFoundError):
            self.s.load_project("不存在")
        for bad in ("../逃逸", "a/b", "a\\b", "..", ".hidden", "bad:name"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.s.save_project(make_doc(), bad)
        self.assertFalse((self.tmp / "用户数据" / "逃逸.json").exists())

    def test_corrupt_project_is_skipped_and_logged(self):
        good = make_doc("正常工程")
        self.s.save_project(good)
        (self.s.projects_dir / "损坏.json").write_text("{ this is not json", encoding="utf-8")
        (self.s.projects_dir / "版本太新.json").write_text(json.dumps({"format": C.FORMAT, "version": 999}), encoding="utf-8")
        infos = self.s.list_projects()
        self.assertEqual([i["id"] for i in infos], ["正常工程"])
        self.assertIn("失败", self.s.log_path.read_text(encoding="utf-8"))

    def test_delete_project_removes_file_and_backup(self):
        doc = make_doc("删除工程")
        pid = self.s.save_project(doc)
        self.s.save_project(doc, pid, backup=True)
        self.assertTrue((self.s.backup_dir / f"{pid}.上一版.json").exists())
        self.s.delete_project(pid)
        self.assertFalse((self.s.projects_dir / f"{pid}.json").exists())
        self.assertFalse((self.s.backup_dir / f"{pid}.上一版.json").exists())
        self.s.delete_project(pid)  # 幂等，不抛错
        self.assertEqual(self.s.list_projects(), [])

    def test_project_with_illegal_name_is_sanitized_and_reserved_names_prefixed(self):
        pid = self.s.save_project(make_doc('a<b>c:d"e/f\\g|h?i*j'))
        self.assertEqual(pid, "a_b_c_d_e_f_g_h_i_j")
        self.assertEqual(sanitize_name("CON"), "_CON")
        self.assertEqual(sanitize_name("   "), "未命名布局")
        self.assertEqual(sanitize_name("...名字... "), "名字")
        self.assertLessEqual(len(sanitize_name("长" * 100)), 64)


class DraftTemplateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_draft_")
        self.s = Storage(str(Path(self._tmp.name) / "data"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_draft_roundtrip_and_clear(self):
        self.assertIsNone(self.s.load_draft())
        doc = make_doc("草稿名称", "草稿按钮")
        self.s.save_draft(doc)
        self.assertTrue(self.s.draft_path.exists())
        restored = self.s.load_draft()
        self.assertEqual(restored["nodes"][0]["props"]["label"], "草稿按钮")
        self.assertEqual(restored["meta"]["name"], "草稿名称")
        self.s.clear_draft()
        self.assertFalse(self.s.draft_path.exists())
        self.s.clear_draft()  # 幂等

    def test_corrupt_draft_returns_none_not_exception(self):
        self.s.draft_path.write_text("not json", encoding="utf-8")
        self.assertIsNone(self.s.load_draft())
        self.s.draft_path.write_text(json.dumps({"document": {"format": "bad"}}), encoding="utf-8")
        self.assertIsNone(self.s.load_draft())
        self.assertTrue(self.s.log_path.exists())

    def test_templates_add_order_normalise_and_delete(self):
        self.assertEqual(self.s.load_templates(), [])
        nodes = make_doc("源", "模板按钮")["nodes"]
        rec1 = self.s.add_template("第一套", nodes)
        rec2 = self.s.add_template("第二套", nodes)
        self.assertNotEqual(rec1["id"], rec2["id"])
        self.assertTrue(rec1["id"].startswith("t_"))
        loaded = self.s.load_templates()
        self.assertEqual([t["name"] for t in loaded], ["第二套", "第一套"])  # 新模板在前
        self.assertEqual(loaded[0]["nodes"][0]["props"]["label"], "模板按钮")
        self.assertTrue(self.s.delete_template(rec1["id"]))
        self.assertFalse(self.s.delete_template(rec1["id"]))
        self.assertEqual([t["name"] for t in self.s.load_templates()], ["第二套"])
        self.assertEqual(self.s.add_template("   ", nodes)["name"], "未命名组合")

    def test_global_settings_defaults_roundtrip_and_corrupt_fallback(self):
        self.assertEqual(self.s.load_settings(), {"show_grid": True, "snap": True, "autosave": True, "update_download_dir": ""})
        self.assertFalse(self.s.settings_path.exists())  # 只读默认不创建文件，不改用户目录
        saved = self.s.save_settings({"show_grid": False, "snap": "不对", "autosave": False, "无关字段": 123})
        expected = {"show_grid": False, "snap": True, "autosave": False, "update_download_dir": ""}
        self.assertEqual(saved, expected)
        self.assertEqual(self.s.load_settings(), expected)
        self.assertEqual(json.loads(self.s.settings_path.read_text(encoding="utf-8")), expected)
        # 设置属于软件数据目录，不是某个工程/草稿；损坏也只回默认并记录，不打断启动。
        self.s.settings_path.write_text("{broken", encoding="utf-8")
        self.assertEqual(self.s.load_settings(), {"show_grid": True, "snap": True, "autosave": True, "update_download_dir": ""})
        self.assertTrue(self.s.log_path.exists())
        self.s.settings_path.write_text(json.dumps([True, False]), encoding="utf-8")
        self.assertEqual(self.s.load_settings(), {"show_grid": True, "snap": True, "autosave": True, "update_download_dir": ""})
        # v1.5.1：更新下载目录必须是绝对路径；坏值/相对路径只回空（默认目录），不阻断设置读取。
        custom = str(Path(self._tmp.name) / "我的更新下载")
        saved_dir = self.s.save_settings({"show_grid": True, "snap": True, "autosave": True, "update_download_dir": custom})
        self.assertEqual(saved_dir["update_download_dir"], custom)
        self.assertEqual(self.s.load_settings()["update_download_dir"], custom)
        for bad in ("相对路径/下载", 123, "x" * 3000, "C:/ok\x00bad"):
            self.assertEqual(self.s.save_settings({"update_download_dir": bad})["update_download_dir"], "")

    def test_corrupt_templates_do_not_break_library(self):
        self.s.templates_path.write_text("broken", encoding="utf-8")
        self.assertEqual(self.s.load_templates(), [])
        good = make_doc("源", "好模板")["nodes"]
        payload = {"format": "cuihom.ui-template-library", "version": 1, "templates": [
            {"id": "bad", "name": "坏节点", "nodes": [{"type": "not-a-type"}]},
            {"id": "good", "name": "好模板", "nodes": good},
        ]}
        self.s.templates_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        loaded = self.s.load_templates()
        self.assertEqual([t["id"] for t in loaded], ["good"])
        self.assertIn("忽略损坏", self.s.log_path.read_text(encoding="utf-8"))


class ExamplesAndPathsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_ex_")
        self.s = Storage(str(Path(self._tmp.name) / "data"))

    def tearDown(self):
        self._tmp.cleanup()

    def test_examples_index_and_safe_loading(self):
        entries = self.s.list_examples()
        self.assertEqual(len(entries), 6)
        self.assertEqual(entries[0]["file"], "01-星港远征-主菜单.cui.json")
        self.assertEqual([e["title"] for e in entries][1:3], ["原版灰 · 工作台与背包", "浅灰模组 · 契魂台点数面板（无物品格）"])
        self.assertEqual([e["title"] for e in entries][4], "静屿 · 偏好设置")
        self.assertEqual(entries[-1]["title"], "边界之外 · 任务 HUD")
        gray_mod = self.s.load_example(entries[2]["file"])
        self.assertFalse(any(n["type"] == "slot" for n in gray_mod["nodes"]))
        self.assertEqual((gray_mod["screen"]["width"], gray_mod["screen"]["height"]), (640, 480))
        for e in entries:
            doc = self.s.load_example(e["file"])
            self.assertEqual(doc["format"], C.FORMAT)
            self.assertIn("meta", doc)
            self.assertGreater(len(doc["nodes"]), 0)
        for bad in ("../README.md", "..\\README.md", "sub/file.json", "", ".", ".."):
            with self.subTest(bad=bad), self.assertRaises((ValueError, FileNotFoundError)):
                self.s.load_example(bad)
        with self.assertRaises(FileNotFoundError):
            self.s.load_example("不存在的示例.cui.json")

    def test_default_export_file_stays_in_export_dir(self):
        for name in ("正常名称", "a/b:c*d?e", "CON", "  ", "../../逃逸"):
            path = Path(self.s.default_export_file(name, ".png"))
            with self.subTest(name=name):
                self.assertEqual(path.parent, self.s.exports_dir)
                self.assertEqual(path.resolve().parent, self.s.exports_dir.resolve())  # 最多只会在导出目录内，不会越界
                self.assertEqual(path.suffix, ".png")
                self.assertFalse(any(ch in path.name for ch in '<>:"/\\|?*'))
        self.assertEqual(Path(self.s.default_export_file("甲", ".cui.json")).name, "甲.cui.json")

    def test_log_appends(self):
        self.s.log("第一条")
        self.s.log("第二条\n多行")
        text = self.s.log_path.read_text(encoding="utf-8")
        self.assertIn("第一条", text)
        self.assertIn("第二条", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
