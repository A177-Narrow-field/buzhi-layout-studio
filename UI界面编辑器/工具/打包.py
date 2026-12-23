# -*- coding: utf-8 -*-
"""重新打包 Windows 独立版（PyInstaller）。

用法（在工程目录下）：
    python 工具/打包.py             打单文件便携版：发布/布置工坊.exe
    python 工具/打包.py --onedir    打目录版：发布/安装载荷/布置工坊/布置工坊.exe + _internal
    python 工具/打包.py --all       两种都打（发布用）

安装程序使用目录版作为程序载荷，主程序旁的 _internal 已经解包，更新重启不用再释放运行环境。
单文件便携版仍可单独下载、直接运行；首次启动时会把运行环境解压到临时目录，退出自动清理。
用户工程都在程序旁的 用户数据/，两种形态的数据格式相同。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASES = ROOT / "发布"
PORTABLE_EXE = RELEASES / "布置工坊.exe"
INSTALL_DIST = RELEASES / "安装载荷"
INSTALL_DIR = INSTALL_DIST / "布置工坊"
INSTALL_EXE = INSTALL_DIR / "布置工坊.exe"
INSTALL_INTERNAL = INSTALL_DIR / "_internal"

EXCLUDED_MODULES = (
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtQml", "PySide6.QtQuick3D",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtCharts", "PySide6.QtTest", "PySide6.QtSql", "PySide6.QtDesigner",
    "tkinter", "unittest", "PIL", "numpy", "pydoc", "doctest",
)


def pyinstaller_command(mode: str) -> list[str]:
    """返回打包命令；单文件与目录版用不同的输出/缓存路径，不能互相覆盖。"""
    if mode not in ("onefile", "onedir"):
        raise ValueError("未知打包形态：" + str(mode))
    onefile = mode == "onefile"
    dist = RELEASES if onefile else INSTALL_DIST
    work = ROOT / "构建缓存" / ("单文件" if onefile else "目录版")
    spec = ROOT / "工具" if onefile else work
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile" if onefile else "--onedir", "--windowed",
        "--name", "布置工坊",
        "--distpath", str(dist),
        "--workpath", str(work),
        "--specpath", str(spec),
        "--icon", str(ROOT / "资源" / "app_icon.ico"),
        "--add-data", f"{ROOT / '资源'};资源",
        "--add-data", f"{ROOT / '示例'};示例",
    ]
    # 这些模块没有被使用；排除后运行环境更小（未排除时会带入大量 Qt 组件）。
    for module in EXCLUDED_MODULES:
        cmd += ["--exclude-module", module]
    cmd.append(str(ROOT / "布置工坊.py"))
    return cmd


def build(mode: str) -> int:
    started = time.time()
    label = "单文件便携版" if mode == "onefile" else "目录安装版"
    print(f"开始打包{label}，约需 1–3 分钟……", flush=True)
    code = subprocess.call(pyinstaller_command(mode), cwd=str(ROOT))
    if code != 0:
        print(f"{label}打包失败，退出码 {code}。可查看 构建缓存/布置工坊/warn-布置工坊.txt。")
        return code
    out = PORTABLE_EXE if mode == "onefile" else INSTALL_EXE
    if not out.is_file():
        print(f"{label}打包命令已结束，但没找到输出：{out}")
        return 1
    if mode == "onefile":
        print(f"完成：{out}（单文件 EXE，{out.stat().st_size / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒）", flush=True)
    else:
        if not INSTALL_INTERNAL.is_dir() or not any(INSTALL_INTERNAL.iterdir()):
            print(f"目录版缺少运行环境：{INSTALL_INTERNAL}")
            return 1
        files = [p for p in INSTALL_DIR.rglob("*") if p.is_file()]
        total = sum(p.stat().st_size for p in files) / 1024 / 1024
        print(f"完成：{INSTALL_DIR}（EXE + _internal，{len(files)} 个文件，{total:.1f} MB；用时 {time.time() - started:.0f} 秒）", flush=True)
    return 0


def main() -> int:
    entry = ROOT / "布置工坊.py"
    resources = ROOT / "资源"
    examples = ROOT / "示例"
    for required in (entry, resources / "theme.qss", resources / "app_icon.ico", examples / "index.json"):
        if not required.exists():
            print(f"缺少打包所需文件：{required}")
            return 1
    args = set(sys.argv[1:])
    if args & {"--全部", "--all"}:
        modes = ["onefile", "onedir"]
    elif args & {"--目录版", "--安装版", "--onedir"}:
        modes = ["onedir"]
    elif not args or args & {"--单文件", "--便携版", "--onefile"}:
        modes = ["onefile"]
    else:
        print("未知参数。可用：--onefile（默认）、--onedir、--all。")
        return 2
    for mode in modes:
        code = build(mode)
        if code:
            return code
    if "onedir" in modes:
        print("提示：目录版输出到 发布/安装载荷/布置工坊/，请保留 EXE 与 _internal 同级。")
    else:
        print("提示：发布/布置工坊.exe 是单文件便携版，可直接运行；它不是安装包的程序载荷。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
