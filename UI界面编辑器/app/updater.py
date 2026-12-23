# -*- coding: utf-8 -*-
"""GitHub Releases 检查、校验下载与 Windows 安装程序更新。

v1.5.3 起发布资产是 Inno Setup 安装包：校验 SHA-256 后启动安装程序。
已安装版本静默就地升级；便携版首次更新打开安装向导，由用户手动选择安装位置。
源码运行只查询和下载，不会替换或安装自己。
旧版 ``--apply-update`` 自替换入口保留给 v1.5.0–v1.5.2 便携版的既有流程。
"""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import uuid
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from .version import APP_NAME, APP_VERSION

GITHUB_REPOSITORY = "A177-Narrow-field/buzhi-layout-studio"
RELEASE_API_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{GITHUB_REPOSITORY}/releases/latest"
ASSET_NAME = "Buzhi-Layout-Studio-Setup.exe"
UPDATE_DIR_NAME = "更新"
UPDATE_LOG_NAME = "更新日志.txt"
APPLY_UPDATE_FLAG = "--apply-update"
USER_AGENT = f"Buzhi-Layout-Studio/{APP_VERSION}"

# Windows 的杀毒/索引服务常在新 EXE 刚关闭后短暂扫描它，此时 os.replace 会报
# WinError 5/32/33。更新在后台线程执行，可安全等待后重试；v1.6.2–v1.6.4 只试一次，
# 用户看到「下载与校验完成」却因最后一步占用失败。递增退避约覆盖 15 秒扫描窗口。
_REPLACE_RETRY_DELAYS = (0.05, 0.10, 0.20, 0.40, 0.80, 1.00, 1.50, 2.00, 2.50, 3.00, 3.00)


class UpdateError(RuntimeError):
    """更新过程中可以向用户解释的错误。"""


class UpdateCancelled(UpdateError):
    """用户主动取消了下载。"""


def version_tuple(value: str) -> tuple[int, int, int, int]:
    """把 ``v1.5.0`` 一类版本文字变成可比较的四段整数。"""
    text = str(value or "").strip().lstrip("vV")
    parts: list[int] = []
    for token in text.split("."):
        match = re.match(r"\d+", token.strip())
        parts.append(int(match.group(0)) if match else 0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])  # type: ignore[return-value]


def compare_versions(left: str, right: str) -> int:
    a, b = version_tuple(left), version_tuple(right)
    return (a > b) - (a < b)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return compare_versions(latest, current) > 0


def _is_trusted_download_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and (
        host == "github.com" or host.endswith(".githubusercontent.com")
    )


