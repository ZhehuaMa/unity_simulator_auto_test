"""批次串行调度与结果汇总。

按配置顺序逐个执行 case，不并发、不重排。
单个 case 失败后根据环境恢复情况决定是否继续后续 case。
"""

from __future__ import annotations

import logging

from .case_runner import run_case
from .config import BatchConfig
from .result import BatchResult, CaseResult, CaseStatus

logger = logging.getLogger(__name__)


def run_batch(config: BatchConfig) -> BatchResult:
    """按配置顺序串行执行全部 case，返回批次结果。"""
    batch = BatchResult()
    total = len(config.cases)
    aborted = False

    logger.info("════════════════════════════════════════")
    logger.info("批次调度开始: 共 %d 个 case", total)
    logger.info("视景程序: %s:%d", config.host, config.port)
    logger.info("仿真程序: %s", config.sim_program_path)
    logger.info("════════════════════════════════════════")

    for idx, case in enumerate(config.cases, 1):
        if aborted:
            logger.info("[%d/%d] 跳过 case %s（批次已中止）", idx, total, case.case_id)
            batch.results.append(CaseResult(
                case_id=case.case_id,
                status=CaseStatus.SKIPPED,
            ))
            continue

        logger.info("[%d/%d] 执行 case: %s", idx, total, case.case_id)
        result = run_case(config, case)
        batch.results.append(result)

        if result.status == CaseStatus.PASSED:
            logger.info("[%d/%d] case %s: PASSED", idx, total, case.case_id)
        elif result.status == CaseStatus.FAILED:
            logger.warning(
                "[%d/%d] case %s: FAILED (阶段: %s, 错误: %s)",
                idx, total, case.case_id,
                result.phase.value if result.phase else "N/A",
                result.error or "N/A",
            )
        elif result.status == CaseStatus.ABORTED:
            logger.error(
                "[%d/%d] case %s: ABORTED (阶段: %s, 错误: %s) — 后续 case 将跳过",
                idx, total, case.case_id,
                result.phase.value if result.phase else "N/A",
                result.error or "N/A",
            )
            aborted = True

    return batch


def print_summary(batch: BatchResult) -> None:
    """将批次汇总结果打印到标准输出。"""
    print()
    print("════════════════════════════════════════")
    print("  批次执行汇总")
    print("════════════════════════════════════════")
    print()

    status_symbol = {
        CaseStatus.PASSED: "✓",
        CaseStatus.FAILED: "✗",
        CaseStatus.ABORTED: "!",
        CaseStatus.SKIPPED: "-",
    }

    for r in batch.results:
        symbol = status_symbol.get(r.status, "?")
        line = f"  {symbol} [{r.status.value:>7s}] {r.case_id}"
        if r.error:
            line += f"  ({r.error})"
        print(line)

    print()
    print(f"  总计: {batch.total}  "
          f"通过: {batch.passed}  "
          f"失败: {batch.failed}  "
          f"中止: {batch.aborted}  "
          f"跳过: {batch.skipped}")
    print()

    if batch.all_passed:
        print("  结果: 全部通过 ✓")
    else:
        print("  结果: 存在失败或中止 ✗")

    print("════════════════════════════════════════")
    print()
