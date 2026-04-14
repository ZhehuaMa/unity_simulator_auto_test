"""会话状态管理。

在 prepare/start/close 三阶段之间通过 JSON 会话文件传递上下文，
使各阶段可以跨独立 Python 进程调用。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict


class SessionError(Exception):
    """会话校验失败。"""


PHASE_PREPARED = "prepared"
PHASE_STARTED = "started"
PHASE_CLOSED = "closed"

_VALID_PHASES = {PHASE_PREPARED, PHASE_STARTED, PHASE_CLOSED}

DEFAULT_SESSION_FILENAME = "sim_session.json"


@dataclass
class Session:
    """三阶段共用的会话数据。

    Attributes:
        pid:         prepare 启动的仿真程序进程 ID。
        hwnd:        主窗口句柄（整数）。
        phase:       当前阶段（prepared / started / closed）。
        config_path: 用于本次 prepare 的配置文件路径（诊断用）。
        created_at:  会话创建时间（ISO 8601）。
    """
    pid: int
    hwnd: int
    phase: str
    config_path: str
    created_at: str


def create_session(
    pid: int,
    hwnd: int,
    phase: str,
    config_path: str,
) -> Session:
    """创建新会话，自动填充 created_at。"""
    return Session(
        pid=pid,
        hwnd=hwnd,
        phase=phase,
        config_path=config_path,
        created_at=datetime.now(timezone.utc).isoformat(),
    )


def save_session(session: Session, path: str) -> None:
    """将会话状态序列化到 JSON 文件。"""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(asdict(session), fh, ensure_ascii=False, indent=2)


def load_session(path: str) -> Session:
    """从 JSON 文件加载会话，基础字段缺失时抛出 SessionError。"""
    if not os.path.isfile(path):
        raise SessionError(f"会话文件不存在: {path}")

    with open(path, "r", encoding="utf-8") as fh:
        data: Dict[str, Any] = json.load(fh)

    required = ("pid", "hwnd", "phase", "config_path", "created_at")
    missing = [k for k in required if k not in data]
    if missing:
        raise SessionError(f"会话文件缺少必要字段: {', '.join(missing)}")

    phase = str(data["phase"])
    if phase not in _VALID_PHASES:
        raise SessionError(
            f"会话阶段非法: '{phase}'（允许值: {', '.join(sorted(_VALID_PHASES))}）"
        )

    return Session(
        pid=int(data["pid"]),
        hwnd=int(data["hwnd"]),
        phase=phase,
        config_path=str(data["config_path"]),
        created_at=str(data["created_at"]),
    )


def validate_phase(session: Session, expected: str) -> None:
    """校验会话处于预期阶段，否则抛出 SessionError。"""
    if session.phase != expected:
        raise SessionError(
            f"会话阶段不匹配: 当前 '{session.phase}'，期望 '{expected}'"
        )
