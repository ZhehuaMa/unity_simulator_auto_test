"""仿真自动化三阶段执行编排。

提供 prepare / start / close 三个独立阶段函数，
以及兼容旧行为的 run_single_case（内部复用 prepare + start）。
"""

from __future__ import annotations

import logging
import subprocess
from functools import partial
from typing import Dict, List, Tuple

from .config import AutomationConfig
from .launcher import (
    activate_window,
    close_process,
    ensure_foreground,
    is_process_alive,
    is_window_valid,
    launch_process,
    wait_for_main_window,
)
from .navigator import execute_step
from .session import (
    PHASE_CLOSED,
    PHASE_PREPARED,
    PHASE_STARTED,
    SessionError,
    create_session,
    load_session,
    save_session,
    validate_phase,
)
from .steps import PREPARE_STEPS, START_STEP, NavStep

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 可复用核心函数
# ---------------------------------------------------------------------------

def _launch_and_activate(exe_path: str) -> Tuple[subprocess.Popen, int]:
    """启动仿真程序、等待主窗口、激活窗口。

    Returns:
        (Popen 对象, 主窗口 HWND)。
    Raises:
        Exception: 启动失败。
        TimeoutError: 窗口等待超时。
        RuntimeError: 窗口激活失败。
    """
    proc = launch_process(exe_path)
    hwnd = wait_for_main_window()
    activate_window(hwnd)
    return proc, hwnd


def _run_navigation(
    hwnd: int,
    steps: List[NavStep],
    params: Dict[str, str],
) -> None:
    """按顺序执行一组导航步骤。

    Raises:
        Exception: 任一步骤执行失败。
    """
    ensure_fg = partial(ensure_foreground, hwnd)
    total = len(steps)
    for idx, step in enumerate(steps, 1):
        logger.info("步骤 %d/%d: %s [%s]", idx, total, step.label, step.action.value)
        execute_step(step, params, ensure_fg)


def _trigger_start(hwnd: int) -> None:
    """触发已聚焦的“仿真开始”按钮。"""
    logger.info("触发开始步骤: %s [%s]", START_STEP.label, START_STEP.action.value)
    execute_step(START_STEP, {}, partial(ensure_foreground, hwnd))


# ---------------------------------------------------------------------------
# prepare 阶段
# ---------------------------------------------------------------------------

def prepare(config: AutomationConfig, session_path: str, config_path: str = "") -> int:
    """prepare 阶段：启动仿真程序、填写参数、聚焦到"仿真开始"按钮。

    完成后将会话状态保存到 *session_path*，phase 标记为 ``prepared``。

    Args:
        config:       已加载的自动化配置。
        session_path: 会话文件输出路径。
        config_path:  原始配置文件路径（写入会话，供诊断用）。

    Returns:
        0 成功，1 失败。
    """
    params: Dict[str, str] = config.as_params()
    logger.info("===== prepare 阶段开始 =====")
    logger.info("会话路径: %s", session_path)
    logger.info("参数: %s", params)

    # 1. 启动仿真程序并等待窗口
    try:
        proc, hwnd = _launch_and_activate(config.sim_program_path)
    except TimeoutError as exc:
        logger.error("prepare 失败 - 主窗口等待超时: %s", exc)
        return 1
    except Exception as exc:
        logger.error("prepare 失败 - 启动/激活异常: %s", exc)
        return 1

    logger.info("仿真程序启动成功, PID=%d, HWND=0x%08X", proc.pid, hwnd)
    logger.info("主窗口就绪")

    # 2. 执行 PREPARE_STEPS（窗口激活后首个焦点已在“串口选择”上）
    logger.info("参数填写开始")
    try:
        _run_navigation(hwnd, PREPARE_STEPS, params)
    except Exception as exc:
        logger.error("prepare 失败 - 导航执行异常: %s", exc)
        return 1

    logger.info("prepare 导航完成，焦点已回退并停留在'仿真开始'按钮上")

    # 4. 保存会话
    session = create_session(
        pid=proc.pid,
        hwnd=hwnd,
        phase=PHASE_PREPARED,
        config_path=config_path,
    )
    try:
        save_session(session, session_path)
    except Exception as exc:
        logger.error("prepare 失败 - 会话保存异常: %s", exc)
        return 1

    logger.info("===== prepare 阶段成功 =====")
    logger.info("会话已保存: %s (phase=%s)", session_path, PHASE_PREPARED)
    return 0


# ---------------------------------------------------------------------------
# start 阶段
# ---------------------------------------------------------------------------

