# -*- coding: utf-8 -*-
"""v1.8.0：安装版使用目录式载荷加速重启，单文件便携版仍独立存在。"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load_packager():
    path = ROOT / "工具" / "打包.py"
    spec = importlib.util.spec_from_file_location("buzhi_packager_v180", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OnedirPackagingTests(unittest.TestCase):
    def test_two_modes_use_distinct_outputs_and_cache_paths(self):
        pack = load_packager()
        portable = pack.pyinstaller_command("onefile")
        installed = pack.pyinstaller_command("onedir")

        def option(command, flag):
            return command[command.index(flag) + 1]

        self.assertIn("--onefile", portable)
        self.assertNotIn("--onefile", installed)
        self.assertIn("--onedir", installed)
        self.assertIn("--windowed", portable)
        self.assertIn("--windowed", installed)
        self.assertEqual(Path(option(portable, "--distpath")), pack.RELEASES)
        self.assertEqual(Path(option(installed, "--distpath")), pack.INSTALL_DIST)
        self.assertEqual(pack.INSTALL_EXE, pack.INSTALL_DIST / "布置工坊" / "布置工坊.exe")
        self.assertEqual(pack.INSTALL_INTERNAL, pack.INSTALL_EXE.parent / "_internal")
        self.assertNotEqual(option(portable, "--workpath"), option(installed, "--workpath"))
        self.assertNotEqual(option(portable, "--specpath"), option(installed, "--specpath"))
        self.assertEqual(portable[-1], str(ROOT / "布置工坊.py"))
        self.assertEqual(installed[-1], str(ROOT / "布置工坊.py"))
        self.assertEqual(portable.count("--add-data"), 2)
        self.assertEqual(installed.count("--add-data"), 2)
        with self.assertRaises(ValueError):
            pack.pyinstaller_command("unknown")

    def test_all_builds_both_modes_while_default_stays_portable(self):
        pack = load_packager()
        for args, expected in ((["--all"], ["onefile", "onedir"]), (["--全部"], ["onefile", "onedir"]),
                               (["--onedir"], ["onedir"]), ([], ["onefile"])):
            with self.subTest(args=args):
                built = []
                with mock.patch.object(pack.sys, "argv", ["打包.py", *args]), \
                        mock.patch.object(pack, "build", side_effect=lambda mode: built.append(mode) or 0):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(pack.main(), 0)
                self.assertEqual(built, expected)


class ShapeNamingTests(unittest.TestCase):
    def test_multi_shape_module_and_its_fields_are_named_shape(self):
        from app import catalog
        from app import modules

        item = next(entry for group in modules.LIBRARY_GROUPS for entry in group["items"] if entry["id"] == "base_shape")
        self.assertEqual(catalog.SHAPE_LABEL, "形状")
        self.assertEqual(item["label"], catalog.SHAPE_LABEL)
        self.assertEqual(catalog.TYPE_META["shape"]["label"], catalog.SHAPE_LABEL)
        nodes = modules.build_item("base_shape")
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["type"], "shape")
        self.assertEqual(nodes[0]["name"], "形状")
        self.assertEqual(nodes[0]["props"]["shape"], "ellipse")
        self.assertIn("圆", item["keywords"])
        inspector = (ROOT / "app" / "inspector.py").read_text(encoding="utf-8")
        self.assertNotIn("图形种类", inspector)
        self.assertNotIn("装饰圆形", inspector)
        self.assertEqual(inspector.count('make_field(C.SHAPE_LABEL, self._select("node", "props.shape", C.SHAPE_CHOICES), self.content)'), 1)
        self.assertEqual(inspector.count("self._add(self._shape_field())"), 2)


if __name__ == "__main__":
    unittest.main()
