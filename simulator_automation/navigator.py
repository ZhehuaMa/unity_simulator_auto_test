"""键盘导航执行器。

根据 steps.py 中的导航定义，依次通过 Tab / Shift+Tab 遍历控件并执行写值、按键或跳过操作。
所有按键通过 pyautogui 发送到当前前台窗口。
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Dict, Optional

import pyautogui

from .steps import Action, NavStep

logger = logging.getLogger(__name__)

# pyautogui 全局设置：关闭自带的 pause，由本模块自行控制节奏
pyautogui.PAUSE = 0

# ---------------------------------------------------------------------------
# 时间常量
# ---------------------------------------------------------------------------
TAB_DELAY_S = 0.05          # 每次 Tab 后的最小等待
WRITE_PRE_DELAY_S = 0.03    # 写值前的短暂等待
WRITE_POST_DELAY_S = 0.05   # 写值后、Tab 前的短暂等待
PRESS_POST_DELAY_S = 0.5    # 关键按钮 Space 触发后的等待
TYPE_INTERVAL_S = 0.02      # pyautogui.write 每字符间隔


# ---------------------------------------------------------------------------
# 基础按键动作
# ---------------------------------------------------------------------------

def send_tab() -> None:
    """发送一次 Tab 并等待。"""
    pyautogui.press("tab")
    time.sleep(TAB_DELAY_S)


def send_backtab() -> None:
    """发送一次 Shift+Tab 并等待。"""
    pyautogui.hotkey("shift", "tab")
    time.sleep(TAB_DELAY_S)


def write_value(value: str) -> None:
    """全选当前输入框内容后输入新值 (Ctrl+A → 输入)。"""
    time.sleep(WRITE_PRE_DELAY_S)
    pyautogui.hotkey("ctrl", "a")
    time.sleep(WRITE_PRE_DELAY_S)
    pyautogui.typewrite(value, interval=TYPE_INTERVAL_S)
    time.sleep(WRITE_POST_DELAY_S)


def press_space() -> None:
    """按下 Space 触发按钮。"""
    pyautogui.press("space")


# ---------------------------------------------------------------------------
# 单步执行
# ---------------------------------------------------------------------------

def execute_step(
    step: NavStep,
    params: Dict[str, str],
    ensure_foreground_fn: Optional[Callable[[str], None]] = None,
) -> None:
    """执行单个导航步骤。

    Args:
        step: 导航步骤定义。
        params: case 参数字典 (param_key → value)。
        ensure_foreground_fn: 签名 (context: str) -> None，
            用于在关键步骤前确认窗口仍在前台。
    """
    if step.action == Action.WRITE:
        value = params.get(step.param_key or "", "")
        if not value:
            raise ValueError(f"参数 '{step.param_key}' 的值为空，无法写入 [{step.label}]")
        logger.info("  [写入] %s ← %s", step.label, value)
        write_value(value)
        if step.advance:
            send_tab()

    elif step.action == Action.PRESS:
        if step.critical and ensure_foreground_fn is not None:
            ensure_foreground_fn(step.label)
        logger.info("  [触发] %s (Space)", step.label)
        press_space()
        if step.critical:
            logger.info("  等待 %.1fs ...", PRESS_POST_DELAY_S)
            time.sleep(PRESS_POST_DELAY_S)
        if step.advance:
            send_tab()

    elif step.action == Action.SKIP:
        logger.debug("  [跳过] %s", step.label)
        if step.advance:
            send_tab()

    elif step.action == Action.BACKTAB:
        logger.info("  [回退] %s (Shift+Tab)", step.label)
        send_backtab()

    else:
        raise ValueError(f"不支持的导航动作: {step.action}")