def start(session_path: str) -> int:
    """start 阶段：读取会话、激活窗口、触发"仿真开始"按钮。

    Returns:
        0 成功，1 失败。
    """
    logger.info("===== start 阶段开始 =====")
    logger.info("会话文件: %s", session_path)

    # 1. 加载并校验会话
    try:
        session = load_session(session_path)
        validate_phase(session, PHASE_PREPARED)
    except SessionError as exc:
        logger.error("start 失败 - 会话校验不通过: %s", exc)
        return 1

    pid, hwnd = session.pid, session.hwnd

    # 2. 校验进程和窗口仍然有效
    if not is_process_alive(pid):
        logger.error("start 失败 - 进程 PID=%d 已不在运行", pid)
        return 1
    if not is_window_valid(hwnd):
        logger.error("start 失败 - 窗口 HWND=0x%08X 已失效", hwnd)
        return 1

    # 3. 重新激活窗口到前台
    try:
        ensure_foreground(hwnd, context="仿真开始按钮")
    except RuntimeError as exc:
        logger.error("start 失败 - 窗口激活异常: %s", exc)
        return 1

    # 4. 触发"仿真开始"按钮
    try:
        _trigger_start(hwnd)
    except Exception as exc:
        logger.error("start 失败 - 开始按钮触发异常: %s", exc)
        return 1

    # 5. 更新会话状态
    session.phase = PHASE_STARTED
    try:
        save_session(session, session_path)
    except Exception as exc:
        logger.error("start 警告 - 会话更新失败: %s", exc)

    logger.info("===== start 阶段成功 =====")
    return 0


# ---------------------------------------------------------------------------
# close 阶段
# ---------------------------------------------------------------------------

def close(session_path: str) -> int:
    """close 阶段：读取会话、关闭仿真程序进程。

    Returns:
        0 成功，1 失败。
    """
    logger.info("===== close 阶段开始 =====")
    logger.info("会话文件: %s", session_path)

    # 1. 加载会话（允许 prepared 或 started 阶段）
    try:
        session = load_session(session_path)
    except SessionError as exc:
        logger.error("close 失败 - 会话加载不通过: %s", exc)
        return 1

    if session.phase == PHASE_CLOSED:
        logger.info("会话已处于 closed 状态，无需操作")
        return 0

    if session.phase not in (PHASE_PREPARED, PHASE_STARTED):
        logger.error("close 失败 - 会话阶段不合法: '%s'", session.phase)
        return 1

    pid, hwnd = session.pid, session.hwnd

    # 2. 关闭进程
    try:
        close_process(pid, hwnd)
    except Exception as exc:
        logger.error("close 失败 - 进程关闭异常: %s", exc)
        return 1

    # 3. 更新会话状态
    session.phase = PHASE_CLOSED
    try:
        save_session(session, session_path)
    except Exception as exc:
        logger.error("close 警告 - 会话更新失败: %s", exc)

    logger.info("===== close 阶段成功 =====")
    return 0


# ---------------------------------------------------------------------------
# 兼容入口
# ---------------------------------------------------------------------------

def run_single_case(config: AutomationConfig) -> int:
    """兼容入口：内部依次调用 prepare + start，行为等价于改造前的单次执行。

    Returns:
        0 成功，1 失败。
    """
    params: Dict[str, str] = config.as_params()
    logger.info("===== 开始单 case 执行（兼容模式）=====")
    logger.info("参数: %s", params)

    # 1. 启动仿真程序
    try:
        proc, hwnd = _launch_and_activate(config.sim_program_path)
    except TimeoutError as exc:
        logger.error("仿真程序启动失败 - 主窗口等待超时: %s", exc)
        return 1
    except Exception as exc:
        logger.error("仿真程序启动失败: %s", exc)
        return 1

    logger.info("仿真程序启动成功, PID=%d, HWND=0x%08X", proc.pid, hwnd)
    logger.info("主窗口就绪")

    # 2. 复用 prepare 导航（窗口激活后首个焦点已在“串口选择”上）
    logger.info("参数填写开始")
    try:
        _run_navigation(hwnd, PREPARE_STEPS, params)
    except Exception as exc:
        logger.error("兼容模式失败 - prepare 导航执行异常: %s", exc)
        return 1

    # 3. 复用 start 触发
    try:
        _trigger_start(hwnd)
    except Exception as exc:
        logger.error("兼容模式失败 - 开始按钮触发异常: %s", exc)
        return 1

    logger.info("===== 单 case 执行成功（兼容模式）=====")
    return 0
