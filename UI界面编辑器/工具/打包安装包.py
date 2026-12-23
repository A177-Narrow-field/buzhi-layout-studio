# -*- coding: utf-8 -*-
"""编译布置工坊 Windows 安装程序（Inno Setup 6）。

用法（在应用根目录）：
    python 工具\\打包安装包.py           使用已打好的目录版载荷
    python 工具\\打包安装包.py --全部    先重打单文件便携版和目录版 EXE，再编译安装程序

产物：
    发布\\安装载荷\\布置工坊\\布置工坊.exe + _internal  安装版程序文件
    发布\\布置工坊.exe                                单文件便携版（不上安装包）
    发布\\Buzhi-Layout-Studio-Setup.exe               GitHub 发布安装程序

安装版把已经解包的运行环境直接安装到所选目录，更新后打开主程序不用再释放一份临时环境；
安装程序仍是稳定的英文名。首次安装可手动选目录和桌面快捷方式，用户数据在所选目录的
用户数据\\ 下。单文件便携版保留在 Release 里单独下载，不混入安装目录。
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
INSTALL_DIR = ROOT / "发布" / "安装载荷" / "布置工坊"
PAYLOAD_EXE = INSTALL_DIR / "布置工坊.exe"
PAYLOAD_INTERNAL = INSTALL_DIR / "_internal"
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
        print("1/3 重新打包单文件便携版和目录版（目录版作为安装包内的程序文件）……", flush=True)
        if subprocess.call([sys.executable, str(TOOLS / "打包.py"), "--all"], cwd=str(ROOT)) != 0:
            print("程序文件打包失败，安装程序未编译。")
            return 1

    for required in (
        PAYLOAD_EXE, PAYLOAD_INTERNAL, SCRIPT, LANGUAGE,
        ROOT / "资源" / "app_icon.ico", ROOT.parent / "LICENSE",
    ):
        if not required.exists():
            print(f"缺少安装包所需文件：{required}（目录版请先运行 工具/打包.py --onedir）")
            return 1
    if not any(PAYLOAD_INTERNAL.iterdir()):
        print(f"目录版运行环境为空：{PAYLOAD_INTERNAL}")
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
    print(f"2/3 编译安装程序：布置工坊 v{APP_VERSION}……", flush=True)
    started = time.time()
    cmd = [iscc, "/Q", f"/DAppVersion={APP_VERSION}", f"/DAppVersion4={version4}", str(SCRIPT)]
    if subprocess.call(cmd, cwd=str(TOOLS)) != 0 or not OUTPUT.is_file():
        print("Inno Setup 编译失败，请查看上面的编译信息。")
        return 1
    portable = ROOT / "发布" / "布置工坊.exe"
    print(f"3/3 发布文件：{OUTPUT}；便携单文件：{portable}", flush=True)
    print(f"安装程序 {OUTPUT.stat().st_size / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒。", flush=True)
    print("SHA-256（安装程序）：" + hashlib.sha256(OUTPUT.read_bytes()).hexdigest())
    if portable.is_file():
        print("SHA-256（便携版）：" + hashlib.sha256(portable.read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
