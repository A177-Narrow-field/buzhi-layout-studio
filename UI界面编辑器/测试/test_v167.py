# -*- coding: utf-8 -*-
"""v1.6.7：更新重启不得继承 PyInstaller onefile 的旧父进程环境。"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app import updater as U

ROOT = Path(__file__).resolve().parent.parent


class PyInstallerEnvironmentV167Tests(unittest.TestCase):
    def test_child_environment_strips_all_private_markers_case_insensitively_and_forces_official_reset(self):
        original = {
            "PATH": r"C:\Windows\System32",
            "QT_QPA_PLATFORM": "offscreen",
            "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI_OLD_PROCESS_DELETED",
            "_PYI_ARCHIVE_FILE": r"D:\布置工坊\布置工坊.exe",
            "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_PYI_SPLASH_IPC": "12345",
            "_PYI_FUTURE_PRIVATE_MARKER": "must-not-leak",
            "_MEIPASS": r"C:\Temp\_MEI_OLD_PROCESS_DELETED",
            "_MEIPASS2": r"C:\Temp\_MEI_OLD_PROCESS_DELETED",
            "_meipass_legacy_lower": "must-not-leak",
            "PYINSTALLER_RESET_ENVIRONMENT": "0",
        }
        before = dict(original)
        cleaned = U.clean_child_environment(original)
        self.assertEqual(original, before)  # 不改当前旧进程的环境，只给派生的新进程。
        self.assertEqual(cleaned, {"PATH": r"C:\Windows\System32", "QT_QPA_PLATFORM": "offscreen", "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        already_reset = U.clean_child_environment({"PYINSTALLER_RESET_ENVIRONMENT": "1", "KEEP": "value"})
        self.assertEqual(already_reset, {"PYINSTALLER_RESET_ENVIRONMENT": "1", "KEEP": "value"})
        with mock.patch.dict(os.environ, {"_PYI_ARCHIVE_FILE": "old", "_MEIPASS2": "old", "BUZHI_TEST_KEEP": "yes", "PYINSTALLER_RESET_ENVIRONMENT": "0"}, clear=True):
            live = U.clean_child_environment()
        self.assertEqual(live, {"BUZHI_TEST_KEEP": "yes", "PYINSTALLER_RESET_ENVIRONMENT": "1"})

    def test_detached_installer_and_restart_spawn_receive_cleaned_environment_not_polluted_os_environ(self):
        polluted = {
            "PATH": r"C:\Windows\System32", "_PYI_ARCHIVE_FILE": r"D:\布置工坊\布置工坊.exe",
            "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI_OLD_PROCESS_DELETED", "_PYI_PARENT_PROCESS_LEVEL": "1",
            "_PYI_SPLASH_IPC": "42", "_MEIPASS": "old", "_MEIPASS2": "old", "PYINSTALLER_RESET_ENVIRONMENT": "0",
        }
        fake_process = object()
        with mock.patch.dict(os.environ, polluted, clear=True), mock.patch.object(U.subprocess, "Popen", return_value=fake_process) as popen:
            result = U._spawn_detached([r"D:\布置工坊\用户数据\更新\Buzhi-Layout-Studio-Setup-v1.6.7.exe"], r"D:\布置工坊\用户数据\更新")
        self.assertIs(result, fake_process)
        self.assertEqual(popen.call_count, 1)
        passed = popen.call_args.kwargs["env"]
        self.assertEqual(passed, {"PATH": r"C:\Windows\System32", "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        self.assertEqual(popen.call_args.args[0], [r"D:\布置工坊\用户数据\更新\Buzhi-Layout-Studio-Setup-v1.6.7.exe"])
        self.assertEqual(popen.call_args.kwargs["cwd"], r"D:\布置工坊\用户数据\更新")
        self.assertTrue(popen.call_args.kwargs["close_fds"])
        # 安装程序的命令行与静默原位升级语义未变，只换了它继承的环境。
        self.assertIn("/VERYSILENT", U.build_installer_command(Path(r"D:\安装包.exe"), r"D:\布置工坊"))

    def test_installer_contract_runs_hidden_clean_launcher_not_new_exe_with_inherited_old_markers(self):
        iss = (ROOT / "工具" / "安装包.iss").read_text(encoding="utf-8")
        self.assertIn('Source: "launch-clean.cmd"; DestDir: "{app}"', iss)
        run_block = iss.split("[Run]", 1)[1].split("[UninstallDelete]", 1)[0]
        self.assertIn('Filename: "{sys}\\cmd.exe"', run_block)
        self.assertIn("launch-clean.cmd", run_block)
        self.assertIn("runhidden", run_block)
        active_run_lines = [line.strip() for line in run_block.splitlines() if line.strip() and not line.lstrip().startswith(";")]
        self.assertFalse(any(line.startswith('Filename: "{app}') for line in active_run_lines))
        launcher = (ROOT / "工具" / "launch-clean.cmd").read_text(encoding="ascii")
        for marker in ("_PYI_APPLICATION_HOME_DIR", "_PYI_ARCHIVE_FILE", "_PYI_PARENT_PROCESS_LEVEL", "_PYI_SPLASH_IPC", "_MEIPASS", "_MEIPASS2"):
            self.assertIn(f'set "{marker}="', launcher)
        self.assertIn('set "PYINSTALLER_RESET_ENVIRONMENT=1"', launcher)
        self.assertIn('start "" "%~1"', launcher)
        self.assertNotIn("布置工坊", launcher)  # 脚本保持纯 ASCII；中文目标路径由 Inno 作为参数传入。

    @unittest.skipUnless(sys.platform == "win32", "真实 cmd.exe 继承环境测试只在 Windows 运行")
    def test_real_cmd_launcher_removes_polluted_environment_before_start_independent_child(self):
        with tempfile.TemporaryDirectory(prefix="buzhi_v167_launcher_") as d:
            folder = Path(d) / "cmd folder with spaces"
            folder.mkdir()
            launcher = folder / "launch-clean.cmd"
            record = folder / "record.cmd"
            dump = folder / "inherited_env.txt"
            launcher.write_bytes((ROOT / "工具" / "launch-clean.cmd").read_bytes())
            # start 一个 .cmd 会由 cmd /K 承载；末尾 exit 让记录目标自己关闭，不留下测试进程。
            record.write_text("@echo off\r\nset > \"" + str(dump) + "\"\r\nexit\r\n", encoding="ascii")
            env = dict(os.environ)
            env.update({
                "_PYI_APPLICATION_HOME_DIR": r"C:\Temp\_MEI_OLD_PROCESS_DELETED", "_PYI_ARCHIVE_FILE": record.name,
                "_PYI_PARENT_PROCESS_LEVEL": "1", "_PYI_SPLASH_IPC": "77", "_MEIPASS": "old", "_MEIPASS2": "old",
                "PYINSTALLER_RESET_ENVIRONMENT": "0", "BUZHI_V167_KEEP_ME": "still-here",
            })
            # 与 Inno [Run] 的实际调用形式相同：cmd /c "<launcher>" "<target>"，两个路径都含空格。
            command = f'{os.environ["COMSPEC"]} /d /c ""{launcher}" "{record}""'
            subprocess.run(command, env=env, timeout=10, check=False)
            deadline = time.monotonic() + 8.0
            text = ""
            while time.monotonic() < deadline:
                if dump.exists():
                    try:
                        text = dump.read_text(encoding="mbcs", errors="replace")
                    except PermissionError:
                        text = ""
                    if "BUZHI_V167_KEEP_ME=still-here" in text:
                        break
                time.sleep(0.05)
            self.assertIn("BUZHI_V167_KEEP_ME=still-here", text, "launcher 未启动目标或未继承普通环境")
            keys = {line.split("=", 1)[0].upper() for line in text.splitlines() if "=" in line}
            self.assertIn("PYINSTALLER_RESET_ENVIRONMENT", keys)
            env_lines = {line.split("=", 1)[0].upper(): line.split("=", 1)[1] for line in text.splitlines() if "=" in line}
            self.assertEqual(env_lines["PYINSTALLER_RESET_ENVIRONMENT"], "1")
            self.assertEqual([k for k in keys if k.startswith("_PYI_") or k.startswith("_MEIPASS")], [])


if __name__ == "__main__":
    unittest.main()
