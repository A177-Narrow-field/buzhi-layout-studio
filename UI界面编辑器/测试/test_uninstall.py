from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from qt_test_utils import get_app

from PySide6.QtWidgets import QMessageBox, QWidget

from app import dialogs as DLG
from app import uninstaller as UN


class UninstallerCoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_uninstall_core_")
        self.root = Path(self._tmp.name)
        self.target = self.root / "布置工坊.exe"
        self.target.write_bytes(b"app")

    def tearDown(self):
        self._tmp.cleanup()

    def make_installed(self, name="unins000.exe"):
        (self.root / "unins000.dat").write_bytes(b"Inno uninstall database")
        exe = self.root / name
        exe.write_bytes(b"uninstaller")
        return exe

    def test_finder_requires_installed_manifest_and_prefers_standard_name(self):
        self.assertIsNone(UN.find_uninstaller(self.target))
        (self.root / "unins000.dat").write_bytes(b"data")
        self.assertIsNone(UN.find_uninstaller(self.target))
        other = self.root / "unins001.exe"
        other.write_bytes(b"other")
        self.assertEqual(UN.find_uninstaller(self.target), other.resolve())
        standard = self.root / "unins000.exe"
        standard.write_bytes(b"standard")
        self.assertEqual(UN.find_uninstaller(self.target), standard.resolve())

    def test_installer_script_deletes_entire_user_data_tree_on_uninstall(self):
        iss = (Path(__file__).resolve().parents[1] / "工具" / "安装包.iss").read_text(encoding="utf-8")
        section = iss.split("[UninstallDelete]", 1)[1]
        self.assertIn('Type: filesandordirs; Name: "{app}\\用户数据"', section)
        self.assertIn('Type: dirifempty; Name: "{app}"', section)
        self.assertNotIn("不随卸载删除", section)

    def test_installer_tracks_the_complete_onedir_runtime_for_uninstall(self):
        iss = (Path(__file__).resolve().parents[1] / "工具" / "安装包.iss").read_text(encoding="utf-8")
        files = iss.split("[Files]", 1)[1].split("[Icons]", 1)[0]
        self.assertIn('Source: "..\\发布\\安装载荷\\布置工坊\\布置工坊.exe"; DestDir: "{app}"', files)
        self.assertIn('Source: "..\\发布\\安装载荷\\布置工坊\\_internal\\*"; DestDir: "{app}\\_internal"', files)
        self.assertIn("recursesubdirs createallsubdirs", files)
        self.assertNotIn('Source: "..\\发布\\布置工坊.exe"', files)
        # 更新日志是仓库历史归档，不再每版随安装包同步分发。
        self.assertNotIn("CHANGELOG.md", files)

    def test_uninstaller_command_is_silent_except_progress_and_never_restarts(self):
        exe = self.make_installed()
        command = UN.build_uninstaller_command(exe)
        self.assertEqual(command[0], str(exe.resolve()))
        self.assertIn("/SILENT", command)
        self.assertIn("/SUPPRESSMSGBOXES", command)
        self.assertIn("/NORESTART", command)
        self.assertIn("/CLOSEAPPLICATIONS", command)
        self.assertIn("/FORCECLOSEAPPLICATIONS", command)
        with self.assertRaises(UN.UninstallerError):
            UN.build_uninstaller_command(self.root / "missing.exe")

    def test_launch_uses_hidden_helper_that_waits_for_app_exit_before_uninstalling(self):
        exe = self.make_installed()
        process = mock.Mock(pid=4321)
        with mock.patch.object(UN.subprocess, "Popen", return_value=process) as popen:
            self.assertEqual(UN.launch_uninstaller(exe, wait_pid=9876, delay_ms=700), 4321)
        args, kwargs = popen.call_args
        command_line = args[0]
        self.assertTrue(command_line[0].lower().endswith(r"\windowspowershell\v1.0\powershell.exe"))
        self.assertIn("-NoProfile", command_line)
        self.assertIn("-NonInteractive", command_line)
        self.assertEqual(command_line[-2], "-EncodedCommand")
        script = __import__("base64").b64decode(command_line[-1]).decode("utf-16le")
        self.assertIn("$p=Get-Process -Id 9876 -ErrorAction SilentlyContinue", script)
        self.assertIn("$p.WaitForExit(12000)|Out-Null", script)
        self.assertIn("Start-Sleep -Milliseconds 700", script)
        self.assertIn("Start-Process -FilePath '" + str(exe.resolve()) + "'", script)
        for flag in ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS"):
            self.assertIn("'" + flag + "'", script)
        self.assertEqual(kwargs["cwd"], str(self.root.resolve()))
        self.assertTrue(kwargs["close_fds"])
        self.assertEqual(kwargs["creationflags"], UN.sys.platform == "win32" and
                         (getattr(UN.subprocess, "CREATE_NO_WINDOW", 0) | getattr(UN.subprocess, "CREATE_NEW_PROCESS_GROUP", 0)))
        self.assertEqual(kwargs["stdout"], UN.subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], UN.subprocess.DEVNULL)
        process.wait.assert_not_called()

    def test_delayed_launch_script_escapes_apostrophes_and_defaults_to_current_pid(self):
        folder = self.root / "O'Brien 工坊"
        folder.mkdir()
        exe = folder / "unins000.exe"
        exe.write_bytes(b"uninstaller")
        script = UN.build_delayed_launch_script(exe)
        self.assertIn("Get-Process -Id " + str(__import__("os").getpid()), script)
        self.assertIn("O''Brien 工坊", script)
        self.assertIn("Start-Sleep -Milliseconds 650", script)
        self.assertIn("WaitForExit(12000)", script)


