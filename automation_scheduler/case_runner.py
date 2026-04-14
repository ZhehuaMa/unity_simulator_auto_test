"""单个 case 的执行时序与清理逻辑。

按 prepare → Start 视景 → start 仿真 → 等待 Running/Ended → Stop → close
的固定顺序编排，并在失败时尝试清理环境。
"""

from __future__ import annotations

import logging
import os
import tempfile
from typing import Optional

from simulator_automation.config import AutomationConfig
from simulator_automation.runner import close as sim_close
from simulator_automation.runner import prepare as sim_prepare
from simulator_automation.runner import start as sim_start

from .config import BatchConfig, CaseConfig
from .result import CaseResult, CaseStatus, Phase
from .visual_client import (
    CommandFailedError,
    ConnectionFailedError,
    StateTimeoutError,
    TestResultFormatError,
    TestResultTimeoutError,
    VisualClient,
    VisualClientError,
)

logger = logging.getLogger(__name__)


def _make_session_path(case_id: str) -> str:
    """为每个 case 生成独立的 session 文件路径。"""
    safe_id = case_id.replace("/", "_").replace("\\", "_")
    return os.path.join(tempfile.gettempdir(), f"scheduler_session_{safe_id}.json")


def _build_sim_config(batch: BatchConfig, case: CaseConfig) -> AutomationConfig:
    """将调度器配置映射为 simulator_automation 的 AutomationConfig。"""
    return AutomationConfig(
        sim_program_path=batch.sim_program_path,
        time_scale=case.time_scale,
        target_north=case.target_north,
        target_up=case.target_up,
        target_east=case.target_east,
    )


def _build_case_result(
    case: CaseConfig,
    status: CaseStatus,
    phase: Optional[Phase] = None,
    error: Optional[str] = None,
    explosion_distance: Optional[float] = None,
    csv_path: Optional[str] = None,
) -> CaseResult:
    """基于 case 配置构造结果对象，保留测试参数快照。"""
    return CaseResult(
        case_id=case.case_id,
        target_north=case.target_north,
        target_up=case.target_up,
        target_east=case.target_east,
        time_scale=case.time_scale,
        status=status,
        phase=phase,
        error=error,
        explosion_distance=explosion_distance,
        csv_path=csv_path,
    )


def _cleanup(
    client: Optional[VisualClient],
    session_path: Optional[str],
    has_session: bool,
) -> bool:
    """失败后尝试清理：Stop 视景 + close 仿真。

    Returns:
        True 表示环境已恢复，可继续下一 case；False 表示恢复失败。
    """
    ok = True

    if client is not None and client.connected:
        try:
            state = client.query_state()
            if state != "Home":
                logger.info("[清理] 视景程序状态: %s，尝试 Stop", state)
                result_state = client.stop()
                logger.info("[清理] 视景程序已恢复到 %s", result_state)
        except VisualClientError as exc:
            logger.warning("[清理] 视景程序恢复失败: %s", exc)
            ok = False
        except Exception as exc:
            logger.warning("[清理] 视景程序恢复异常: %s", exc)
            ok = False

    if has_session and session_path:
        try:
            ret = sim_close(session_path)
            if ret != 0:
                logger.warning("[清理] 仿真程序关闭返回非零: %d", ret)
                ok = False
            else:
                logger.info("[清理] 仿真程序已关闭")
        except Exception as exc:
            logger.warning("[清理] 仿真程序关闭异常: %s", exc)
            ok = False

    return ok


