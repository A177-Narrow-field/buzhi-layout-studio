# -*- coding: utf-8 -*-
"""v1.6.5 更新器可靠性：真实占用/拒绝访问时重试、重用已校验包、可操作报错。"""
from __future__ import annotations

import errno
import hashlib
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from qt_test_utils import get_app

from app import dialogs as DLG
from app import updater as U
from test_update import FakeResponse, release_payload


DATA = b"fake-update-exe" * 25000


class ReliablePublishTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_update_publish_")
        self.tmp = Path(self._tmp.name)
        self.folder = self.tmp / "用户数据" / "更新"
        self.release = U.check_for_updates("1.5.0", fetcher=lambda: release_payload(payload=DATA))
        self.final = U.update_file_path(self.release, self.folder)

    def tearDown(self):
        self._tmp.cleanup()

    def parts(self):
        return list(self.folder.glob("*.part"))

    def test_transient_access_denied_on_replace_retries_then_succeeds_and_removes_part(self):
        real_replace = os.replace
        calls, sleeps = [], []

        def flaky_replace(source, target):
            calls.append((Path(source), Path(target)))
            if len(calls) <= 3:
                raise PermissionError(errno.EACCES, "模拟安全扫描短暂占用", str(source), 5, str(target))
            return real_replace(source, target)

        with mock.patch.object(U, "_REPLACE_RETRY_DELAYS", (0.01, 0.02, 0.03, 0.04)), \
                mock.patch.object(U.os, "replace", side_effect=flaky_replace), \
                mock.patch.object(U, "time") as fake_time:
            fake_time.sleep.side_effect = sleeps.append
            path = U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA))
        self.assertEqual(path, self.final)
        self.assertEqual(path.read_bytes(), DATA)
        self.assertEqual(len(calls), 4)
        self.assertEqual(sleeps, [0.01, 0.02, 0.03])
        self.assertTrue(all(source.suffix == ".part" and target == self.final for source, target in calls))
        self.assertEqual(self.parts(), [])
        self.assertFalse((self.folder / U.UPDATE_LOG_NAME).exists())

    def test_exhausted_lock_reports_actionable_error_keeps_evidence_log_and_cleans_part(self):
        raw_error = PermissionError(errno.EACCES, "拒绝访问", str(self.final) + ".part", 5, str(self.final))
        with mock.patch.object(U, "_REPLACE_RETRY_DELAYS", (0.01, 0.02)), \
                mock.patch.object(U.os, "replace", side_effect=raw_error) as replace, \
                mock.patch.object(U.time, "sleep") as sleep:
            with self.assertRaises(U.UpdateError) as caught:
                U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA))
        message = str(caught.exception)
        self.assertIn("更新包已下载并通过 SHA-256 校验", message)
        self.assertIn("自动重试", message)
        self.assertIn("立即更新", message)
        self.assertIn("不要删除用户数据", message)
        self.assertIn("WinError 5", message)
        self.assertEqual(replace.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertFalse(self.final.exists())
        self.assertEqual(self.parts(), [])
        log = self.folder / U.UPDATE_LOG_NAME
        self.assertTrue(log.exists())
        text = log.read_text(encoding="utf-8")
        self.assertIn("保存更新包失败", text)
        self.assertIn("已重试2次", text)
        self.assertIn("WinError 5", text)

    def test_non_transient_disk_error_is_not_retried_or_mistaken_for_file_lock(self):
        full = OSError(errno.ENOSPC, "模拟磁盘已满", str(self.final))
        with mock.patch.object(U.os, "replace", side_effect=full) as replace, \
                mock.patch.object(U.time, "sleep") as sleep:
            with self.assertRaises(U.UpdateError) as caught:
                U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA))
        self.assertEqual(replace.call_count, 1)
        self.assertFalse(sleep.called)
        self.assertIn("下载更新失败", str(caught.exception))
        self.assertNotIn("立即更新", str(caught.exception))
        self.assertFalse(self.final.exists())
        self.assertEqual(self.parts(), [])

    def test_valid_already_downloaded_final_is_reused_without_network_or_rewrite(self):
        self.folder.mkdir(parents=True)
        self.final.write_bytes(DATA)
        before = self.final.stat().st_mtime_ns
        seen = []

        def forbidden_opener(*args, **kwargs):
            raise AssertionError("已下载且校验相同，不应重新联网下载")

        with mock.patch.object(U.os, "replace") as replace:
            path = U.download_update(self.release, self.folder, progress=lambda a, b: seen.append((a, b)), opener=forbidden_opener)
        self.assertEqual(path, self.final)
        self.assertEqual(self.final.read_bytes(), DATA)
        self.assertEqual(self.final.stat().st_mtime_ns, before)
        self.assertEqual(seen[-1], (len(DATA), len(DATA)))
        self.assertFalse(replace.called)
        self.assertEqual(self.parts(), [])

    def test_invalid_existing_final_is_replaced_with_verified_bytes(self):
        self.folder.mkdir(parents=True)
        self.final.write_bytes(b"truncated-old-file")
        path = U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA))
        self.assertEqual(path.read_bytes(), DATA)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), self.release["asset"]["digest"].split(":", 1)[1])
        self.assertEqual(self.parts(), [])

    def test_cancel_while_waiting_for_file_lock_stops_retries_and_removes_part(self):
        cancelled = threading.Event()

        def cancel_during_wait(_delay):
            cancelled.set()

        denied = PermissionError(errno.EACCES, "模拟占用", str(self.final), 5, str(self.final))
        with mock.patch.object(U, "_REPLACE_RETRY_DELAYS", (1.0, 1.0, 1.0)), \
                mock.patch.object(U.os, "replace", side_effect=denied) as replace, \
                mock.patch.object(U.time, "sleep", side_effect=cancel_during_wait) as sleep:
            with self.assertRaises(U.UpdateCancelled):
                U.download_update(self.release, self.folder, cancel=cancelled, opener=lambda *a, **k: FakeResponse(DATA))
        self.assertEqual(replace.call_count, 1)
        self.assertEqual(sleep.call_count, 1)
        self.assertFalse(self.final.exists())
        self.assertEqual(self.parts(), [])

    def test_cleanup_can_keep_current_verified_installer_while_removing_other_leftovers(self):
        self.folder.mkdir(parents=True)
        self.final.write_bytes(DATA)
        (self.folder / "old-installer.exe").write_bytes(b"old version")
        (self.folder / "old-installer.exe.part").write_bytes(b"partial")
        (self.folder / U.UPDATE_LOG_NAME).write_text("保留日志", encoding="utf-8")
        (self.folder / "nested").mkdir()
        (self.folder / "nested" / "x").write_text("x", encoding="utf-8")
        leftover = U.cleanup_update_files(self.tmp / "用户数据", keep=self.final)
        self.assertEqual(leftover, [])
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), sorted([self.final.name, U.UPDATE_LOG_NAME]))
        self.assertEqual(self.final.read_bytes(), DATA)
        # 不传 keep 的旧调用/启动清理还应保持原来的清缓存语义。
        self.assertEqual(U.cleanup_update_files(self.tmp / "用户数据"), [])
        self.assertEqual([p.name for p in self.folder.iterdir()], [U.UPDATE_LOG_NAME])

    @unittest.skipUnless(sys.platform == "win32", "真实 Windows 共享占用回归只在 Windows 运行")
    def test_real_windows_lock_on_new_part_is_retried_without_monkeypatching_replace(self):
        held = {}
        timer = []

        def on_progress(received, total):
            if received >= total and "source" not in held:
                part = next(self.folder.glob("*.part"))
                # 普通 Python 打开文件不带 FILE_SHARE_DELETE：系统会真实拒绝改名/删除。
                held["source"] = open(part, "rb")
                t = threading.Timer(0.24, held["source"].close)
                t.daemon = True
                timer.append(t)
                t.start()

        real_replace = os.replace
        with mock.patch.object(U.os, "replace", wraps=real_replace, side_effect=real_replace) as replace:
            try:
                path = U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA), progress=on_progress)
            finally:
                for t in timer:
                    t.cancel()
                if "source" in held and not held["source"].closed:
                    held["source"].close()
        self.assertEqual(path.read_bytes(), DATA)
        self.assertGreaterEqual(replace.call_count, 2, "第一次发布应被真实句柄拒绝，然后重试成功")
        self.assertEqual(self.parts(), [])
        self.assertFalse((self.folder / U.UPDATE_LOG_NAME).exists())

    @unittest.skipUnless(sys.platform == "win32", "真实 Windows 共享占用回归只在 Windows 运行")
    def test_real_windows_lock_on_existing_final_is_replaced_after_holder_releases(self):
        self.folder.mkdir(parents=True)
        self.final.write_bytes(b"old invalid file")
        holder = open(self.final, "rb")
        timer = threading.Timer(0.24, holder.close)
        timer.daemon = True
        real_replace = os.replace
        timer.start()
        try:
            with mock.patch.object(U.os, "replace", wraps=real_replace, side_effect=real_replace) as replace:
                path = U.download_update(self.release, self.folder, opener=lambda *a, **k: FakeResponse(DATA))
        finally:
            timer.cancel()
            if not holder.closed:
                holder.close()
        self.assertEqual(path.read_bytes(), DATA)
        self.assertGreaterEqual(replace.call_count, 2, "旧目标被真实句柄占用时应重试而非立即失败")
        self.assertEqual(self.parts(), [])


