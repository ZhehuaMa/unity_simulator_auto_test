"""批次调度配置加载与校验。

配置文件为 JSON 格式，顶层包含视景程序连接信息、仿真程序路径和有序 case 列表。
"""

from __future__ import annotations

import json
import ntpath
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


_CASE_REQUIRED_FIELDS: List[str] = [
    "case_id",
    "time_scale",
    "target_north",
    "target_up",
    "target_east",
]

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 50002
DEFAULT_RUNNING_TIMEOUT_SEC = 300.0
DEFAULT_ENDED_TIMEOUT_SEC = 300.0


@dataclass(frozen=True)
class CaseConfig:
    """单个测试用例的配置。"""

    case_id: str
    time_scale: str
    target_north: str
    target_up: str
    target_east: str
    running_timeout_sec: Optional[float] = None
    ended_timeout_sec: Optional[float] = None


@dataclass(frozen=True)
class BatchConfig:
    """整个批次的配置。"""

    host: str
    port: int
    sim_program_path: str
    running_timeout_sec: float
    ended_timeout_sec: float
    cases: List[CaseConfig]

    def effective_running_timeout(self, case: CaseConfig) -> float:
        if case.running_timeout_sec is not None:
            return case.running_timeout_sec
        return self.running_timeout_sec

    def effective_ended_timeout(self, case: CaseConfig) -> float:
        if case.ended_timeout_sec is not None:
            return case.ended_timeout_sec
        return self.ended_timeout_sec


def _validate_case(data: Dict[str, Any], index: int) -> None:
    """校验单个 case 字典，缺少必填项时抛出 ValueError。"""
    missing = [f for f in _CASE_REQUIRED_FIELDS if f not in data or not str(data[f]).strip()]
    if missing:
        raise ValueError(f"cases[{index}] 缺少必填项: {', '.join(missing)}")


def _parse_case(data: Dict[str, Any]) -> CaseConfig:
    return CaseConfig(
        case_id=str(data["case_id"]),
        time_scale=str(data["time_scale"]),
        target_north=str(data["target_north"]),
        target_up=str(data["target_up"]),
        target_east=str(data["target_east"]),
        running_timeout_sec=data.get("running_timeout_sec"),
        ended_timeout_sec=data.get("ended_timeout_sec"),
    )


def load_batch_config(path: str) -> BatchConfig:
    """从 JSON 文件加载并校验批次配置。

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: 配置格式不合法。
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(f"配置文件不存在: {path}")

    with open(path, "r", encoding="utf-8") as fh:
        data: Dict[str, Any] = json.load(fh)

    if "sim_program_path" not in data or not str(data["sim_program_path"]).strip():
        raise ValueError("配置缺少必填项: sim_program_path")

    sim_path = str(data["sim_program_path"])
    if not (os.path.isabs(sim_path) or ntpath.isabs(sim_path)):
        raise ValueError(f"sim_program_path 必须是绝对路径，当前值: {sim_path}")

    cases_raw = data.get("cases")
    if not isinstance(cases_raw, list) or len(cases_raw) == 0:
        raise ValueError("配置 cases 必须是非空数组")

    seen_ids: set = set()
    cases: List[CaseConfig] = []
    for idx, case_data in enumerate(cases_raw):
        _validate_case(case_data, idx)
        cid = str(case_data["case_id"])
        if cid in seen_ids:
            raise ValueError(f"cases[{idx}] 的 case_id '{cid}' 重复")
        seen_ids.add(cid)
        cases.append(_parse_case(case_data))

    return BatchConfig(
        host=str(data.get("host", DEFAULT_HOST)),
        port=int(data.get("port", DEFAULT_PORT)),
        sim_program_path=sim_path,
        running_timeout_sec=float(data.get("running_timeout_sec", DEFAULT_RUNNING_TIMEOUT_SEC)),
        ended_timeout_sec=float(data.get("ended_timeout_sec", DEFAULT_ENDED_TIMEOUT_SEC)),
        cases=cases,
    )
