# -*- coding: utf-8 -*-
"""布置工坊 · 入口（纯原生 Qt 桌面程序，无浏览器 / WebView / 本地网页服务）。"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.version import APP_NAME, APP_VERSION  # noqa: E402
from app.storage import Storage, resource_path, write_error_log  # noqa: E402


def main() -> int:
    # 下载后的新版 EXE 用同一程序当无界面更新助手：等旧进程退出→替换旧 EXE→重新启动。
    if len(sys.argv) > 1 and sys.argv[1] == "--apply-update":
        from app.updater import apply_update_helper_cli
        return apply_update_helper_cli(sys.argv)

    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Cuihom.BuZhiGongFang." + APP_VERSION)
        except Exception:
            pass

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    from app.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("Cuihom")
    storage = None
    try:
        storage = Storage()
        # 只清用户数据/更新里的旧下载，保留排错日志；绝不动工程/备份/导出。
        try:
            from app.updater import cleanup_update_files
            cleanup_update_files(storage.data_dir, attempts=4, delay=0.25)
        except Exception:
            pass
        # 源码运行时资源在项目目录；打包后 resource_path 指向 PyInstaller 的 _MEIPASS。
        apply_theme(app, str(resource_path("资源", "app_icon.ico")))
        from app.main_window import MainWindow
        window = MainWindow(storage)
        window.show()
        return app.exec()
    except Exception as exc:
        write_error_log(storage, "启动失败", traceback.format_exc())
        try:
            QMessageBox.critical(None, APP_NAME + " 启动失败",
                                 f"程序无法启动：{exc}\n\n详细信息已写入「用户数据/启动日志.txt」。")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