def _read_latest_release(timeout: float = 8.0) -> dict:
    request = urllib.request.Request(
        RELEASE_API_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(4 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise UpdateError(
                f"GitHub 暂时限制了检查请求（HTTP {exc.code}），请稍后再试。"
            ) from exc
        raise UpdateError(f"GitHub 返回 HTTP {exc.code}，请稍后再试。") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise UpdateError(f"连不上 GitHub：{reason}") from exc
    if len(raw) > 4 * 1024 * 1024:
        raise UpdateError("GitHub 返回的数据过大，已停止检查。")
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, UnicodeError) as exc:
        raise UpdateError("GitHub 返回的数据不是有效 JSON。") from exc
    if not isinstance(data, dict):
        raise UpdateError("GitHub 返回的版本数据格式不正确。")
    return data


def inspect_release(data: dict, current: str = APP_VERSION) -> dict:
    """从 GitHub Release 接口数据里找出稳定版、更新说明与 Windows EXE 资产。"""
    if not isinstance(data, dict):
        return {"ok": False, "current": current, "error": "GitHub 返回的版本数据格式不正确。"}
    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    if not latest or not re.search(r"\d", latest):
        return {"ok": False, "current": current, "error": "GitHub 的返回里没有版本号。"}
    asset_info: dict = {}
    for item in data.get("assets") or []:
        if isinstance(item, dict) and item.get("name") == ASSET_NAME:
            asset_info = {
                "name": ASSET_NAME,
                "url": str(item.get("browser_download_url") or ""),
                "size": int(item.get("size") or 0),
                "digest": str(item.get("digest") or "").strip().lower(),
            }
            break
    return {
        "ok": True,
        "current": current,
        "latest": latest,
        "tag": tag,
        "has_update": is_newer_version(latest, current),
        "notes": str(data.get("body") or "").strip()[:1200],
        "page": str(data.get("html_url") or RELEASES_PAGE_URL),
        "published_at": str(data.get("published_at") or ""),
        "asset": asset_info,
    }


def check_for_updates(current: str = APP_VERSION, fetcher=None, timeout: float = 8.0) -> dict:
    """查询最新 Release；任何网络错误都以 ``ok=False`` 返回，不抛给界面。"""
    try:
        data = fetcher() if fetcher is not None else _read_latest_release(timeout=timeout)
    except UpdateError as exc:
        return {"ok": False, "current": current, "error": str(exc)}
    except Exception as exc:  # 第三方 fetch 替身或意外数据也不能拖垮设置窗口
        return {"ok": False, "current": current, "error": f"检查更新失败：{exc}"}
    return inspect_release(data, current)


def _check_digest(digest: str) -> str:
    clean = str(digest or "").strip().lower()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", clean):
        raise UpdateError("这个 Release 缺少有效的 SHA-256 校验值，无法安全更新。")
    return clean.split(":", 1)[1]


def update_file_path(release: dict, dest_dir) -> Path:
    """返回某个 Release 在更新缓存中的固定安装程序路径（不创建目录）。"""
    latest = str((release or {}).get("latest") or "latest").strip().lstrip("vV")
    safe_version = re.sub(r"[^0-9A-Za-z._-]", "_", latest) or "latest"
    return Path(dest_dir) / f"Buzhi-Layout-Studio-Setup-v{safe_version}.exe"


def _file_matches_download(path: Path, expected_size: int, expected_hash: str) -> bool:
    """只读核对已落盘文件；用于复用已下载的安装包，避免再次下载/覆盖占用文件。"""
    try:
        if not path.is_file() or (expected_size and path.stat().st_size != expected_size):
            return False
        hasher = hashlib.sha256()
        with open(path, "rb") as handle:
            while True:
                block = handle.read(256 * 1024)
                if not block:
                    break
                hasher.update(block)
        return hasher.hexdigest().lower() == expected_hash
    except OSError:
        return False


def _is_temporary_replace_error(exc: BaseException) -> bool:
    """仅对 Windows 短暂共享占用/拒绝访问重试；坏路径、磁盘满等不空等。"""
    if isinstance(exc, PermissionError):
        return True
    if getattr(exc, "winerror", None) in (5, 32, 33):
        return True
    return getattr(exc, "errno", None) in (errno.EACCES, errno.EPERM, errno.EBUSY)


def _publish_download(part_path: Path, final_path: Path, expected_size: int, expected_hash: str,
                      *, cancel: threading.Event | None = None, log_root: Path | None = None) -> Path:
    """把已校验的临时文件发布为最终安装包；遇到短暂占用时退避重试。

    先复用已经存在且哈希完全一致的最终文件。需要改名时重试 PermissionError/WinError
    共享占用，每轮之间允许用户取消；全部失败则记录实际错误并报告可操作的中文原因。
    """
    if _file_matches_download(final_path, expected_size, expected_hash):
        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            pass
        return final_path
    delays = tuple(_REPLACE_RETRY_DELAYS)
    last_exc: OSError | None = None
    for attempt in range(len(delays) + 1):
        if cancel is not None and cancel.is_set():
            raise UpdateCancelled("已取消下载。")
        try:
            os.replace(part_path, final_path)
            return final_path
        except OSError as exc:
            if not _is_temporary_replace_error(exc):
                raise
            last_exc = exc
            if attempt >= len(delays):
                break
            # 另一个窗口/进程可能已成功写入同一个经过验证的版本，直接复用它。
            if _file_matches_download(final_path, expected_size, expected_hash):
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return final_path
            try:
                time.sleep(float(delays[attempt]))
            except Exception:
                # 测试或极旧环境下 sleep 被替换成异常也不能丢掉原始权限错误。
                break
    detail = str(last_exc) if last_exc is not None else "未知占用错误"
    if log_root is not None:
        append_update_log(log_root, f"保存更新包失败（已重试{len(delays)}次）：{detail}")
    raise UpdateError(
        "更新包已下载并通过 SHA-256 校验，但 Windows 暂时拒绝保存到更新缓存"
        "（文件被安全扫描、索引或其它程序占用）。已自动重试仍未成功；"
        "请稍等几秒再点「立即更新」，不要删除用户数据。" + f"（{detail}）"
    ) from last_exc


def download_update(
    release: dict,
    dest_dir,
    progress=None,
    cancel: threading.Event | None = None,
    opener=None,
    timeout: float = 45.0,
    chunk_size: int = 256 * 1024,
) -> Path:
    """下载 Windows 单文件 EXE，核对大小与 SHA-256 后可靠发布到更新缓存。

    v1.6.5：已存在且校验相同的文件直接复用；下载使用唯一临时文件，最后改名遇到
    Windows 短暂占用会退避重试，不再一次 WinError 5 就宣告更新失败。
    """
    asset = release.get("asset") if isinstance(release, dict) else None
    if not isinstance(asset, dict) or not asset.get("url"):
        raise UpdateError("这个 Release 里没有找到 Windows EXE，请稍后再试或打开发布页。")
    if asset.get("name") != ASSET_NAME:
        raise UpdateError("更新资产名称不符合预期。")
    url = str(asset.get("url") or "")
    if not _is_trusted_download_url(url):
        raise UpdateError("更新下载地址不是受信任的 GitHub HTTPS 地址。")
    expected_hash = _check_digest(asset.get("digest", ""))
    expected_size = int(asset.get("size") or 0)
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    final_path = update_file_path(release, folder)
    # 上次已经完整下载但改名/安装未完成时，不重复消耗流量，也不去移动被占用的文件。
    if _file_matches_download(final_path, expected_size, expected_hash):
        try:
            if progress is not None:
                size = final_path.stat().st_size
                progress(size, size)
        except OSError:
            pass
        return final_path
    # 每次下载使用独立临时名，旧版本残留的 .part 即使仍被扫描也不会挡住新尝试。
    part_path = final_path.with_name(f"{final_path.name}.{os.getpid()}-{uuid.uuid4().hex[:10]}.part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    received = 0
    hasher = hashlib.sha256()
    succeeded = False
    try:
        open_url = opener or urllib.request.urlopen
        with open_url(request, timeout=timeout) as response:
            headers = getattr(response, "headers", {}) or {}
            declared = int(headers.get("Content-Length") or 0)
            if expected_size and declared and declared != expected_size:
                raise UpdateError("下载响应的大小与 Release 不一致，已停止下载。")
            with open(part_path, "wb") as handle:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise UpdateCancelled("已取消下载。")
                    block = response.read(chunk_size)
                    if not block:
                        break
                    handle.write(block)
                    hasher.update(block)
                    received += len(block)
                    if progress is not None:
                        progress(received, expected_size or declared or 0)
                handle.flush()
                os.fsync(handle.fileno())
        if cancel is not None and cancel.is_set():
            raise UpdateCancelled("已取消下载。")
        if expected_size and received != expected_size:
            raise UpdateError("下载的文件不完整，已丢弃。")
        if hasher.hexdigest().lower() != expected_hash:
            raise UpdateError("更新文件 SHA-256 校验失败，已丢弃下载，旧版本未改动。")
        published = _publish_download(part_path, final_path, expected_size, expected_hash,
                                      cancel=cancel, log_root=folder.parent)
        succeeded = True
        return published
    except UpdateCancelled:
        raise
    except UpdateError:
        raise
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"下载更新失败：{exc}") from exc
    finally:
        if not succeeded:
            try:
                part_path.unlink(missing_ok=True)
            except OSError:
                pass


def cleanup_update_files(data_dir, attempts: int = 1, delay: float = 0.0, keep=None) -> list[str]:
    """删除 ``用户数据/更新`` 里的旧下载/半截文件，只保留排错日志和 ``keep`` 指定文件。

    ``keep`` 可传一个路径或名称集合。重试更新时应保留当前版本已校验的最终安装包；
    发布函数会再次校验哈希，命中则直接复用，避免删掉刚下载成功的文件。
    """
    folder = Path(data_dir) / UPDATE_DIR_NAME
    if not folder.is_dir():
        return []
    if keep is None:
        keep_items = ()
    elif isinstance(keep, (str, os.PathLike)):
        keep_items = (keep,)
    else:
        keep_items = tuple(keep)
    keep_names = {Path(item).name for item in keep_items}
    leftover: list[Path] = []
    for attempt in range(max(1, int(attempts))):
        leftover = []
        for item in list(folder.iterdir()):
            if item.name == UPDATE_LOG_NAME or item.name in keep_names:
                continue
            try:
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item)
                else:
                    item.unlink()
            except OSError:
                leftover.append(item)
        if not leftover or attempt + 1 >= int(attempts):
            break
        if delay > 0:
            time.sleep(float(delay))
    return [item.name for item in leftover]