def run_case(batch: BatchConfig, case: CaseConfig) -> CaseResult:
    """执行单个 case 的完整流程。

    Returns:
        CaseResult 描述本次执行结果。
    """
    case_id = case.case_id
    logger.info("══════════════════════════════════════")
    logger.info("开始执行 case: %s", case_id)
    logger.info("══════════════════════════════════════")

    client: Optional[VisualClient] = None
    session_path = _make_session_path(case_id)
    has_session = False
    sim_config = _build_sim_config(batch, case)

    running_timeout = batch.effective_running_timeout(case)
    ended_timeout = batch.effective_ended_timeout(case)

    try:
        # --- 连接视景程序并确保 Home ---
        client = VisualClient(batch.host, batch.port)
        client.connect()
        client.ensure_home()

        # --- prepare: 启动仿真程序、填写参数 ---
        logger.info("[%s] prepare 阶段", case_id)
        ret = sim_prepare(sim_config, session_path)
        if ret != 0:
            return _fail(case_id, Phase.PREPARE, "sim_prepare 返回非零",
                         client, session_path, False, case)
        has_session = True

        # --- Start 视景程序 ---
        logger.info("[%s] Start 视景程序", case_id)
        try:
            state = client.start()
            logger.info("[%s] Start 响应状态: %s", case_id, state)
        except CommandFailedError as exc:
            return _fail(case_id, Phase.START_VISUAL, str(exc),
                         client, session_path, has_session, case)

        # --- start 仿真程序 ---
        logger.info("[%s] start 仿真程序", case_id)
        ret = sim_start(session_path)
        if ret != 0:
            return _fail(case_id, Phase.START_SIM, "sim_start 返回非零",
                         client, session_path, has_session, case)

        # --- 等待 Running ---
        logger.info("[%s] 等待 Running (超时 %.0fs)", case_id, running_timeout)
        try:
            client.wait_for_state("Running", timeout=running_timeout)
        except StateTimeoutError as exc:
            return _fail(case_id, Phase.WAIT_RUNNING, str(exc),
                         client, session_path, has_session, case)

        # --- 等待 Ended ---
        logger.info("[%s] 等待 Ended (超时 %.0fs)", case_id, ended_timeout)
        try:
            client.wait_for_state("Ended", timeout=ended_timeout)
        except StateTimeoutError as exc:
            return _fail(case_id, Phase.WAIT_ENDED, str(exc),
                         client, session_path, has_session, case)

        # --- 接收测试结果 ---
        logger.info("[%s] 等待 testResult", case_id)
        try:
            test_result = client.wait_for_test_result()
        except (TestResultTimeoutError, TestResultFormatError) as exc:
            return _fail(case_id, Phase.WAIT_TEST_RESULT, str(exc),
                         client, session_path, has_session, case)

        # --- Stop 视景程序 ---
        logger.info("[%s] Stop 视景程序", case_id)
        try:
            state = client.stop()
            logger.info("[%s] Stop 响应状态: %s", case_id, state)
        except CommandFailedError as exc:
            return _fail(case_id, Phase.STOP_VISUAL, str(exc),
                         client, session_path, has_session, case)

        # --- close 仿真程序 ---
        logger.info("[%s] close 仿真程序", case_id)
        ret = sim_close(session_path)
        if ret != 0:
            return _fail(case_id, Phase.CLOSE_SIM, "sim_close 返回非零",
                         client, session_path, False, case)
        has_session = False

        logger.info("[%s] ✓ case 执行成功", case_id)
        return _build_case_result(
            case,
            CaseStatus.PASSED,
            explosion_distance=test_result.distance_at_explosion,
            csv_path=test_result.csv_path,
        )

    except ConnectionFailedError as exc:
        logger.error("[%s] 连接失败: %s", case_id, exc)
        _cleanup(None, session_path, has_session)
        return _build_case_result(case, CaseStatus.ABORTED, error=str(exc))
    except Exception as exc:
        logger.error("[%s] 未预期异常: %s", case_id, exc, exc_info=True)
        cleaned = _cleanup(client, session_path, has_session)
        return _build_case_result(
            case,
            CaseStatus.FAILED if cleaned else CaseStatus.ABORTED,
            error=str(exc),
        )
    finally:
        if client is not None:
            client.close()


def _fail(
    case_id: str,
    phase: Phase,
    error: str,
    client: Optional[VisualClient],
    session_path: str,
    has_session: bool,
    case: CaseConfig,
) -> CaseResult:
    """记录阶段失败，尝试清理，返回 CaseResult。"""
    logger.error("[%s] %s 阶段失败: %s", case_id, phase.value, error)
    cleaned = _cleanup(client, session_path, has_session)
    return _build_case_result(
        case,
        CaseStatus.FAILED if cleaned else CaseStatus.ABORTED,
        phase=phase,
        error=error,
    )
