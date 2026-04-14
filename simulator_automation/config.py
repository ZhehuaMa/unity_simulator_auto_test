"""配置加载与校验。

配置文件为 JSON 格式，必须包含以下字段:
- sim_program_path: 仿真程序可执行文件路径
- time_scale:       时间膨胀倍数
- target_north:     目标北向位置
- target_up:        目标天向位置
- target_east:      目标东向位置
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List


_REQUIRED_FIELDS: List[str] = [
    "sim_program_path",
    "time_scale",
    "target_north",
    "target_up",
    "target_east",
]


@dataclass(frozen=True)
class AutomationConfig:
    """单次仿真自动化所需的全部配置。"""

    sim_program_path: str
    time_scale: str
    target_north: str
    target_up: str
    target_east: str

    def as_params(self) -> Dict[str, str]:
        """返回参数键值映射，键名与导航定义中的 param_key 对应。"""
        return {
            "time_scale": self.time_scale,
            "target_north": self.target_north,
            "target_up": self.target_up,
            "target_east": self.target_east,
        }


def _validate(data: Dict[str, Any]) -> None:
    """校验配置字典，缺少必填项时抛出 ValueError。"""
    missing = [f for f in _REQUIRED_FIELDS if f not in data or not str(data[f]).strip()]
    if missing:
        raise ValueError(f"配置缺少必填项: {', '.join(missing)}")

    path = str(data["sim_program_path"])
    if not os.path.isabs(path):
        raise ValueError(f"sim_program_path 必须是绝对路径，当前值: {path}")


def load_config(path: str) -> AutomationConfig:
    """从 JSON 文件加载并校验配置，返回 AutomationConfig。"""
    with open(path, "r", encoding="utf-8") as fh:
        data: Dict[str, Any] = json.load(fh)

    _validate(data)

    return AutomationConfig(
        sim_program_path=str(data["sim_program_path"]),
        time_scale=str(data["time_scale"]),
        target_north=str(data["target_north"]),
        target_up=str(data["target_up"]),
        target_east=str(data["target_east"]),
    )