def append_update_log(data_dir, message: str) -> None:
    try:
        folder = Path(data_dir) / UPDATE_DIR_NAME
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / UPDATE_LOG_NAME, "a", encoding="utf-8") as handle:
            handle.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message.rstrip()}\n")
    except OSError:
        pass


def can_self_update() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def _detached_flags() -> int:
    if sys.platform == "win32":
        return (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    return 0


def clean_child_environment(base=None) -> dict[str, str]:
    """返回不携带 PyInstaller onefile 私有父进程标记的启动环境。

    v1.6.7：当时的安装版/便携版都是 PyInstaller 6.22 onefile。v1.8.0 起安装版
    改为 onedir，但旧安装版与单文件便携版仍带 onefile 父进程标记，所以这里必须保留。
    旧进程若直接把自己的
    os.environ 交给安装程序，安装程序再启动**同路径**的新 EXE，新 bootloader 会把
    继承的 `_PYI_ARCHIVE_FILE` 当成“自己还是旧 EXE 的 worker”，跳过解压并去旧
    进程已删除的 `_MEI…` 目录加载 python312.dll，弹出 Failed to load Python DLL。
    派生独立安装进程/重启进程时必须剥掉这些私有标记，并用 PyInstaller 官方开关
    `PYINSTALLER_RESET_ENVIRONMENT=1` 强制新进程按顶层实例重新初始化环境。
    """
    source = os.environ if base is None else base
    env: dict[str, str] = {}
    for key, value in source.items():
        upper = str(key).upper()
        if upper.startswith("_PYI_") or upper.startswith("_MEIPASS"):
            continue
        # 不沿用调用者可能残留的 0/空值，由本次派生明确要求重置。
        if upper == "PYINSTALLER_RESET_ENVIRONMENT":
            continue
        env[str(key)] = str(value)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _spawn_detached(args: list[str], cwd: str):
    return subprocess.Popen(
        args,
        cwd=cwd,
        env=clean_child_environment(),
        close_fds=True,
        creationflags=_detached_flags(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def build_helper_command(source_exe, target_exe, old_pid: int) -> list[str]:
    source = str(Path(source_exe).resolve())
    target = str(Path(target_exe).resolve())
    return [source, APPLY_UPDATE_FLAG, str(int(old_pid)), target, source]


def is_installed_app(target_exe=None) -> bool:
    """当前程序是否由 Inno 安装包安装（同目录有卸载数据库）。便携单文件没有。"""
    target = Path(target_exe or sys.executable).resolve()
    return (target.parent / "unins000.dat").is_file()


def build_installer_command(installer_path, install_dir=None) -> list[str]:
    """构造安装程序命令行。给出 install_dir 时直接静默安装到该目录，不进入向导。"""
    source = str(Path(installer_path).resolve())
    command = [source]
    if install_dir is not None:
        command += [
            "/VERYSILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS",
            "/DIR=" + str(Path(install_dir).resolve()),
        ]
    return command


def launch_update_installer(downloaded_path, target_exe=None, install_dir=None) -> int:
    """启动已校验的安装程序，直接静默安装回当前程序目录并自动重启。

    安装版保留原来的工程与设置；便携版也沿用当前文件所在目录直接升级，
    不再显示安装向导或询问保存位置。安装成功后由安装包的 [Run] 项启动新版。
    """
    if not can_self_update():
        raise UpdateError("当前是源码运行，不能自动安装更新；请下载新版安装包。")
    source = Path(downloaded_path).resolve()
    target = Path(target_exe or sys.executable).resolve()
    if not source.is_file():
        raise UpdateError("下载的新版安装程序不见了，请重新下载。")
    if source == target:
        raise UpdateError("更新安装程序与当前程序是同一个文件，无法更新。")
    destination = Path(install_dir).resolve() if install_dir is not None else target.parent
    command = build_installer_command(source, destination)
    process = _spawn_detached(command, str(source.parent))
    return int(process.pid)


def launch_update_helper(downloaded_path, target_exe=None, old_pid: int | None = None) -> int:
    """兼容旧调用名；现在更新资产是安装程序，不再把安装包替换成应用自己。"""
    return launch_update_installer(downloaded_path)


def _wait_for_pid_exit(pid: int, timeout: float = 30.0) -> bool:
    """等待旧进程退出。Windows 用一个真实的进程句柄，避免 PID 复用误判。"""
    if int(pid) <= 0:
        return True
    if sys.platform != "win32":
        deadline = time.monotonic() + max(0.0, float(timeout))
        while time.monotonic() < deadline:
            try:
                os.kill(int(pid), 0)
            except OSError:
                return True
            time.sleep(0.15)
        return False
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
        if not handle:
            return True  # 进程已经退出
        try:
            result = kernel32.WaitForSingleObject(handle, int(max(0.0, float(timeout)) * 1000))
            return result in (0x00000000, 0x00000080)  # signaled / abandoned
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        # 极老的系统 API 意外不可用时退回短轮询；不因等待辅助函数本身阻断更新。
        deadline = time.monotonic() + max(0.0, float(timeout))
        while time.monotonic() < deadline:
            try:
                os.kill(int(pid), 0)
            except OSError:
                return True
            time.sleep(0.15)
        return False


def apply_update(source_exe, target_exe, old_pid: int = 0, *, wait_old: bool = True,
                 launch: bool = True, log_dir=None) -> bool:
    """更新助手本体：复制新版到目标同目录、等旧进程退出、原子替换并重新启动。

    任何一步失败都保留原 EXE，并尽力把旧版本重新打开；返回是否替换成功。
    旧进程还活着时不会强行覆盖，也不会启动第二个旧版本实例。
    """
    source = Path(source_exe).resolve()
    target = Path(target_exe).resolve()
    staged = target.with_name(target.name + ".update-new")
    can_restart = False
    try:
        if not source.is_file():
            raise UpdateError("下载好的新版 EXE 不存在。")
        if not target.parent.is_dir():
            raise UpdateError("当前程序所在目录不存在。")
        try:
            if staged.exists():
                staged.unlink()
        except OSError as exc:
            raise UpdateError(f"无法清理上次更新残留：{exc}") from exc
        try:
            shutil.copyfile(source, staged)
        except OSError as exc:
            raise UpdateError(f"无法准备新版文件：{exc}") from exc
        if wait_old and int(old_pid) > 0 and not _wait_for_pid_exit(int(old_pid), 30.0):
            return False
        can_restart = True
        deadline = time.monotonic() + 45.0
        while True:
            try:
                os.replace(staged, target)
                break
            except PermissionError as exc:
                if time.monotonic() >= deadline:
                    raise UpdateError("程序文件仍在被占用，更新没有写入。") from exc
                time.sleep(0.2)
        if launch:
            _spawn_detached([str(target)], str(target.parent))
        return True
    except Exception as exc:
        if log_dir is not None:
            append_update_log(log_dir, f"自动替换失败：{exc}")
        try:
            staged.unlink(missing_ok=True)
        except OSError:
            pass
        if launch and can_restart and target.is_file():
            try:
                _spawn_detached([str(target)], str(target.parent))
            except OSError:
                pass
        return False


def apply_update_helper_cli(argv: list[str]) -> int:
    """新版 EXE 的 ``--apply-update`` 入口；不加载 Qt 窗口。"""
    try:
        if len(argv) < 4 or argv[1] != APPLY_UPDATE_FLAG:
            return 2
        old_pid = int(argv[2])
        target = Path(argv[3])
        source = Path(argv[4]) if len(argv) >= 5 else Path(sys.executable)
    except Exception:
        return 2
    ok = apply_update(
        source,
        target,
        old_pid,
        wait_old=True,
        launch=True,
        log_dir=target.parent / "用户数据",
    )
    return 0 if ok else 1
