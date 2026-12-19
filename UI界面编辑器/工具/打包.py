# -*- coding: utf-8 -*-
"""重新打包 Windows 独立版（PyInstaller onedir）。

用法（在工程目录下）：
    python 工具/打包.py

输出：发布/布置工坊/布置工坊.exe（整个文件夹可拷贝给没有装 Python / PySide6 的电脑）。
只依赖 PySide6 的 Core / Gui / Widgets / Svg；已排除 WebEngine / Quick / QML / 测试库等。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    entry = ROOT / "布置工坊.py"
    resources = ROOT / "资源"
    examples = ROOT / "示例"
    icon = resources / "app_icon.ico"
    for required in (entry, resources / "theme.qss", icon, examples / "index.json"):
        if not required.exists():
            print(f"缺少打包所需文件：{required}")
            return 1
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onedir", "--windowed",
        "--name", "布置工坊",
        "--distpath", str(ROOT / "发布"),
        "--workpath", str(ROOT / "构建缓存"),
        "--specpath", str(ROOT / "工具"),
        "--icon", str(icon),
        "--add-data", f"{resources};资源",
        "--add-data", f"{examples};示例",
    ]
    # 这些模块没有被使用；排除后安装包约 110 MB（未排除时会带入大量 Qt 组件）。
    for module in (
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
        "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtQuick3D",
        "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
        "PySide6.QtCharts", "PySide6.QtTest", "PySide6.QtSql", "PySide6.QtDesigner",
        "tkinter", "unittest", "PIL", "numpy", "pydoc", "doctest",
    ):
        cmd += ["--exclude-module", module]
    cmd.append(str(entry))
    started = time.time()
    print("开始打包，约需 1–2 分钟……")
    # 直接继承控制台输出：PowerShell 把 PyInstaller 的 INFO 写到 stderr 属于正常现象。
    code = subprocess.call(cmd, cwd=str(ROOT))
    if code != 0:
        print(f"打包失败，退出码 {code}。可查看 构建缓存/布置工坊/warn-布置工坊.txt。")
        return code
    out = ROOT / "发布" / "布置工坊" / "布置工坊.exe"
    files = list((ROOT / "发布" / "布置工坊").rglob("*"))
    total = sum(p.stat().st_size for p in files if p.is_file())
    print(f"完成：{out}")
    print(f"共 {sum(1 for p in files if p.is_file())} 个文件，约 {total / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒。")
    print("提示：发布的是整个「发布/布置工坊」文件夹；用户数据会在这个文件夹下的「用户数据」里。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
