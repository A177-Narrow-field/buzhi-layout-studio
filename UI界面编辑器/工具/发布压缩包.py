# -*- coding: utf-8 -*-
"""把发布/布置工坊 打成可直接分发的便携 zip（保留中文路径、UTF-8 文件名标志和空的用户数据目录）。

用法：
    python 工具/发布压缩包.py
输出：发布/布置工坊-v1.0.0-便携版.zip（整个 布置工坊/ 文件夹在压缩包根目录下）。
运行前请先执行 python 工具/打包.py。此脚本只读取发布目录，不会启动或修改 EXE。
"""
from __future__ import annotations

import os
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.version import APP_VERSION  # noqa: E402


def main() -> int:
    folder = ROOT / "发布" / "布置工坊"
    exe = folder / "布置工坊.exe"
    dest = ROOT / "发布" / f"布置工坊-v{APP_VERSION}-便携版.zip"
    if not exe.exists():
        print(f"找不到 {exe}，请先运行 python 工具/打包.py")
        return 1
    tmp = dest.with_name(dest.name + ".part")
    if tmp.exists():
        tmp.unlink()
    started = time.time()
    entries = 0
    files = 0
    print("正在压缩便携版（约 45 MB）……")
    # Python zipfile 会给包含中文的条目写入 UTF-8 文件名标志；相比 PowerShell Compress-Archive
    # 在不同系统/解压器下更稳妥。目录条目也写入，空用户数据目录解压后仍保留。
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(folder.rglob("*")):
            arc = "布置工坊/" + path.relative_to(folder).as_posix()
            if path.is_dir():
                z.writestr(arc + "/", b"")
                entries += 1
            elif path.is_file():
                z.write(path, arc)
                entries += 1
                files += 1
    os.replace(tmp, dest)
    print(f"完成：{dest}")
    print(f"{files} 个文件 / {entries} 个条目，ZIP {dest.stat().st_size / 1024 / 1024:.1f} MB；用时 {time.time() - started:.0f} 秒。")
    print("提示：分发/拷贝时给整个 zip；解压后的用户数据在 布置工坊/用户数据/。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
