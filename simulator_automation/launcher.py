"""仿真程序进程启动与窗口管理。

职责:
- 启动仿真程序子进程
- 轮询等待标题为 ``Widget`` 的主窗口出现
- 激活 / 重激活主窗口到前台
- 检测前台窗口是否仍为主窗口
- 关闭由本次会话启动的仿真程序实例
"""

from __future__ import annotations

import logging
import subprocess
import time
from typing import Optional

import win32con
import win32gui

logger = logging.getLogger(__name__)

MAIN_WINDOW_TITLE = "Widget"
WINDOW_WAIT_TIMEOUT_S = 2.0
WINDOW_POLL_INTERVAL_S = 0.1


# ---------------------------------------------------------------------------
# 进程启动
# ---------------------------------------------------------------------------

def launch_process(exe_path: str) -> subprocess.Popen:
    """启动仿真程序并返回 Popen 对象。"""
    logger.info("启动仿真程序: %s", exe_path)
    proc = subprocess.Popen([exe_path])
    logger.info("进程已启动, PID=%d", proc.pid)
    return proc


# ---------------------------------------------------------------------------
# 窗口查找
# ---------------------------------------------------------------------------

def _find_window_by_title(title: str) -> Optional[int]:
    """按精确标题查找顶层窗口，返回 HWND 或 None。"""
    result: Optional[int] = None

    def _enum_callback(hwnd: int, _: None) -> bool:
        nonlocal result
        if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd) == title:
            result = hwnd
            return False
        return True

    win32gui.EnumWindows(_enum_callback, None)
    return result


def wait_for_main_window(
    timeout: float = WINDOW_WAIT_TIMEOUT_S,
    poll_interval: float = WINDOW_POLL_INTERVAL_S,
) -> int:
    """轮询等待主窗口出现，返回 HWND。超时则抛出 TimeoutError。"""
    logger.info("等待主窗口 [%s] 出现 (超时 %.1fs) ...", MAIN_WINDOW_TITLE, timeout)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hwnd = _find_window_by_title(MAIN_WINDOW_TITLE)
        if hwnd is not None:
            logger.info("主窗口已就绪, HWND=0x%08X", hwnd)
            return hwnd
        time.sleep(poll_interval)
    raise TimeoutError(
        f"在 {timeout}s 内未检测到标题为 '{MAIN_WINDOW_TITLE}' 的窗口"
    )


# ---------------------------------------------------------------------------
# 窗口激活
# ---------------------------------------------------------------------------

def activate_window(hwnd: int) -> None:
    """将指定窗口激活到前台。

    依次尝试 SetForegroundWindow → 若失败则通过 AttachThreadInput
    辅助切换，覆盖 Windows 前台窗口锁定限制。
    """
    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        _force_foreground(hwnd)

    time.sleep(0.05)
    logger.info("窗口已激活到前台, HWND=0x%08X", hwnd)


def _force_foreground(hwnd: int) -> None:
    """通过 AttachThreadInput 强制激活前台窗口。"""
    import ctypes

    user32 = ctypes.windll.user32
    current_thread = user32.GetCurrentThreadId()
    fg_hwnd = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg_hwnd, None)

    if current_thread != fg_thread:
        user32.AttachThreadInput(fg_thread, current_thread, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(fg_thread, current_thread, False)
    else:
        user32.SetForegroundWindow(hwnd)


# ---------------------------------------------------------------------------
# 前台窗口检测
# ---------------------------------------------------------------------------

def is_foreground(hwnd: int) -> bool:
    """检查指定窗口是否为当前前台窗口。"""
    return win32gui.GetForegroundWindow() == hwnd


def ensure_foreground(hwnd: int, context: str = "") -> None:
    """确保主窗口处于前台，否则尝试重新激活。失败则抛出 RuntimeError。"""
    if is_foreground(hwnd):
        return
    logger.warning("主窗口不在前台%s，尝试重新激活 ...", f" ({context})" if context else "")
    activate_window(hwnd)
    time.sleep(0.1)
    if not is_foreground(hwnd):
        raise RuntimeError(
            f"无法将主窗口重新激活到前台{f' ({context})' if context else ''}"
        )


# ---------------------------------------------------------------------------
# 进程存活与窗口有效性
# ---------------------------------------------------------------------------

def is_process_alive(pid: int) -> bool:
    """检查进程是否仍在运行。"""
    import ctypes
    import ctypes.wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259

    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, pid,
    )
    if not handle:
        return False
    try:
        exit_code = ctypes.wintypes.DWORD()
        if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            return exit_code.value == STILL_ACTIVE
        return False
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def is_window_valid(hwnd: int) -> bool:
    """检查窗口句柄是否仍然有效且可见。"""
    return bool(win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd))


# ---------------------------------------------------------------------------
# 进程关闭
# ---------------------------------------------------------------------------

CLOSE_TIMEOUT_S = 5.0

def close_process(pid: int, hwnd: int, timeout: float = CLOSE_TIMEOUT_S) -> None:
    """关闭指定会话的仿真程序实例。

    策略：先温和关闭（发送 WM_CLOSE），超时后强制终止。
    """
    import ctypes

    if not is_process_alive(pid):
        logger.info("进程 PID=%d 已不在运行", pid)
        return

    if is_window_valid(hwnd):
        logger.info("向窗口 HWND=0x%08X 发送 WM_CLOSE ...", hwnd)
        try:
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        except Exception as exc:
            logger.warning("发送 WM_CLOSE 失败: %s，将尝试强制终止", exc)

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not is_process_alive(pid):
                logger.info("进程 PID=%d 已正常退出", pid)
                return
            time.sleep(0.2)

        logger.warning("温和关闭超时 (%.1fs)，强制终止进程 PID=%d ...", timeout, pid)

    PROCESS_TERMINATE = 0x0001
    handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if handle:
        try:
            ctypes.windll.kernel32.TerminateProcess(handle, 1)
            logger.info("已强制终止进程 PID=%d", pid)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        logger.warning("无法打开进程 PID=%d 进行终止（可能已退出）", pid)
