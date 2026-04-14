"""视景程序自动化控制 TCP 客户端。

封装与视景程序自动化控制接口的通信，支持发送命令、接收响应/通知，
以及等待目标状态和初始状态恢复。
"""

from __future__ import annotations

import json
import logging
import socket
import time
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class VisualClientError(Exception):
    """视景程序控制客户端错误基类。"""


class ConnectionFailedError(VisualClientError):
    """连接失败。"""


class CommandFailedError(VisualClientError):
    """命令执行失败（success=false）。"""


class StateTimeoutError(VisualClientError):
    """等待目标状态超时。"""


class VisualClient:
    """视景程序自动化控制 TCP 客户端。"""

    def __init__(self, host: str, port: int, timeout: float = 30.0) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._buf = ""

    # -----------------------------------------------------------------------
    # 连接管理
    # -----------------------------------------------------------------------

    def connect(self) -> None:
        """建立 TCP 连接。

        Raises:
            ConnectionFailedError: 连接失败。
        """
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.settimeout(self._timeout)
            self._sock.connect((self._host, self._port))
            self._buf = ""
            logger.info("已连接视景程序 %s:%d", self._host, self._port)
        except OSError as exc:
            self._sock = None
            raise ConnectionFailedError(
                f"连接视景程序 {self._host}:{self._port} 失败: {exc}"
            ) from exc

    def close(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
            logger.info("视景程序连接已关闭")

    @property
    def connected(self) -> bool:
        return self._sock is not None

    # -----------------------------------------------------------------------
    # 底层收发
    # -----------------------------------------------------------------------

    def _send(self, cmd: str) -> None:
        payload = json.dumps({"cmd": cmd}) + "\n"
        self._sock.sendall(payload.encode("utf-8"))
        logger.debug(">>> %s", cmd)

    def _recv_message(self) -> Dict[str, Any]:
        """接收一条换行分隔的 JSON 消息，阻塞直到完整消息或超时。"""
        while "\n" not in self._buf:
            chunk = self._sock.recv(4096).decode("utf-8")
            if not chunk:
                raise ConnectionError("视景程序连接已被远端关闭")
            self._buf += chunk
        line, self._buf = self._buf.split("\n", 1)
        msg: Dict[str, Any] = json.loads(line)
        logger.debug("<<< %s", json.dumps(msg, ensure_ascii=False))
        return msg

    def _recv_response(self, cmd: str) -> Dict[str, Any]:
        """接收指定命令的 Response 消息，跳过中间的 StateChanged 通知。"""
        while True:
            msg = self._recv_message()
            if msg.get("type") == "Response" and msg.get("cmd") == cmd:
                return msg

    # -----------------------------------------------------------------------
    # 命令
    # -----------------------------------------------------------------------

    def query_state(self) -> str:
        """查询当前状态，返回状态字符串。

        Raises:
            CommandFailedError: 命令执行失败。
        """
        self._send("QueryState")
        resp = self._recv_response("QueryState")
        if not resp.get("success"):
            raise CommandFailedError(
                f"QueryState 失败: {resp.get('error', 'unknown')}"
            )
        return resp["state"]

    def start(self) -> str:
        """发送 Start 命令，返回响应中的状态。

        Start 命令成功时，视景程序会同步发出 Response + StateChanged，
        此方法只关注 Response。

        Raises:
            CommandFailedError: 命令执行失败。
        """
        self._send("Start")
        resp = self._recv_response("Start")
        if not resp.get("success"):
            raise CommandFailedError(
                f"Start 失败 (当前状态: {resp.get('state')}): "
                f"{resp.get('error', 'unknown')}"
            )
        return resp["state"]

    def stop(self) -> str:
        """发送 Stop 命令，返回响应中的状态。

        Raises:
            CommandFailedError: 命令执行失败。
        """
        self._send("Stop")
        resp = self._recv_response("Stop")
        if not resp.get("success"):
            raise CommandFailedError(
                f"Stop 失败 (当前状态: {resp.get('state')}): "
                f"{resp.get('error', 'unknown')}"
            )
        return resp["state"]

    # -----------------------------------------------------------------------
    # 状态等待
    # -----------------------------------------------------------------------

    def wait_for_state(self, target_state: str, timeout: float) -> None:
        """等待 StateChanged 通知达到目标状态。

        中途收到的 Response 或目标以外的 StateChanged 会被跳过。

        Raises:
            StateTimeoutError: 超时未等到目标状态。
        """
        logger.info("等待状态变更 → %s (超时 %.0fs)...", target_state, timeout)
        deadline = time.monotonic() + timeout
        old_timeout = self._sock.gettimeout()
        try:
            while time.monotonic() < deadline:
                remaining = deadline - time.monotonic()
                self._sock.settimeout(max(remaining, 0.1))
                try:
                    msg = self._recv_message()
                except socket.timeout:
                    break
                if (msg.get("type") == "StateChanged"
                        and msg.get("newState") == target_state):
                    logger.info("状态已变更 → %s", target_state)
                    return
        finally:
            self._sock.settimeout(old_timeout)

        raise StateTimeoutError(
            f"等待状态 {target_state} 超时 ({timeout:.0f}s)"
        )

    # -----------------------------------------------------------------------
    # 复合操作
    # -----------------------------------------------------------------------

    def ensure_home(self) -> None:
        """确保视景程序处于 Home 状态，如果不是则尝试 Stop。

        Raises:
            VisualClientError: 无法恢复到 Home。
        """
        state = self.query_state()
        if state == "Home":
            logger.info("视景程序已在 Home 状态")
            return

        logger.info("视景程序当前状态: %s，尝试 Stop 恢复到 Home", state)
        result_state = self.stop()
        logger.info("Stop 响应状态: %s", result_state)
        logger.info("视景程序已恢复到 Home 状态")
