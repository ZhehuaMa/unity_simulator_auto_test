"""批次串行调度与结果汇总。

按配置顺序逐个执行 case，不并发、不重排。
单个 case 失败后根据环境恢复情况决定是否继续后续 case。
"""

from __future__ import annotations

import csv
import logging
import os
from datetime import datetime
from typing import List, Optional

from .case_runner import run_case
from .config import BatchConfig
from .result import BatchResult, CaseResult, CaseStatus, REPORT_HEADERS

logger = logging.getLogger(__name__)


def _build_result_csv_path(output_dir: Optional[str] = None) -> str:
    """返回本轮批次结果 CSV 的绝对路径。"""
    base_dir = os.path.abspath(output_dir or os.getcwd())
    filename = f"automation_scheduler_results_{datetime.now():%Y%m%d_%H%M%S}.csv"
    return os.path.join(base_dir, filename)


def append_result_csv_row(path: str, result: CaseResult) -> None:
    """以追加方式写入单个 case 结果，必要时补写表头。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    need_header = not os.path.exists(path) or os.path.getsize(path) == 0

    with open(path, "a", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        if need_header:
            writer.writerow(REPORT_HEADERS)
        writer.writerow(result.to_report_row())


def run_batch(config: BatchConfig) -> BatchResult:
    """按配置顺序串行执行全部 case，返回批次结果。"""
    batch = BatchResult(result_csv_path=_build_result_csv_path())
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
            result = CaseResult(
                case_id=case.case_id,
                target_north=case.target_north,
                target_up=case.target_up,
                target_east=case.target_east,
                time_scale=case.time_scale,
                status=CaseStatus.SKIPPED,
            )
            batch.results.append(result)
            append_result_csv_row(batch.result_csv_path, result)
            continue

        logger.info("[%d/%d] 执行 case: %s", idx, total, case.case_id)
        result = run_case(config, case)
        batch.results.append(result)
        append_result_csv_row(batch.result_csv_path, result)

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


def _render_results_table(batch: BatchResult) -> str:
    """将批次结果渲染为 ASCII 表格。"""
    rows = [REPORT_HEADERS] + batch.report_rows()
    widths: List[int] = [0] * len(REPORT_HEADERS)

    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    border = "+-" + "-+-".join("-" * width for width in widths) + "-+"

    def _format_row(row: List[str]) -> str:
        cells = [
            f"{cell:<{widths[idx]}}"
            for idx, cell in enumerate(row)
        ]
        return "| " + " | ".join(cells) + " |"

    table_lines = [border, _format_row(REPORT_HEADERS), border]
    table_lines.extend(_format_row(row) for row in batch.report_rows())
    table_lines.append(border)
    return "\n".join(table_lines)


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

    print("结果明细表")
    print(_render_results_table(batch))
    print()
    print(f"CSV 汇总文件: {batch.result_csv_path or ''}")
    print()