class RetryDialogV165Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = get_app()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="buzhi_test_update_retry_ui_")
        self.tmp = Path(self._tmp.name)
        self.dialog = None

    def tearDown(self):
        if self.dialog is not None:
            self.dialog.close()
            self.app.processEvents()
        self._tmp.cleanup()

    def wait_until(self, predicate, timeout=4.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return bool(predicate())

    def test_settings_retry_keeps_verified_final_for_downloader_and_installs_it(self):
        data_dir = self.tmp / "用户数据"
        managed = data_dir / U.UPDATE_DIR_NAME
        managed.mkdir(parents=True)
        release = U.inspect_release(release_payload(payload=DATA), "1.5.0")
        verified = U.update_file_path(release, managed)
        verified.write_bytes(DATA)
        (managed / "old-installer.exe").write_bytes(b"old")
        (managed / U.UPDATE_LOG_NAME).write_text("keep", encoding="utf-8")
        called = []
        quit_calls = []

        def downloader(rel, dest_dir, progress=None, cancel=None):
            # 关键回归：开始更新前的清理不能再把已经校验好的当前版本删掉。
            self.assertTrue(verified.is_file())
            self.assertEqual(verified.read_bytes(), DATA)
            self.assertFalse((managed / "old-installer.exe").exists())
            self.assertTrue((managed / U.UPDATE_LOG_NAME).exists())
            called.append(("download", Path(dest_dir)))
            progress(len(DATA), len(DATA))
            return U.download_update(rel, dest_dir, opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("应复用已校验成品，不应联网")))

        def installer(path):
            self.assertEqual(Path(path), verified)
            called.append(("install", Path(path).read_bytes()))
            return 123

        self.dialog = DLG.SettingsDialog(settings={"show_grid": True, "snap": True, "autosave": True}, data_dir=data_dir,
                                         checker=lambda: release, downloader=downloader, installer=installer,
                                         can_self_update=True, quit_callback=lambda: quit_calls.append(1))
        self.dialog.show()
        self.dialog.check_update_button.click()
        self.assertTrue(self.wait_until(lambda: self.dialog.install_update_button.isVisible()))
        self.dialog.install_update_button.click()
        self.assertTrue(self.wait_until(lambda: bool(quit_calls)))
        self.assertEqual(called, [("download", managed.resolve()), ("install", DATA)])
        self.assertTrue(self.dialog._restarting)
        self.assertFalse(self.dialog._downloading)
        self.assertIn("直接安装更新", self.dialog.update_status.text())


if __name__ == "__main__":
    unittest.main()
