# -*- coding: utf-8 -*-
"""v1.5.0 GitHub 更新：版本比较、校验下载、原子替换、设置内检查更新界面。"""
from __future__ import annotations

import hashlib
import io
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from qt_test_utils import get_app

from app import dialogs as DLG
from app import model as M
from app import updater as U
from app.main_window import MainWindow
from app.storage import Storage
from app.version import APP_VERSION


GOOD_URL = "https://github.com/A177-Narrow-field/buzhi-layout-studio/releases/download/v1.6.0/Buzhi-Layout-Studio-Setup.exe"


def release_payload(tag="v1.6.0", asset_name=U.ASSET_NAME, payload=b"fake-update-exe" * 25000):
    return {
        "tag_name": tag,
        "name": "test release",
        "body": "## 新版\n- 修复问题\n- 增加功能",
        "html_url": f"https://github.com/A177-Narrow-field/buzhi-layout-studio/releases/tag/{tag}",
        "published_at": "2026-12-22T12:00:00Z",
        "assets": [{
            "name": asset_name,
            "browser_download_url": GOOD_URL,
            "size": len(payload),
            "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
        }],
    }


class FakeResponse:
    def __init__(self, payload: bytes, reported_size: int | None = None):
        self.stream = io.BytesIO(payload)
        self.headers = {"Content-Length": str(len(payload) if reported_size is None else reported_size)}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()
        return False

    def read(self, amount=-1):
        return self.stream.read(amount)


class UpdaterCoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_update_core_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_version_compare_handles_v_prefix_and_multi_digits(self):
        self.assertGreater(U.compare_versions("v1.10.0", "1.9.9"), 0)
        self.assertEqual(U.compare_versions("v1.5.0", "1.5"), 0)
        self.assertLess(U.compare_versions("1.4.9", "1.5.0"), 0)
        self.assertTrue(U.is_newer_version("v2.0.0", "1.5.0"))
        self.assertFalse(U.is_newer_version("1.5.0", "1.5.0"))
        self.assertEqual(U.version_tuple("v1.5.0-beta"), (1, 5, 0, 0))

    def test_inspect_release_finds_exact_exe_and_update_availability(self):
        result = U.check_for_updates("1.5.0", fetcher=lambda: release_payload())
        self.assertTrue(result["ok"])
        self.assertTrue(result["has_update"])
        self.assertEqual(result["latest"], "1.6.0")
        self.assertEqual(result["asset"]["name"], U.ASSET_NAME)
        self.assertTrue(result["asset"]["digest"].startswith("sha256:"))
        self.assertIn("新版", result["notes"])
        same = U.inspect_release(release_payload(tag="v1.5.0"), "1.5.0")
        self.assertFalse(same["has_update"])
        missing = U.inspect_release(release_payload(asset_name="other.zip"), "1.5.0")
        self.assertTrue(missing["has_update"])
        self.assertEqual(missing["asset"], {})
        self.assertFalse(U.inspect_release({}, "1.5.0")["ok"])

    def test_check_failures_return_friendly_error_not_exception(self):
        def offline():
            raise U.UpdateError("连不上 GitHub：模拟断网")
        result = U.check_for_updates("1.5.0", fetcher=offline)
        self.assertFalse(result["ok"])
        self.assertIn("模拟断网", result["error"])
        broken = U.check_for_updates("1.5.0", fetcher=lambda: (_ for _ in ()).throw(ValueError("坏数据")))
        self.assertFalse(broken["ok"])
        self.assertIn("坏数据", broken["error"])

    def test_download_verifies_hash_size_reports_progress_and_leaves_no_part(self):
        payload = release_payload()["assets"][0]
        data = b"fake-update-exe" * 25000
        release = U.check_for_updates("1.5.0", fetcher=lambda: release_payload(payload=data))
        seen, requests = [], []

        def opener(request, timeout=0):
            requests.append(request)
            return FakeResponse(data)

        path = U.download_update(release, self.tmp / "更新", progress=lambda a, b: seen.append((a, b)), opener=opener)
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(path.name, "Buzhi-Layout-Studio-Setup-v1.6.0.exe")
        self.assertEqual(seen[-1], (len(data), len(data)))
        self.assertFalse(path.with_name(path.name + ".part").exists())
        self.assertEqual(requests[0].full_url, GOOD_URL)
        self.assertIn("Buzhi-Layout-Studio", requests[0].headers.get("User-agent", ""))

    def test_download_rejects_bad_hash_and_bad_size_without_final_file(self):
        data = b"fake-update-exe" * 25000
        release = U.check_for_updates("1.5.0", fetcher=lambda: release_payload(payload=data))
        bad = dict(release, asset=dict(release["asset"], digest="sha256:" + "0" * 64))
        with self.assertRaisesRegex(U.UpdateError, "SHA-256"):
            U.download_update(bad, self.tmp / "badhash", opener=lambda *a, **k: FakeResponse(data))
        self.assertEqual(list((self.tmp / "badhash").iterdir()), [])
        too_small = dict(release, asset=dict(release["asset"], size=len(data) + 10,
                                             digest="sha256:" + hashlib.sha256(data).hexdigest()))
        with self.assertRaises(U.UpdateError):
            U.download_update(too_small, self.tmp / "badsize", opener=lambda *a, **k: FakeResponse(data))
        self.assertEqual(list((self.tmp / "badsize").iterdir()), [])
        no_digest = dict(release, asset=dict(release["asset"], digest=""))
        with self.assertRaisesRegex(U.UpdateError, "校验值"):
            U.download_update(no_digest, self.tmp / "nodigest", opener=lambda *a, **k: FakeResponse(data))
        untrusted = dict(release, asset=dict(release["asset"], url="http://evil.example/update.exe"))
        with self.assertRaisesRegex(U.UpdateError, "受信任"):
            U.download_update(untrusted, self.tmp / "badurl", opener=lambda *a, **k: FakeResponse(data))

    def test_download_cancel_removes_partial_part(self):
        data = b"fake-update-exe" * 25000
        release = U.check_for_updates("1.5.0", fetcher=lambda: release_payload(payload=data))
        event = threading.Event()
        with self.assertRaises(U.UpdateCancelled):
            U.download_update(release, self.tmp / "cancel", cancel=event,
                              progress=lambda received, total: event.set(),
                              opener=lambda *a, **k: FakeResponse(data))
        self.assertEqual(list((self.tmp / "cancel").iterdir()), [])

    def test_cleanup_only_removes_downloads_and_keeps_error_log(self):
        folder = self.tmp / "用户数据" / "更新"
        folder.mkdir(parents=True)
        (folder / "old.exe").write_bytes(b"old")
        (folder / "new.exe.part").write_bytes(b"part")
        (folder / U.UPDATE_LOG_NAME).write_text("保留", encoding="utf-8")
        (folder / "nested").mkdir()
        (folder / "nested" / "x").write_text("x", encoding="utf-8")
        self.assertEqual(U.cleanup_update_files(self.tmp / "用户数据"), [])
        self.assertEqual([p.name for p in folder.iterdir()], [U.UPDATE_LOG_NAME])
        self.assertEqual((folder / U.UPDATE_LOG_NAME).read_text(encoding="utf-8"), "保留")

    def test_apply_update_replaces_target_atomically_and_relaunches(self):
        source, target = self.tmp / "new.exe", self.tmp / "布置工坊.exe"
        source.write_bytes(b"NEW-BINARY")
        target.write_bytes(b"OLD-BINARY")
        with mock.patch.object(U, "_spawn_detached") as spawn:
            ok = U.apply_update(source, target, 0, wait_old=False, launch=True)
        self.assertTrue(ok)
        self.assertEqual(target.read_bytes(), b"NEW-BINARY")
        self.assertFalse(target.with_name(target.name + ".update-new").exists())
        spawn.assert_called_once_with([str(target.resolve())], str(target.parent.resolve()))

    def test_apply_update_failure_preserves_old_and_writes_log_without_relaunch(self):
        target = self.tmp / "布置工坊.exe"
        target.write_bytes(b"OLD-BINARY")
        with mock.patch.object(U, "_spawn_detached") as spawn:
            ok = U.apply_update(self.tmp / "missing.exe", target, 0, wait_old=False, launch=True,
                                log_dir=self.tmp / "用户数据")
        self.assertFalse(ok)
        self.assertEqual(target.read_bytes(), b"OLD-BINARY")
        self.assertFalse(spawn.called)
        log = self.tmp / "用户数据" / "更新" / U.UPDATE_LOG_NAME
        self.assertTrue(log.exists())
        self.assertIn("自动替换失败", log.read_text(encoding="utf-8"))

    def test_helper_cli_parses_downloaded_source_and_target(self):
        target = self.tmp / "布置工坊.exe"
        with mock.patch.object(U, "apply_update", return_value=True) as apply:
            code = U.apply_update_helper_cli(["新版.exe", U.APPLY_UPDATE_FLAG, "4321", str(target), "新版.exe"])
        self.assertEqual(code, 0)
        self.assertEqual(apply.call_args.args[1], target)
        self.assertEqual(apply.call_args.args[2], 4321)
        self.assertEqual(U.apply_update_helper_cli(["x.exe"]), 2)

    def test_launch_helper_refuses_source_mode_instead_of_replacing_python(self):
        with self.assertRaisesRegex(U.UpdateError, "源码运行"):
            U.launch_update_helper(self.tmp / "new.exe", self.tmp / "old.exe", 1)

    def test_installer_launch_is_fully_silent_in_place_for_portable_and_installed(self):
        installer = self.tmp / "下载 目录" / "Buzhi-Layout-Studio-Setup.exe"
        installer.parent.mkdir()
        installer.write_bytes(b"INNO-SETUP")
        program = self.tmp / "已安装 目录" / "布置工坊.exe"
        program.parent.mkdir()
        program.write_bytes(b"APP")
        with mock.patch.object(U, "can_self_update", return_value=True), \
                mock.patch.object(U, "_spawn_detached") as spawn:
            expected = [str(installer.resolve()), "/VERYSILENT", "/NORESTART",
                        "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS", "/DIR=" + str(program.parent.resolve())]
            # 便携版也直接静默装回当前文件目录，不弹向导、不问保存位置。
            U.launch_update_installer(installer, target_exe=program)
            spawn.assert_called_once_with(expected, str(installer.parent.resolve()))
            spawn.reset_mock()
            # Inno 安装出来的程序：同样原位静默升级，保留 uninstall 数据库、工程与设置。
            (program.parent / "unins000.dat").write_bytes(b"Inno uninstall database")
            U.launch_update_installer(installer, target_exe=program)
            spawn.assert_called_once_with(expected, str(installer.parent.resolve()))
        self.assertEqual(U.build_installer_command(installer), [str(installer.resolve())])
        explicit = U.build_installer_command(installer, self.tmp / "指定文件夹")
        self.assertIn("/DIR=" + str((self.tmp / "指定文件夹").resolve()), explicit)
        self.assertIn("/VERYSILENT", explicit)
        self.assertNotIn("/SILENT", explicit)


