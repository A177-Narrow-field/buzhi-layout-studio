# -*- coding: utf-8 -*-
"""重新打包 Windows 独立版（PyInstaller 单文件 EXE）。

用法（在工程目录下）：
    python 工具/打包.py

输出：发布/布置工坊.exe，作为 Inno 安装包内的程序载荷，也可单独便携运行。
随后运行 ``python 工具/打包安装包.py`` 生成 GitHub 发布的安装程序
``发布/Buzhi-Layout-Studio-Setup.exe``；或加 ``--全部`` 一步完成两者。
只依赖 PySide6 的 Core / Gui / Widgets / Svg；已排除 WebEngine / Quick / QML / 测试库等。
Qt 临时解包目录由 PyInstaller 退出时自动清理，用户工程在 EXE 旁的 用户数据/。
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
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "布置工坊",
        "--distpath", str(ROOT / "发布"),
        "--workpath", str(ROOT / "构建缓存"),
        "--specpath", str(ROOT / "工具"),
        "--icon", str(icon),
        "--add-data", f"{resources};资源",
        "--add-data", f"{examples};示例",
    ]
    # 这些模块没有被使用；排除后单文件体积更小（未排除时会带入大量 Qt 组件）。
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
    print("开始打包单文件 EXE，约需 2–4 分钟……")
    # 直接继承控制台输出：PowerShell 把 PyInstaller 的 INFO 写到 stderr 属于正常现象。
    code = subprocess.call(cmd, cwd=str(ROOT))
    if code != 0:
        print(f"打包失败，退出码 {code}。可查看 构建缓存/布置工坊/warn-布置工坊.txt。")
        return code
    out = ROOT / "发布" / "布置工坊.exe"
    print(f"完成：{out}")
    print(f"单文件 EXE，约 {out.stat().st_size / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒。")
    print("提示：这是安装包内的程序载荷，也可直接运行；用户数据在 EXE 旁的 用户数据/。再运行 工具/打包安装包.py 编译 Windows 安装程序。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
