"""Case 与批次执行结果类型定义。"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import List, Optional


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
    STOP_VISUAL = "stop_visual"
    CLOSE_SIM = "close_sim"
    CLEANUP = "cleanup"


@dataclass
class CaseResult:
    """单个 case 的执行结果。"""

    case_id: str
    status: CaseStatus
    phase: Optional[Phase] = None
    error: Optional[str] = None


@dataclass
class BatchResult:
    """整个批次的执行结果。"""

    results: List[CaseResult] = field(default_factory=list)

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