class UpdateDialogTests(unittest.TestCase):
    def setUp(self):
        self.app = get_app()
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_update_ui_")
        self.tmp = Path(self._tmp.name)
        self.dialogs = []
        self.keepalive = []

    def tearDown(self):
        for dialog in self.dialogs:
            try:
                dialog.close()
            except RuntimeError:
                pass  # 父窗口随测试结束销毁时 Qt 已自动删除模态子窗口
        self.pump()
        self._tmp.cleanup()

    def pump(self, seconds=0.0):
        deadline = time.time() + seconds
        while True:
            self.app.processEvents()
            if time.time() >= deadline:
                break
            time.sleep(0.01)

    def wait_until(self, predicate, timeout=4.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return bool(predicate())

    def make_dialog(self, **kwargs):
        opts = {"settings": {"show_grid": True, "snap": True, "autosave": True}, "data_dir": self.tmp / "用户数据"}
        opts.update(kwargs)
        dialog = DLG.SettingsDialog(**opts)
        self.dialogs.append(dialog)
        return dialog

    def found_result(self):
        return U.inspect_release(release_payload(), "1.5.0")

    def test_settings_has_check_button_and_initially_has_no_network_side_effects(self):
        called = []
        dialog = self.make_dialog(checker=lambda: called.append(1))
        dialog.show()
        self.pump()
        self.assertEqual(dialog.check_update_button.text(), "检查版本更新")
        self.assertFalse(dialog.install_update_button.isVisible())
        self.assertIn(APP_VERSION, dialog.update_status.text())
        self.assertEqual(called, [])
        self.assertEqual(dialog.values(), {"show_grid": True, "snap": True, "autosave": True})

    def test_check_found_newer_shows_version_notes_and_install_button(self):
        dialog = self.make_dialog(checker=self.found_result, can_self_update=True)
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: dialog.check_update_button.text() == "重新检查"))
        self.assertIn("发现新版本 v1.6.0", dialog.update_status.text())
        self.assertTrue(dialog.install_update_button.isVisible())
        self.assertTrue(dialog.install_update_button.isEnabled())
        self.assertEqual(dialog.install_update_button.text(), "立即更新")
        self.assertTrue(dialog.update_notes.isVisible())
        self.assertIn("修复问题", dialog.update_notes.text())
        self.assertTrue(dialog.open_release_button.isVisible())

    def test_check_up_to_date_reports_latest_and_keeps_install_hidden(self):
        result = U.inspect_release(release_payload(tag="v1.5.0"), "1.5.0")
        dialog = self.make_dialog(checker=lambda: result, can_self_update=True)
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: "已是最新版本" in dialog.update_status.text()))
        self.assertIn("v1.5.0", dialog.update_status.text())
        self.assertFalse(dialog.install_update_button.isVisible())
        self.assertEqual(dialog.check_update_button.text(), "重新检查")

    def test_check_reports_when_current_version_is_newer_than_latest_release(self):
        # 当前版可能比线上最新正式 Release 更新（如尚未发布/本地更新）；不能误称“已是最新版本”。
        result = U.inspect_release(release_payload(tag="v1.9.3"), "1.10.0")
        self.assertFalse(result["has_update"])
        dialog = self.make_dialog(checker=lambda: result, can_self_update=True)
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: "线上最新正式版 v1.9.3" in dialog.update_status.text()))
        status = dialog.update_status.text()
        self.assertIn("低于当前 v1.10.0", status)
        self.assertIn("当前版本更新，无需更新", status)
        self.assertNotIn("已是最新版本", status)
        self.assertFalse(dialog.install_update_button.isVisible())
        self.assertEqual(dialog.check_update_button.text(), "重新检查")

    def test_check_offline_error_is_gold_not_fatal_and_allows_retry(self):
        dialog = self.make_dialog(checker=lambda: {"ok": False, "current": APP_VERSION, "error": "连不上 GitHub：模拟断网"})
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: "检查失败" in dialog.update_status.text()))
        self.assertIn("模拟断网", dialog.update_status.text())
        self.assertTrue(dialog.check_update_button.isEnabled())
        self.assertFalse(dialog.install_update_button.isVisible())

    def test_check_failure_exception_from_injected_checker_is_shown(self):
        def broken():
            raise RuntimeError("模拟接口异常")
        dialog = self.make_dialog(checker=broken)
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: "模拟接口异常" in dialog.update_status.text()))
        self.assertTrue(dialog.check_update_button.isEnabled())

    def test_source_mode_offers_release_page_instead_of_self_replace(self):
        dialog = self.make_dialog(checker=self.found_result, can_self_update=False)
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: dialog.install_update_button.isVisible()))
        self.assertIn("打开发布页", dialog.install_update_button.text())
        called = []
        dialog._downloader = lambda *a, **k: called.append(1)
        dialog.install_update_button.click()
        self.pump(0.05)
        # 源码模式只打开浏览器，不启动下载/替换；测试环境不真正打开外部页面。
        self.assertEqual(called, [])

    def test_one_click_update_downloads_to_managed_cache_and_installs_without_any_picker(self):
        calls = []
        quit_calls = []
        managed = (self.tmp / "用户数据" / U.UPDATE_DIR_NAME).resolve()
        managed.mkdir(parents=True)
        (managed / "old-installer.exe").write_bytes(b"old")
        (managed / U.UPDATE_LOG_NAME).write_text("keep", encoding="utf-8")

        def fake_download(release, dest_dir, progress=None, cancel=None):
            self.assertEqual(Path(dest_dir), managed)
            self.assertFalse((managed / "old-installer.exe").exists())
            self.assertTrue((managed / U.UPDATE_LOG_NAME).exists())
            calls.append(Path(dest_dir))
            path = Path(dest_dir) / "new-version.exe"
            path.write_bytes(b"verified-new-exe")
            progress(40, 100)
            progress(100, 100)
            return path

        def fake_installer(path):
            calls.append(("installed", Path(path).read_bytes(), Path(path).exists()))
            return 123

        dialog = self.make_dialog(checker=self.found_result, downloader=fake_download, installer=fake_installer,
                                  can_self_update=True, quit_callback=lambda: quit_calls.append(1))
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: dialog.install_update_button.isVisible()))
        self.assertEqual(dialog.install_update_button.text(), "立即更新")
        self.assertIn("无需选择保存位置", dialog.update_status.text())
        with mock.patch.object(DLG.QFileDialog, "getExistingDirectory", return_value=str(self.tmp)) as picker:
            dialog.install_update_button.click()
            self.assertTrue(self.wait_until(lambda: bool(quit_calls)))
        self.assertEqual(picker.call_count, 0)
        self.assertEqual(calls, [managed, ("installed", b"verified-new-exe", True)])
        self.assertEqual(quit_calls, [1])
        self.assertTrue(dialog._restarting)
        self.assertIn("直接安装更新", dialog.update_status.text())
        self.assertIn("重启到新版", dialog.update_status.text())
        self.assertFalse(dialog._downloading)
        self.assertEqual(dialog.values(), {"show_grid": True, "snap": True, "autosave": True})

    def test_download_failure_restores_buttons_and_keeps_old_app_running(self):
        quit_calls = []

        def fake_download(release, dest_dir, progress=None, cancel=None):
            progress(10, 100)
            raise U.UpdateError("模拟校验失败")

        dialog = self.make_dialog(checker=self.found_result, downloader=fake_download,
                                  installer=lambda p: self.fail("不应启动安装"),
                                  can_self_update=True, quit_callback=lambda: quit_calls.append(1))
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: dialog.install_update_button.isVisible()))
        with mock.patch.object(DLG.QFileDialog, "getExistingDirectory", return_value=str(self.tmp)) as picker:
            dialog.install_update_button.click()
            self.assertTrue(self.wait_until(lambda: "更新失败" in dialog.update_status.text()))
        self.assertEqual(picker.call_count, 0)
        self.assertIn("模拟校验失败", dialog.update_status.text())
        self.assertTrue(dialog.check_update_button.isEnabled())
        self.assertTrue(dialog.install_update_button.isEnabled())
        self.assertFalse(dialog.update_progress.isVisible())
        self.assertEqual(quit_calls, [])

    def test_installer_refuses_when_parent_cannot_save_unsaved_work(self):
        calls = []

        class Parent(DLG.QWidget):
            def prepare_for_update(self):
                return False

        parent = Parent()
        self.keepalive.append(parent)
        dialog = self.make_dialog(parent=parent, checker=self.found_result,
                                  downloader=lambda release, dest_dir, progress=None, cancel=None: Path(self.tmp / "fake.exe"),
                                  installer=lambda p: calls.append(p), can_self_update=True,
                                  quit_callback=lambda: calls.append("quit"))
        dialog.show()
        dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: dialog.install_update_button.isVisible()))
        with mock.patch.object(DLG.QFileDialog, "getExistingDirectory", return_value=str(self.tmp)) as picker:
            dialog.install_update_button.click()
            self.assertTrue(self.wait_until(lambda: "已取消安装更新" in dialog.update_status.text()))
        self.assertEqual(picker.call_count, 0)
        self.assertEqual(calls, [])
        self.assertTrue(dialog.install_update_button.isEnabled())
        parent.close()

    def test_real_main_window_startup_clears_leftover_auto_update_cache(self):
        storage = Storage(str(self.tmp / "缓存清理用户数据"))
        cache = storage.data_dir / U.UPDATE_DIR_NAME
        cache.mkdir(parents=True)
        (cache / "Buzhi-Layout-Studio-Setup-v1.6.1.exe").write_bytes(b"old-download")
        (cache / "old.exe.part").write_bytes(b"partial")
        (cache / U.UPDATE_LOG_NAME).write_text("排错日志保留", encoding="utf-8")
        win = MainWindow(storage)
        win.show()
        try:
            self.pump()
            self.assertEqual(sorted(p.name for p in cache.iterdir()), [U.UPDATE_LOG_NAME])
            self.assertEqual((cache / U.UPDATE_LOG_NAME).read_text(encoding="utf-8"), "排错日志保留")
        finally:
            win.close()
            self.pump()

    def test_real_main_window_saves_unlinked_draft_before_update_restart(self):
        storage = Storage(str(self.tmp / "真实用户数据"))
        win = MainWindow(storage)
        win.show()
        self.pump()
        win._replace_document(M.create_blank_document("更新前草稿"), project_id=None, dirty=False, save_status="new")
        win.store.mutate(lambda doc: doc["meta"].__setitem__("name", "更新前未入库草稿"), "模拟未保存编辑", reason="property")
        self.assertTrue(win.store.dirty)
        self.assertTrue(win.prepare_for_update())
        self.assertTrue(storage.draft_path.exists())
        draft = storage.load_draft()
        self.assertEqual(draft["meta"]["name"], "更新前未入库草稿")
        win.close()
        self.pump()


if __name__ == "__main__":
    unittest.main(verbosity=2)
