# -*- coding: utf-8 -*-
"""从软件总设置调用 Inno 卸载程序；只负责定位和启动，不删除用户数据。"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path


class UninstallerError(RuntimeError):
    pass


def find_uninstaller(target_exe=None) -> Path | None:
    target = Path(target_exe or sys.executable).resolve()
    folder = target.parent
    if not (folder / "unins000.dat").is_file():
        return None
    preferred = folder / "unins000.exe"
    if preferred.is_file():
        return preferred.resolve()
    for candidate in sorted(folder.glob("unins*.exe")):
        if candidate.is_file():
            return candidate.resolve()
    return None


def build_uninstaller_command(uninstaller_path) -> list[str]:
    source = Path(uninstaller_path).resolve()
    if not source.is_file():
        raise UninstallerError("找不到卸载程序，可能软件已经卸载。")
    return [str(source), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS"]


def build_delayed_launch_script(uninstaller_path, wait_pid=None, delay_ms=650) -> str:
    command = build_uninstaller_command(uninstaller_path)
    pid = int(os.getpid() if wait_pid is None else wait_pid)
    quote = lambda value: "'" + str(value).replace("'", "''") + "'"
    arguments = ",".join(quote(part) for part in command[1:])
    lines = [f"$p=Get-Process -Id {pid} -ErrorAction SilentlyContinue"]
    lines.append("if($p){try{$p.WaitForExit(12000)|Out-Null}catch{}}")
    lines.append(f"Start-Sleep -Milliseconds {int(delay_ms)}")
    lines.append(f"Start-Process -FilePath {quote(command[0])} -ArgumentList @({arguments})")
    return "\n".join(lines)


def launch_uninstaller(uninstaller_path, wait_pid=None, delay_ms=650) -> int:
    """Hide a short-lived PowerShell helper which waits for this EXE to exit, then uninstalls.

    Inno's uninstaller cannot delete the executable while it is still mapped. The helper
    runs outside the app with no console window; the app closes immediately after spawning it.
    """
    source = Path(uninstaller_path).resolve()
    script = build_delayed_launch_script(source, wait_pid=wait_pid, delay_ms=delay_ms)
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    system_root = os.environ.get("SystemRoot") or r"C:\Windows"
    powershell = str(Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
    flags = 0
    if sys.platform == "win32":
        flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
                 | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    try:
        process = subprocess.Popen([powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                   cwd=str(source.parent), close_fds=True, creationflags=flags,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise UninstallerError(f"无法启动卸载程序：{exc}") from exc
    return int(process.pid)