class UninstallerDialogTests(unittest.TestCase):
    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_uninstall_ui_")
        self.root = Path(self._tmp.name)
        self.unins = self.root / "unins000.exe"
        self.unins.write_bytes(b"uninstaller")
        self.dialogs = []

    def tearDown(self):
        for dialog in self.dialogs:
            try:
                dialog.close()
            except RuntimeError:
                pass
        self.pump(0.05)
        self._tmp.cleanup()

    def pump(self, seconds=0.0):
        deadline = time.time() + seconds
        while True:
            self.app.processEvents()
            if time.time() >= deadline:
                break
            time.sleep(0.01)

    def make_dialog(self, **kwargs):
        opts = {"settings": {"show_grid": False, "snap": True, "autosave": True},
                "data_dir": self.root / "用户数据"}
        opts.update(kwargs)
        dialog = DLG.SettingsDialog(**opts)
        self.dialogs.append(dialog)
        return dialog

    def test_installed_build_shows_uninstall_button_and_portable_or_source_hides_it(self):
        dialog = self.make_dialog(uninstaller_finder=lambda: self.unins, uninstaller_launcher=lambda path: 1,
                                  uninstall_confirm=lambda: False)
        dialog.show()
        self.pump()
        self.assertTrue(dialog.uninstall_button.isVisible())
        self.assertTrue(dialog.uninstall_button.isEnabled())
        self.assertEqual(dialog.uninstall_button.text(), "卸载布置工坊")
        self.assertEqual(dialog.uninstall_button.objectName(), "dangerButton")
        self.assertIn("连同用户数据", dialog.uninstall_button.toolTip())
        self.assertIn("一并永久删除", dialog.uninstall_button.toolTip())
        hidden = self.make_dialog(uninstaller_finder=lambda: None, uninstaller_launcher=lambda path: 1)
        hidden.show()
        self.pump()
        self.assertFalse(hidden.uninstall_button.isVisible())

    def test_cancel_confirmation_does_not_save_launch_or_close(self):
        calls = []
        dialog = self.make_dialog(uninstaller_finder=lambda: self.unins,
                                  uninstaller_launcher=lambda path: calls.append(("launch", path)),
                                  uninstall_confirm=lambda: False, quit_callback=lambda: calls.append("quit"))
        dialog.show()
        self.pump()
        dialog.uninstall_button.click()
        self.pump()
        self.assertEqual(calls, [])
        self.assertFalse(dialog._uninstalling)
        self.assertTrue(dialog.isVisible())

    def test_confirmed_uninstall_launches_once_and_quits_without_restart(self):
        calls = []

        class FakeWindow(QWidget):
            def prepare_for_update(self):
                calls.append("prepare")
                return True

            def close(self):
                calls.append("close")
                return super().close()

        parent = FakeWindow()
        dialog = self.make_dialog(parent=parent, uninstaller_finder=lambda: self.unins,
                                  uninstaller_launcher=lambda path: calls.append(("launch", path)), uninstall_confirm=lambda: True,
                                  quit_callback=lambda: calls.append("quit"))
        dialog.show()
        self.pump()
        dialog.uninstall_button.click()
        self.pump()
        self.assertEqual(calls, ["prepare", ("launch", self.unins), "close", "quit"])
        self.assertTrue(dialog._uninstalling)
        self.assertIn("程序与用户数据将一并彻底删除", dialog.update_status.text())

    def test_failed_prepare_or_launch_keeps_app_open_and_reports_reason(self):
        calls = []

        class FakeWindow(QWidget):
            prepared = False

            def prepare_for_update(self):
                calls.append("prepare")
                return self.prepared

            def close(self):
                calls.append("close")
                return super().close()

        parent = FakeWindow()
        dialog = self.make_dialog(parent=parent, uninstaller_finder=lambda: self.unins,
                                  uninstaller_launcher=lambda path: calls.append("launch"), uninstall_confirm=lambda: True,
                                  quit_callback=lambda: calls.append("quit"))
        with mock.patch.object(DLG.QMessageBox, "warning") as warning:
            dialog.show()
            self.pump()
            dialog.uninstall_button.click()
            self.pump()
            warning.assert_called_once()
            self.assertIn("已取消卸载", warning.call_args.args[2])
        self.assertEqual(calls, ["prepare"])
        self.assertFalse(dialog._uninstalling)
        parent.prepared = True

        def broken(path):
            raise UN.UninstallerError("无法启动卸载程序：模拟失败")
        dialog._uninstaller_launcher = broken
        with mock.patch.object(DLG.QMessageBox, "warning") as warning:
            dialog.uninstall_button.click()
            self.pump()
            warning.assert_called_once()
            self.assertIn("模拟失败", warning.call_args.args[2])
        self.assertEqual(calls, ["prepare", "prepare"])
        self.assertFalse(dialog._uninstalling)


if __name__ == "__main__":
    unittest.main()
