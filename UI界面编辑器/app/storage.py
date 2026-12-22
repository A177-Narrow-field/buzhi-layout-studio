# -*- coding: utf-8 -*-
"""本地存储：工程库、自动草稿、模板库、示例读取。全部是普通 JSON 文件，不联网。

数据目录默认在程序旁边：<程序目录>/用户数据/
  · 工程/<名称>.json     用户保存的工程
  · 草稿.json             尚未存入工程库的自动草稿
  · 模板.json             用户保存的复用组合
  · 设置.json             软件级总设置（网格/吸附/自动草稿），不是某个工程的属性
  · 备份/<名称>.上一版.json  上一次手动保存前的版本
  · 导出/                 默认导出位置
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from . import catalog as C
from . import model as M
from .version import APP_NAME, APP_VERSION

ILLEGAL_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DEFAULT_SETTINGS = {"show_grid": True, "snap": True, "autosave": True, "update_download_dir": ""}
RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5",
                  "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5"}


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def source_root() -> Path:
    """源码运行时的应用根目录（UI界面编辑器/）。"""
    return Path(__file__).resolve().parent.parent


def resource_root() -> Path:
    """只读资源根目录：打包后在 PyInstaller 的临时解包目录里。"""
    if _is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return source_root()


def resource_path(*parts) -> Path:
    return resource_root().joinpath(*parts)


def default_app_root() -> Path:
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return source_root()


def sanitize_name(name: str, fallback: str = "未命名布局") -> str:
    name = ILLEGAL_NAME.sub("_", str(name or "").strip())
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = fallback
    if name.upper() in RESERVED_NAMES:
        name = "_" + name
    return name[:64].rstrip(" .") or fallback


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Storage:
    def __init__(self, data_dir=None):
        if data_dir:
            self.data_dir = Path(data_dir).expanduser().resolve()
            self.portable = False
        else:
            preferred = default_app_root() / "用户数据"
            try:
                preferred.mkdir(parents=True, exist_ok=True)
                probe = preferred / ".写入测试"
                probe.write_text("ok", encoding="utf-8")
                probe.unlink(missing_ok=True)
                self.data_dir = preferred
                self.portable = True
            except OSError:
                base = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
                self.data_dir = base
                self.portable = False
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.projects_dir = self.data_dir / "工程"
        self.backup_dir = self.data_dir / "备份"
        self.exports_dir = self.data_dir / "导出"
        for folder in (self.projects_dir, self.backup_dir, self.exports_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self.draft_path = self.data_dir / "草稿.json"
        self.templates_path = self.data_dir / "模板.json"
        self.settings_path = self.data_dir / "设置.json"
        self.log_path = self.data_dir / "启动日志.txt"

    # ------------------------------------------------------------------ 软件总设置
    @staticmethod
    def _clean_settings(raw) -> dict:
        """只接受认识的三项布尔值与更新下载目录；损坏/缺项回到默认，不让设置阻断启动。

        ``update_download_dir`` 为空表示使用默认 ``用户数据/更新``；自选值必须是绝对路径，
        不在这里创建目录（下载时才创建，失败由更新界面提示）。
        """
        source = raw if isinstance(raw, dict) else {}
        clean = {key: source[key] if isinstance(source.get(key), bool) else default
                 for key, default in DEFAULT_SETTINGS.items() if isinstance(default, bool)}
        raw_dir = source.get("update_download_dir")
        selected = ""
        if isinstance(raw_dir, str):
            text = raw_dir.strip()
            if text and len(text) <= 2048 and "\x00" not in text and os.path.isabs(text):
                selected = os.path.normpath(text)
        clean["update_download_dir"] = selected
        return clean

    def load_settings(self) -> dict:
        """读取整个软件的用户偏好；与任何工程文件独立，不继承某份文档的样式。"""
        if not self.settings_path.exists():
            return dict(DEFAULT_SETTINGS)
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("设置根必须是对象")
            return self._clean_settings(raw)
        except Exception as exc:
            self.log(f"读取软件总设置失败，使用默认值：{exc}")
            return dict(DEFAULT_SETTINGS)

    def save_settings(self, settings: dict) -> dict:
        clean = self._clean_settings(settings)
        self._atomic_write(self.settings_path, json.dumps(clean, ensure_ascii=False, indent=2))
        return clean

    # ------------------------------------------------------------------ 基础
    def log(self, message: str) -> None:
        try:
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(f"[{now_text()}] {message.rstrip()}\n")
        except OSError:
            pass

    def _atomic_write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".__tmp_", suffix=".json", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _project_path(self, project_id: str) -> Path:
        if not isinstance(project_id, str) or not project_id or len(project_id) > 100:
            raise ValueError("工程编号不合法。")
        if any(ch in project_id for ch in "/\\:*?\"<>|\0") or project_id in (".", "..") or project_id.startswith("."):
            raise ValueError("工程编号不合法。")
        path = (self.projects_dir / f"{project_id}.json").resolve()
        if path.parent != self.projects_dir.resolve():
            raise ValueError("工程路径越界。")
        return path

    # ------------------------------------------------------------------ 工程库
    def list_projects(self) -> list[dict]:
        items = []
        try:
            files = sorted(self.projects_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            return []
        for path in files:
            if path.name.startswith("."):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                doc = M.normalise_document(raw)
                items.append({
                    "id": path.stem,
                    "name": doc["meta"]["name"],
                    "description": doc["meta"]["description"],
                    "useCase": doc["meta"]["useCase"],
                    "width": doc["screen"]["width"],
                    "height": doc["screen"]["height"],
                    "ratio": C.ratio_label(doc["screen"]["width"], doc["screen"]["height"]),
                    "nodeCount": len(doc["nodes"]),
                    "updatedAt": doc["meta"].get("updatedAt") or datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                    "mtime": path.stat().st_mtime,
                    "size": path.stat().st_size,
                })
            except Exception as exc:  # 单个损坏文件不能拖垮工程列表
                self.log(f"读取工程 {path.name} 失败：{exc}")
        items.sort(key=lambda item: (item.get("updatedAt", ""), item.get("mtime", 0)), reverse=True)
        return items

    def load_project(self, project_id: str) -> dict:
        path = self._project_path(project_id)
        if not path.exists():
            raise FileNotFoundError("找不到这个工程，可能已经被移动或删除。")
        raw = json.loads(path.read_text(encoding="utf-8"))
        doc = M.normalise_document(raw)
        return doc

    def save_project(self, doc: dict, project_id: str | None = None, *, backup: bool = True, pad: bool = True) -> str:
        """保存工程，返回工程编号。project_id 为空时按工程名自动分配不重复的名字。"""
        payload = copy.deepcopy(doc)
        payload = M.normalise_document(payload)
        payload["meta"]["updatedAt"] = M.now_iso()
        if project_id:
            path = self._project_path(project_id)
            if not path.exists():
                raise FileNotFoundError("要保存的工程已不存在。")
            pid = project_id
        else:
            base = sanitize_name(payload["meta"]["name"])
            pid = base
            suffix = 2
            while (self.projects_dir / f"{pid}.json").exists():
                pid = f"{base}-{suffix}"
                suffix += 1
            path = self._project_path(pid)
        text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if backup and path.exists():
            try:
                shutil.copy2(path, self.backup_dir / f"{pid}.上一版.json")
            except OSError as exc:
                self.log(f"备份 {pid} 失败（不影响保存）：{exc}")
        self._atomic_write(path, text)
        return pid

    def delete_project(self, project_id: str) -> None:
        path = self._project_path(project_id)
        if path.exists():
            backup = self.backup_dir / f"{project_id}.上一版.json"
            try:
                backup.unlink(missing_ok=True)
            except OSError:
                pass
            path.unlink()

    def project_file(self, project_id: str) -> Path:
        return self._project_path(project_id)

    # ------------------------------------------------------------------ 草稿
    def save_draft(self, doc: dict) -> None:
        payload = {"savedAt": M.now_iso(), "document": doc}
        self._atomic_write(self.draft_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    def load_draft(self) -> dict | None:
        if not self.draft_path.exists():
            return None
        try:
            payload = json.loads(self.draft_path.read_text(encoding="utf-8"))
            return M.normalise_document(payload.get("document", payload))
        except Exception as exc:
            self.log(f"读取草稿失败：{exc}")
            return None

    def clear_draft(self) -> None:
        try:
            self.draft_path.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------------------------ 模板库
    def _read_template_file(self) -> list[dict]:
        if not self.templates_path.exists():
            return []
        try:
            raw = json.loads(self.templates_path.read_text(encoding="utf-8"))
        except Exception as exc:
            self.log(f"读取模板库失败：{exc}")
            return []
        if not isinstance(raw, dict) or raw.get("format") != "cuihom.ui-template-library":
            return []
        out = []
        for item in raw.get("templates", []):
            try:
                nodes = [M.normalise_node(n) for n in item.get("nodes", [])]
                if not nodes:
                    continue
                out.append({
                    "id": str(item.get("id") or C.new_id("t")),
                    "name": str(item.get("name") or "未命名组合")[:60],
                    "createdAt": str(item.get("createdAt") or M.now_iso()),
                    "nodes": nodes,
                })
            except Exception as exc:
                self.log(f"忽略损坏的模板：{exc}")
        return out

    def _write_templates(self, templates: list[dict]) -> None:
        payload = {"format": "cuihom.ui-template-library", "version": 1, "templates": templates}
        self._atomic_write(self.templates_path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    def load_templates(self) -> list[dict]:
        return self._read_template_file()

    def add_template(self, name: str, nodes: list[dict]) -> dict:
        templates = self._read_template_file()
        record = {"id": C.new_id("t"), "name": str(name or "未命名组合").strip()[:60] or "未命名组合",
                  "createdAt": M.now_iso(), "nodes": [M.normalise_node(n) for n in nodes]}
        templates.insert(0, record)
        self._write_templates(templates)
        return record

    def delete_template(self, template_id: str) -> bool:
        templates = self._read_template_file()
        kept = [t for t in templates if t["id"] != template_id]
        if len(kept) == len(templates):
            return False
        self._write_templates(kept)
        return True

    # ------------------------------------------------------------------ 内置示例
    def examples_dir(self) -> Path:
        return resource_path("示例")

    def list_examples(self) -> list[dict]:
        index_path = self.examples_dir() / "index.json"
        try:
            data = json.loads(index_path.read_text(encoding="utf-8"))
            return [item for item in data.get("examples", []) if (self.examples_dir() / item.get("file", "")).is_file()]
        except Exception as exc:
            self.log(f"读取示例索引失败：{exc}")
            return []

    def load_example(self, filename: str) -> dict:
        if not filename or Path(filename).name != filename:
            raise ValueError("示例文件名不合法。")
        path = (self.examples_dir() / filename).resolve()
        if path.parent != self.examples_dir().resolve() or not path.exists():
            raise FileNotFoundError("找不到这个示例文件。")
        return M.normalise_document(json.loads(path.read_text(encoding="utf-8")))

    # ------------------------------------------------------------------ 导出默认路径
    def default_export_file(self, name: str, extension: str) -> str:
        stem = sanitize_name(name, "布局导出")
        return str(self.exports_dir / f"{stem}{extension}")


def write_error_log(storage: Storage | None, title: str, detail: str = "") -> None:
    text = f"[{now_text()}] {APP_NAME} v{APP_VERSION} {title}\n{detail or traceback.format_exc()}\n"
    if storage is not None:
        storage.log(text)
    try:
        fallback = default_app_root() / "用户数据" / "启动日志.txt"
        fallback.parent.mkdir(parents=True, exist_ok=True)
        with open(fallback, "a", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        pass
