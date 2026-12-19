# -*- coding: utf-8 -*-
"""用真实 Windows Qt 平台重新生成 README / 文档用的界面截图。

运行（需要可用的桌面会话，不是 offscreen）：
    python 工具/生成展示截图.py

只读取示例文件、使用临时数据目录；不会改动真实用户数据。
输出到 ../UI界面编辑器规则或文档/应用截图/。
"""
from __future__ import annotations

import copy
import os
import random
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.pop("QT_QPA_PLATFORM", None)  # 必须真实 Windows 平台才能得到正确字体 / 阴影 / 窗口边框
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")


def capture_native_dialog(widget, target: Path):
    """抓取顶层窗口的完整原生表面，包含 Windows 标题栏和它唯一的系统关闭叉。

    widget.grab() 只抓客户区，会把标题栏的叉裁掉，无法用截图核对“是不是两个叉”。
    PrintWindow(..., PW_RENDERFULLCONTENT=2) 保留真实标题栏；失败则退回客户区抓取。
    """
    from PySide6.QtGui import QImage
    hwnd = int(widget.winId())
    w = h = 0
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise OSError("GetWindowRect failed")
        w, h = rect.right - rect.left, rect.bottom - rect.top
        hdc = user32.GetWindowDC(hwnd)
        memdc = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
        old = gdi32.SelectObject(memdc, bmp)
        try:
            ok = user32.PrintWindow(hwnd, memdc, 2)

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                            ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                            ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

            header = BITMAPINFOHEADER()
            header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            header.biWidth, header.biHeight, header.biPlanes, header.biBitCount = w, -h, 1, 32
            buffer = ctypes.create_string_buffer(w * h * 4)
            lines = gdi32.GetDIBits(memdc, bmp, 0, h, buffer, ctypes.byref(header), 0)
            if ok and lines == h:
                image = QImage(bytes(buffer), w, h, w * 4, QImage.Format.Format_RGB32).copy()
                if image.save(str(target), "PNG"):
                    return image
        finally:
            gdi32.SelectObject(memdc, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(memdc)
            user32.ReleaseDC(hwnd, hdc)
    except Exception as exc:
        print("native surface capture fallback", widget.windowTitle(), w, h, type(exc).__name__)
    image = widget.grab()
    image.save(str(target), "PNG")
    return image


def main() -> int:
    from PySide6.QtWidgets import QApplication, QPushButton
    from app import theme
    from app.dialogs import AiHandoffDialog, GalleryDialog, SettingsDialog
    from app.painting import DocumentRenderer
    from app.storage import Storage
    from app.main_window import MainWindow

    app = QApplication([])
    theme.apply_theme(app)
    out = ROOT.parent / "UI界面编辑器规则或文档" / "应用截图"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="buzhi_shots_") as tmp:
        storage = Storage(str(Path(tmp) / "用户数据"))
        win = MainWindow(storage)
        win.resize(1460, 920)
        win.show()

        def settle(ms=450):
            end = time.time() + ms / 1000
            while time.time() < end:
                app.processEvents()
                time.sleep(0.015)

        settle(500)
        win._set_preview(False)
        settle(250)
        shot = win.grab()
        p = out / "01-主界面-星港示例.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "mode", win.inspector.mode, "library sample text", win.library_panel.default_text_enabled)
        # 01 是新版默认精简的首屏；其后早期功能对照截图仍切到完整模式，保留旧的全部详细控件。
        win.inspector.set_mode("full")
        settle(350)

        # 背包示例：选中快捷栏第一格，让右侧显示物品格属性。
        examples = storage.list_examples()
        by_file = {e["file"]: e for e in examples}  # 按文件名取示例，不依赖展示顺序
        inv = storage.load_example(by_file["02-旅者行囊-背包界面.cui.json"]["file"])
        target = next(n for n in inv["nodes"] if n["name"].startswith("快捷栏 1"))
        win._replace_document(inv, project_id=None, dirty=False, save_status="example")
        win.store.set_selection([target["id"]])
        settle(500)
        win.canvas.fit_to_view()
        settle(200)
        shot = win.grab()
        p = out / "02-背包示例-选中物品格.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "selected", target["name"])

        # v1.2.0 属性栏顺序：选中进度条时，「内容与文字」的标签/数值/最大值在最上面，
        # 「外观样式」紧随其后（直角/圆角/切角可见）；位置、图层和响应约束仍在后面/底部。
        progress_target = next(n for n in inv["nodes"] if n["type"] == "progress")
        win.store.set_selection([progress_target["id"]])
        settle(400)
        win.inspector.scroll.verticalScrollBar().setValue(0)
        win.canvas.fit_to_view()
        settle(250)
        shot = win.grab()
        p = out / "09-属性栏-进度条-内容优先.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "selected", progress_target["name"])

        # 浅色示例：整张界面展示另一套配色与布局。
        light = storage.load_example(by_file["03-静屿-偏好设置.cui.json"]["file"])
        win._replace_document(light, project_id=None, dirty=False, save_status="example")
        settle(500)
        win.canvas.fit_to_view()
        settle(200)
        shot = win.grab()
        p = out / "03-浅色示例-静屿.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height())

        # 原版灰示例：真实编辑器里的效果，以及关闭抗锯齿的像素风导出。
        vanilla = storage.load_example(by_file["05-原版灰-工作台与背包.cui.json"]["file"])
        win._replace_document(vanilla, project_id=None, dirty=False, save_status="example")
        win.store.set_selection([vanilla["nodes"][0]["id"]])  # 选中原版灰主面板，展示右侧边线风格选项
        settle(500)
        win.canvas.fit_to_view()
        settle(200)
        win.inspector.scroll.verticalScrollBar().setValue(win.inspector.scroll.verticalScrollBar().maximum())
        settle(200)
        shot = win.grab()
        p = out / "06-原版灰-编辑界面.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "vanilla nodes", len(vanilla["nodes"]))
        hard = DocumentRenderer.render_to_image(vanilla, 1.0, pixel=True)
        p = out / "07-原版灰-像素风导出.png"
        hard.save(str(p), "PNG")
        print("saved", p.name, hard.width(), hard.height())

        # 新增浅灰模组·点数面板：无物品格的另一种参考，像素风导出（3 个大按钮、0 个 slot）。
        gray_mod = storage.load_example(by_file["06-浅灰模组-契魂台点数面板.cui.json"]["file"])
        gray_hard = DocumentRenderer.render_to_image(gray_mod, 1.0, pixel=True)
        p = out / "08-浅灰模组-契魂台-像素风导出.png"
        gray_hard.save(str(p), "PNG")
        print("saved", p.name, gray_hard.width(), gray_hard.height(), "buttons", sum(n["type"] == "button" for n in gray_mod["nodes"]), "slots", sum(n["type"] == "slot" for n in gray_mod["nodes"]))

        # v1.1.0 新功能演示（只用于说明文档，不写回内置示例）：给「存点」按钮加右侧 E 键帽，
        # 并将 Inspector 滚到「按键提示」字段，展示可编辑控件与只做标注的说明。
        from app import model as M
        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPen, QPolygonF,
                                   QRadialGradient)
        hot_demo = copy.deepcopy(gray_mod)
        hot_demo["meta"]["name"] = "新功能演示 · 键帽与透明图片（非内置示例）"
        hot_btn = next(n for n in hot_demo["nodes"] if n["type"] == "button" and n["props"]["label"] == "存点")
        hot_btn["props"]["hotkey"] = "E"
        win._replace_document(hot_demo, project_id=None, dirty=False, save_status="new")
        win.store.set_selection([hot_btn["id"]])
        settle(450)
        win.canvas.fit_to_view()
        settle(200)
        hot_binding = next(b for b in win.inspector.bindings if b["scope"] == "node" and b["path"] == "props.hotkey")
        win.inspector.scroll.ensureWidgetVisible(hot_binding["widget"], 0, 120)
        settle(250)
        shot = win.grab()
        p = out / "10-按键提示-键帽演示.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "hotkey", hot_btn["props"]["hotkey"])

        # v1.1.0 图片导入：脚本临时画一个原创的透明圆形+半透明蓝色圆角块（不写入工程）。
        # 真实点击流程 pick_image("new") 走文件对话框；这里只替换对话框返回值，之后完全用正式导入代码。
        import app.main_window as MW
        asset = Path(tmp) / "原创-透明半透明演示.png"
        art = QImage(180, 180, QImage.Format.Format_ARGB32)
        art.fill(QColor(0, 0, 0, 0))
        painter = QPainter(art)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QColor(0, 0, 0, 0))
        painter.setBrush(QColor(255, 145, 78, 128))       # 半透明橙：下层渐变应透出来
        painter.drawEllipse(14, 14, 152, 152)
        painter.setBrush(QColor(86, 216, 255, 220))
        painter.drawRoundedRect(72, 45, 92, 90, 18, 18)
        painter.setBrush(QColor(255, 255, 255, 255))       # 完全不透明高光
        painter.drawEllipse(92, 64, 22, 22)
        painter.end()
        if not art.save(str(asset), "PNG"):
            raise RuntimeError("无法生成透明演示图")
        demo = M.create_blank_document("新功能演示 · 透明图片")
        demo["screen"].update({"width": 640, "height": 360})
        demo["screen"]["background"].update({"type": "gradient", "from": "#162b43", "to": "#5b7795", "angle": 135, "image": "", "imageOpacity": 100})
        win._replace_document(demo, project_id=None, dirty=True, save_status="new")
        settle(250)
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(asset), "")):
            win.pick_image("new")
        settle(450)
        win.canvas.fit_to_view()
        win.inspector.scroll.verticalScrollBar().setValue(0)
        settle(250)
        shot = win.grab()
        p = out / "11-透明与半透明图片-导入演示.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "nodes", len(win.store.doc["nodes"]), "src", win.store.doc["nodes"][0]["props"]["src"][:22], "fill", win.store.doc["nodes"][0]["style"]["fill"])

        # v1.3.0 自定义背景 + 自己的图片：两张完全由QPainter原创绘制的临时PNG（不写进示例/真实用户数据）。
        bg_art_path = Path(tmp) / "原创-暮色山峦与圆月-我的背景.png"
        bg_art = QImage(960, 540, QImage.Format.Format_ARGB32)
        painter = QPainter(bg_art)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        sky = QLinearGradient(0, 0, 0, 540)
        sky.setColorAt(0.0, QColor("#071527"))
        sky.setColorAt(0.44, QColor("#17324d"))
        sky.setColorAt(0.72, QColor("#4b3f68"))
        sky.setColorAt(1.0, QColor("#bd6d6f"))
        painter.fillRect(bg_art.rect(), sky)
        rng = random.Random(20261218)
        for _ in range(120):
            sx, sy = rng.randint(0, 959), rng.randint(0, 320)
            radius = rng.choice([1, 1, 1, 2, 2, 3])
            painter.setPen(QPen(QColor(210, 244, 255, rng.randint(45, 165)), radius))
            painter.drawPoint(sx, sy)
        # 柔和极光光晕与小星点
        aurora = QRadialGradient(300, 130, 360)
        aurora.setColorAt(0.0, QColor(62, 232, 207, 70))
        aurora.setColorAt(0.48, QColor(69, 142, 206, 34))
        aurora.setColorAt(1.0, QColor(50, 100, 180, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(aurora))
        painter.drawEllipse(20, -60, 600, 380)
        # 暖色圆月与渐变光晕
        moon_x, moon_y = 720, 170
        glow = QRadialGradient(moon_x, moon_y, 175)
        glow.setColorAt(0.0, QColor(255, 213, 160, 130))
        glow.setColorAt(0.42, QColor(255, 172, 132, 70))
        glow.setColorAt(1.0, QColor(255, 154, 120, 0))
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(moon_x - 175, moon_y - 175, 350, 350)
        moon = QRadialGradient(moon_x - 24, moon_y - 28, 126)
        moon.setColorAt(0.0, QColor("#fff4d8"))
        moon.setColorAt(0.49, QColor("#ffd39d"))
        moon.setColorAt(1.0, QColor("#f18d80"))
        painter.setBrush(QBrush(moon))
        painter.drawEllipse(moon_x - 82, moon_y - 82, 164, 164)
        # 几层暮色山峦剪影
        ridges = [
            ([(0, 365), (125, 306), (228, 342), (342, 283), (458, 347), (584, 292), (710, 344), (828, 300), (960, 340), (960, 540), (0, 540)], "#263c58"),
            ([(0, 404), (138, 365), (272, 401), (426, 330), (554, 388), (678, 336), (798, 393), (892, 354), (960, 378), (960, 540), (0, 540)], "#152e48"),
            ([(0, 452), (178, 423), (314, 450), (476, 409), (635, 445), (808, 419), (960, 448), (960, 540), (0, 540)], "#0a1d32"),
        ]
        for points, color in ridges:
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        # 山谷薄雾让底部更安静，适合叠放前景界面控件
        mist = QLinearGradient(0, 382, 0, 540)
        mist.setColorAt(0.0, QColor(91, 180, 193, 0))
        mist.setColorAt(1.0, QColor(27, 75, 94, 150))
        painter.fillRect(0, 382, 960, 158, mist)
        painter.end()
        if not bg_art.save(str(bg_art_path), "PNG"):
            raise RuntimeError("无法生成原创自定义背景演示图")

        badge_path = Path(tmp) / "原创-极光晶星徽章-我的透明图片.png"
        badge = QImage(220, 220, QImage.Format.Format_ARGB32)
        badge.fill(QColor(0, 0, 0, 0))
        painter = QPainter(badge)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        halo = QRadialGradient(110, 110, 108)
        halo.setColorAt(0.0, QColor(80, 240, 220, 150))
        halo.setColorAt(0.55, QColor(70, 200, 240, 55))
        halo.setColorAt(1.0, QColor(50, 140, 200, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(2, 2, 216, 216)
        painter.setBrush(QColor(9, 35, 52, 170))
        painter.setPen(QPen(QColor("#8cf6e7"), 2.2))
        painter.drawEllipse(30, 30, 160, 160)
        painter.setBrush(QColor(0, 0, 0, 0))
        painter.setPen(QPen(QColor(156, 247, 232, 120), 1.2))
        painter.drawEllipse(42, 42, 136, 136)
        star_points = [(110, 26), (130, 90), (194, 110), (130, 130), (110, 194), (90, 130), (26, 110), (90, 90)]
        gem = QLinearGradient(30, 30, 190, 190)
        gem.setColorAt(0.0, QColor("#f3fffc"))
        gem.setColorAt(0.36, QColor("#74f4e0"))
        gem.setColorAt(0.72, QColor("#2abfd2"))
        gem.setColorAt(1.0, QColor("#2876b8"))
        painter.setBrush(QBrush(gem))
        painter.setPen(QPen(QColor("#ddfff9"), 1.6))
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in star_points]))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 215))
        painter.drawEllipse(102, 102, 16, 16)
        painter.end()
        if not badge.save(str(badge_path), "PNG"):
            raise RuntimeError("无法生成原创透明徽章演示图")

        bg_demo = M.create_blank_document("新功能演示 · 我的背景与图片（非内置示例）")
        win._replace_document(bg_demo, project_id=None, dirty=True, save_status="new")
        settle(300)
        # 真实点击工具栏「自定义背景」，只mock原生选文件对话框返回临时原创图。
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(bg_art_path), "")):
            win.background_button.click()
        settle(650)
        win.canvas.fit_to_view()
        settle(250)
        shot = win.grab()
        p = out / "13-自定义背景-本地图片与适配.png"
        shot.save(str(p), "PNG")
        bg_now = win.store.doc["screen"]["background"]
        print("saved", p.name, shot.width(), shot.height(), "src", bg_now["image"][:24], "fit", bg_now["imageFit"], "opacity", bg_now["imageOpacity"], "nodes", len(win.store.doc["nodes"]))

        # 再从工具栏导入完全属于自己的透明前景图：背景仍是上面那张，前景是独立可编辑图片层。
        with mock.patch.object(MW.QFileDialog, "getOpenFileName", return_value=(str(badge_path), "")):
            win.import_image_button.click()
        settle(650)
        win.canvas.fit_to_view()
        settle(250)
        win.inspector.scroll.verticalScrollBar().setValue(0)
        settle(250)
        shot = win.grab()
        p = out / "14-自定义背景加自己的图片.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "nodes", len(win.store.doc["nodes"]), "image", win.store.doc["nodes"][0]["name"], "selected", win.store.doc["nodes"][0]["props"]["src"][:24])

        # v1.2.0 软件级「总设置」：真实原生 SettingsDialog，与具体按钮的键帽标注无关。
        settings_dlg = SettingsDialog(win.settings, win)
        settings_dlg.show()
        settle(500)
        p = out / "12-软件总设置-全局偏好.png"
        shot = capture_native_dialog(settings_dlg, p)
        print("saved", p.name, shot.width(), shot.height(), "native titlebar single X · values", settings_dlg.values())
        settings_dlg.close()
        settle(150)

        # v1.3.1 AI 交接说明：真实打开含自己的背景图的临时工程；首屏只有轻量摘要，
        # 切到 JSON 页才生成“折叠长图片数据”的只读预览。复制/导出仍取完整 brief/pretty_json。
        handoff = AiHandoffDialog(win, win.store.doc, storage)
        handoff.show()
        settle(250)
        p = out / "15-AI交接说明-轻量摘要.png"
        shot = capture_native_dialog(handoff, p)
        print("saved", p.name, shot.width(), shot.height(), "summary chars", len(handoff.brief_edit.toPlainText()), "full generated", handoff._brief is not None, "tabs", [handoff.tabs.tabText(i) for i in range(handoff.tabs.count())])
        handoff.tabs.setCurrentWidget(handoff.json_page)
        settle(250)
        p = out / "16-AI交接说明-图片数据折叠预览.png"
        shot = capture_native_dialog(handoff, p)
        print("saved", p.name, shot.width(), shot.height(), "preview chars", len(handoff.json_edit.toPlainText()), "full generated", handoff._brief is not None, "preview has folded", "预览已折叠" in handoff.json_edit.toPlainText())
        handoff.close()
        settle(150)

        # ---------- v1.4.0 新功能：默认精简/完整对照、空白控件、可拉伸物品格阵、右键菜单 ----------
        from PySide6.QtCore import QPoint
        win.inspector.set_mode("simple")
        win.library_panel.default_text_toggle.setChecked(False)
        grid_doc = M.create_blank_document("新功能演示 · 默认2×2可拉伸物品格阵（非内置示例）")
        win._replace_document(grid_doc, project_id=None, dirty=True, save_status="new")
        settle(350)
        win.add_library_item("base_slot")  # 默认空白控件：glyph等示例文字清空，像素物品仍保留
        settle(500)
        grid_id = win.store.selection[0]
        def prepare_grid(doc):
            node = M.get_node(doc, grid_id)
            node["props"]["assetId"] = ""
            node["name"] = "演示 · 我的 2×2 物品格阵"
            return True
        win.store.mutate(prepare_grid, "演示：清空默认图标并命名", reason="property")
        settle(250)
        win.canvas.fit_to_view()
        settle(250)
        enable_btn = next(b for b in win.inspector.content.findChildren(QPushButton)
                          if b.isVisible() and b.text() == "拉伸成 2×2 物品格阵列")
        enable_btn.click()
        settle(450)
        win.store.finish_edit()
        win.toast.clear()  # 收起瞬时启用提示；截图展示的是刚点完后的默认2×2格阵
        settle(300)
        win.inspector.scroll.verticalScrollBar().setValue(0)
        settle(200)
        p = out / "17-精简模式-物品格阵-固定单格大小.png"
        shot = win.grab()
        shot.save(str(p), "PNG")
        grid_now = win.store.node(grid_id)
        print("saved", p.name, shot.width(), shot.height(), "mode", win.inspector.mode, "frame", grid_now["frame"], "grid", grid_now["props"]["slotGrid"], "bindings", len(win.inspector.bindings))

        # 同一模块、同一画面，切到“完整”：显出全部高级设置；切换不改数据/帧/历史。
        before_full = copy.deepcopy(grid_now)
        history_before = len(win.store.past)
        win.inspector.set_mode("full")
        settle(450)
        win.inspector.scroll.verticalScrollBar().setValue(0)
        settle(200)
        p = out / "18-完整模式-同一物品格阵更多设置.png"
        shot = win.grab()
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height(), "mode", win.inspector.mode, "bindings", len(win.inspector.bindings), "data unchanged", win.store.node(grid_id) == before_full, "history unchanged", len(win.store.past) == history_before)

        # 回到默认精简，打开真实 QMenu 并合成到窗口截图：展示右键的常用编辑与物品格拉伸入口。
        win.inspector.set_mode("simple")
        settle(350)
        grid_now = win.store.node(grid_id)
        f = grid_now["frame"]
        local = win.canvas.doc_to_widget(QPointF(f["x"] + f["width"] * 0.32, f["y"] + f["height"] * 0.32))
        menu = win.canvas._make_context_menu(local)
        popup_global = win.mapToGlobal(QPoint(800, 125))
        menu.popup(popup_global)
        settle(300)
        menu_pix = menu.grab()
        base_image = win.grab().toImage()
        offset = menu.mapToGlobal(QPoint(0, 0)) - win.mapToGlobal(QPoint(0, 0))
        painter = QPainter(base_image)
        painter.drawPixmap(offset.x(), offset.y(), menu_pix)
        painter.end()
        p = out / "19-右键菜单-常用编辑与物品格阵列.png"
        base_image.save(str(p), "PNG")
        print("saved", p.name, base_image.width(), base_image.height(), "menu", menu_pix.width(), menu_pix.height(), "offset", offset.x(), offset.y(), "actions", [a.text() for a in menu.actions() if a.text()][:12])
        menu.close()
        settle(200)

        # 默认空白的库控件示例：左侧文字开关关闭，样式按钮没有示例文案；进度条连数字/百分号文字头也没有。
        blank_doc = M.create_blank_document("新功能演示 · 空白控件与无文字进度条（非内置示例）")
        win._replace_document(blank_doc, project_id=None, dirty=True, save_status="new")
        settle(350)
        win.add_library_item("style_primary")
        settle(500)
        win.add_library_item("base_progress", drop_point=QPointF(480, 168))
        settle(600)
        win.inspector.set_mode("simple")
        settle(250)
        win.toast.clear()
        settle(150)
        shot = win.grab()
        p = out / "20-空白控件-默认不带示例文字.png"
        shot.save(str(p), "PNG")
        inserted = win.store.selected_nodes()[0]
        print("saved", p.name, shot.width(), shot.height(), "library sample text", win.library_panel.default_text_enabled, "selected type", inserted["type"], "label", repr(inserted["props"]["label"]), "showLabel", inserted["props"]["showLabel"], "showValue", inserted["props"]["showValue"], "suffix", repr(inserted["props"]["suffix"]), "fill value", inserted["props"]["value"], "mode", win.inspector.mode, "mode switch checked", win.inspector.mode_control.isChecked(), "mode text", win.inspector.mode_value_label.text())

        # 示例库对话框（展示顺序：星港、原版灰工作台、浅灰模组无格点数面板、旅者行囊、静屿、HUD）
        win.resize(1460, 920)
        dlg = GalleryDialog(win, examples, storage.load_example)
        dlg.show()
        settle(500)
        shot = dlg.grab()
        p = out / "04-示例库对话框.png"
        shot.save(str(p), "PNG")
        print("saved", p.name, shot.width(), shot.height())
        dlg.close()
        win.close()
        settle(150)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
