"""Case 与批次执行结果类型定义。"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import List, Optional


REPORT_HEADERS = [
    "case id",
    "target north",
    "target up",
    "target east",
    "time scale",
    "explosion distance",
    "csv path",
]


class CaseStatus(enum.Enum):
    """单个 case 的执行结果状态。"""

    PASSED = "passed"
    FAILED = "failed"
    ABORTED = "aborted"
    SKIPPED = "skipped"


class Phase(enum.Enum):
    """case 执行过程中的阶段标识，用于定位失败点。"""

    PREPARE = "prepare"
    START_VISUAL = "start_visual"
    START_SIM = "start_sim"
    WAIT_RUNNING = "wait_running"
    WAIT_ENDED = "wait_ended"
    WAIT_TEST_RESULT = "wait_test_result"
    STOP_VISUAL = "stop_visual"
    CLOSE_SIM = "close_sim"
    CLEANUP = "cleanup"


@dataclass
class CaseResult:
    """单个 case 的执行结果。"""

    case_id: str
    target_north: str
    target_up: str
    target_east: str
    time_scale: str
    status: CaseStatus
    phase: Optional[Phase] = None
    error: Optional[str] = None
    explosion_distance: Optional[float] = None
    csv_path: Optional[str] = None

    def to_report_row(self) -> List[str]:
        """将 case 结果转换为导出行。"""
        return [
            self.case_id,
            self.target_north,
            self.target_up,
            self.target_east,
            self.time_scale,
            "" if self.explosion_distance is None else format(self.explosion_distance, "g"),
            self.csv_path or "",
        ]


@dataclass
class BatchResult:
    """整个批次的执行结果。"""

    results: List[CaseResult] = field(default_factory=list)
    result_csv_path: Optional[str] = None

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.status == CaseStatus.PASSED)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.status == CaseStatus.FAILED)

    @property
    def aborted(self) -> int:
        return sum(1 for r in self.results if r.status == CaseStatus.ABORTED)

    @property
    def skipped(self) -> int:
        return sum(1 for r in self.results if r.status == CaseStatus.SKIPPED)

    @property
    def all_passed(self) -> bool:
        return all(r.status == CaseStatus.PASSED for r in self.results)

    def report_rows(self) -> List[List[str]]:
        """返回结果表/CSV 的所有数据行。"""
        return [result.to_report_row() for result in self.results]
