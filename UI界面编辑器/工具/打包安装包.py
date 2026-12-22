# -*- coding: utf-8 -*-
"""编译布置工坊 Windows 安装程序（Inno Setup 6）。

用法（在应用根目录）：
    python 工具\\打包安装包.py           使用已打好的 发布\\布置工坊.exe
    python 工具\\打包安装包.py --全部    先重打单文件 EXE，再编译安装程序

输出：发布\\Buzhi-Layout-Studio-Setup.exe。GitHub Release 上传这个安装程序；
它是稳定英文名，README 的 releases/latest/download 链接始终指向最新版。
首次安装由 Inno 向导手动选目录并可勾选桌面快捷方式；安装后应用的用户数据
（工程、备份、导出、设置）在所选目录的 用户数据\\ 下。
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "工具"
PAYLOAD = ROOT / "发布" / "布置工坊.exe"
OUTPUT = ROOT / "发布" / "Buzhi-Layout-Studio-Setup.exe"
SCRIPT = TOOLS / "安装包.iss"
LANGUAGE = TOOLS / "ChineseSimplified.isl"


def find_iscc() -> str:
    direct = shutil.which("ISCC.exe") or shutil.which("iscc")
    if direct:
        return direct
    candidates = [
        Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    return str(next((p for p in candidates if p.is_file()), ""))


def ensure_bom(path: Path) -> None:
    """Inno Setup 识别中文脚本/语言文件需要 UTF-8 BOM。"""
    raw = path.read_bytes()
    if not raw.startswith(b"\xef\xbb\xbf"):
        path.write_bytes(b"\xef\xbb\xbf" + raw)


def main() -> int:
    if "--全部" in sys.argv or "--all" in sys.argv:
        print("1/2 重新打包单文件 EXE（作为安装包内的程序文件）……")
        if subprocess.call([sys.executable, str(TOOLS / "打包.py")], cwd=str(ROOT)) != 0:
            print("单文件 EXE 打包失败，安装程序未编译。")
            return 1

    for required in (PAYLOAD, SCRIPT, LANGUAGE, ROOT / "资源" / "app_icon.ico", ROOT / ".." / "LICENSE"):
        if not required.is_file():
            print(f"缺少安装包所需文件：{required}")
            return 1
    iscc = find_iscc()
    if not iscc:
        print("没找到 Inno Setup 6 的 ISCC.exe。安装 Inno Setup 6 后重试。")
        return 1

    sys.path.insert(0, str(ROOT))
    from app.version import APP_VERSION
    parts = [int(x) for x in APP_VERSION.split(".") if x.isdigit()]
    version4 = ".".join(str(x) for x in (parts + [0, 0, 0, 0])[:4])
    ensure_bom(SCRIPT)
    ensure_bom(LANGUAGE)
    print(f"2/2 编译安装程序：布置工坊 v{APP_VERSION}……")
    started = time.time()
    cmd = [iscc, "/Q", f"/DAppVersion={APP_VERSION}", f"/DAppVersion4={version4}", str(SCRIPT)]
    if subprocess.call(cmd, cwd=str(TOOLS)) != 0 or not OUTPUT.is_file():
        print("Inno Setup 编译失败，请查看上面的编译信息。")
        return 1
    print(f"完成：{OUTPUT}")
    print(f"安装程序 {OUTPUT.stat().st_size / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒。")
    print("SHA-256：" + hashlib.sha256(OUTPUT.read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
