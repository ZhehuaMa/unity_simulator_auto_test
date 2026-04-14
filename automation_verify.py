#!/usr/bin/env python3
"""视景程序自动化控制接口验证脚本。

连接视景程序的自动化控制 TCP 端口，执行一轮完整仿真流程验证：
  1. QueryState 确认处于 Home
  2. 非法 Stop（Home 下）应失败
  3. Start 启动仿真
  4. 非法 Start（非 Home 下）应失败
  5. 等待 StateChanged → Running（需要仿真程序串口发送数据）
  6. 等待 StateChanged → Ended（仿真自然结束）
  7. QueryState 确认处于 Ended
  8. Stop 复位回 Home
  9. QueryState 确认回到 Home

用法:
    python automation_verify.py [--host HOST] [--port PORT] [--timeout SECONDS]

需要：视景程序已启动且自动化控制服务已开启；仿真程序会通过串口发送数据。
"""

from __future__ import annotations

import argparse
import json
import logging
import socket
import sys
import time
from typing import Any, Dict, List, Optional

logger = logging.getLogger("automation_verify")

# ---------------------------------------------------------------------------
# TCP client helpers
# ---------------------------------------------------------------------------

class AutomationClient:
    """面向视景程序自动化控制接口的简易 TCP 客户端。"""

    def __init__(self, host: str, port: int, timeout: float = 300.0) -> None:
        self._host = host
        self._port = port
        self._timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._buf = ""

    def connect(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.settimeout(self._timeout)
        self._sock.connect((self._host, self._port))
        logger.info("已连接 %s:%d", self._host, self._port)

    def close(self) -> None:
        if self._sock:
            self._sock.close()
            self._sock = None
            logger.info("连接已关闭")

    def send_command(self, cmd: str) -> None:
        payload = json.dumps({"cmd": cmd}) + "\n"
        self._sock.sendall(payload.encode("utf-8"))
        logger.info(">>> 发送命令: %s", cmd)

    def recv_message(self) -> Dict[str, Any]:
        """接收一条换行分隔的 JSON 消息。阻塞直到收到完整消息或超时。"""
        while "\n" not in self._buf:
            chunk = self._sock.recv(4096).decode("utf-8")
            if not chunk:
                raise ConnectionError("连接已被远端关闭")
            self._buf += chunk

        line, self._buf = self._buf.split("\n", 1)
        msg = json.loads(line)
        logger.info("<<< 收到: %s", json.dumps(msg, ensure_ascii=False))
        return msg

    def recv_all_pending(self, drain_seconds: float = 0.3) -> List[Dict[str, Any]]:
        """短暂等待后收取所有已到达的消息（非阻塞排空）。"""
        messages: List[Dict[str, Any]] = []
        self._sock.settimeout(drain_seconds)
        try:
            while True:
                messages.append(self.recv_message())
        except (socket.timeout, OSError):
            pass
        finally:
            self._sock.settimeout(self._timeout)
        return messages


# ---------------------------------------------------------------------------
# Assertion helpers
# ---------------------------------------------------------------------------

class VerifyError(Exception):
    pass


def assert_response(msg: Dict[str, Any], cmd: str, success: bool,
                    expected_state: Optional[str] = None) -> None:
    if msg.get("type") != "Response":
        raise VerifyError(f"期望 Response 消息，实际: {msg}")
    if msg.get("cmd") != cmd:
        raise VerifyError(f"期望 cmd={cmd}，实际: {msg.get('cmd')}")
    if msg.get("success") != success:
        raise VerifyError(
            f"期望 success={success}，实际: {msg.get('success')}  (error={msg.get('error')})")
    if expected_state and msg.get("state") != expected_state:
        raise VerifyError(f"期望 state={expected_state}，实际: {msg.get('state')}")


def wait_for_state(client: AutomationClient, target_state: str,
                   timeout: float = 300.0) -> Dict[str, Any]:
    """等待 StateChanged 通知，直到 newState 匹配目标状态。
    中途收到的 Response 消息会被忽略（排空缓冲中可能残留的响应）。
    """
    logger.info("等待状态变更 → %s (超时 %.0fs)...", target_state, timeout)
    deadline = time.monotonic() + timeout
    old_timeout = client._sock.gettimeout()
    try:
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            client._sock.settimeout(max(remaining, 0.1))
            msg = client.recv_message()
            if msg.get("type") == "StateChanged" and msg.get("newState") == target_state:
                return msg
    except socket.timeout:
        raise VerifyError(f"等待 StateChanged → {target_state} 超时 ({timeout}s)")
    finally:
        client._sock.settimeout(old_timeout)
    raise VerifyError(f"等待 StateChanged → {target_state} 超时 ({timeout}s)")


# ---------------------------------------------------------------------------
# Verification steps
# ---------------------------------------------------------------------------

def run_verification(host: str, port: int, timeout: float) -> int:
    client = AutomationClient(host, port, timeout)
    step = 0

    try:
        client.connect()

        # ── Step 1: QueryState → Home ───────────────────────────────
        step = 1
        logger.info("═══ Step %d: QueryState 确认 Home ═══", step)
        client.send_command("QueryState")
        resp = client.recv_message()
        assert_response(resp, "QueryState", success=True, expected_state="Home")

        # ── Step 2: 非法 Stop（已在 Home）→ 失败 ────────────────────
        step = 2
        logger.info("═══ Step %d: 非法 Stop (Home) 应失败 ═══", step)
        client.send_command("Stop")
        resp = client.recv_message()
        assert_response(resp, "Stop", success=False, expected_state="Home")

        # ── Step 3: Start → WaitingForSimulatorData ──────────────────
        step = 3
        logger.info("═══ Step %d: Start ═══", step)
        client.send_command("Start")
        # 可能先收到 Response，也可能先收到 StateChanged（两者都在主线程同步发出）
        msgs: List[Dict[str, Any]] = []
        msgs.append(client.recv_message())
        msgs.append(client.recv_message())
        resp_msg = next((m for m in msgs if m.get("type") == "Response"), None)
        notify_msg = next((m for m in msgs if m.get("type") == "StateChanged"), None)
        if resp_msg is None or notify_msg is None:
            raise VerifyError(f"Start 后期望收到 Response + StateChanged，实际: {msgs}")
        assert_response(resp_msg, "Start", success=True,
                        expected_state="WaitingForSimulatorData")
        if notify_msg.get("newState") != "WaitingForSimulatorData":
            raise VerifyError(
                f"期望 StateChanged → WaitingForSimulatorData，实际: {notify_msg}")

        # ── Step 4: 非法 Start（非 Home）→ 失败 ────────────────────
        step = 4
        logger.info("═══ Step %d: 非法 Start (非 Home) 应失败 ═══", step)
        client.send_command("Start")
        resp = client.recv_message()
        assert_response(resp, "Start", success=False)

        # ── Step 5: 等待 Running ────────────────────────────────────
        step = 5
        logger.info("═══ Step %d: 等待串口数据 → Running ═══", step)
        wait_for_state(client, "Running", timeout)

        # ── Step 6: 等待 Ended ──────────────────────────────────────
        step = 6
        logger.info("═══ Step %d: 等待仿真结束 → Ended ═══", step)
        wait_for_state(client, "Ended", timeout)

        # ── Step 7: QueryState → Ended ──────────────────────────────
        step = 7
        logger.info("═══ Step %d: QueryState 确认 Ended ═══", step)
        client.send_command("QueryState")
        resp = client.recv_message()
        assert_response(resp, "QueryState", success=True, expected_state="Ended")

        # ── Step 8: Stop → Home ─────────────────────────────────────
        step = 8
        logger.info("═══ Step %d: Stop 复位 ═══", step)
        client.send_command("Stop")
        msgs = []
        msgs.append(client.recv_message())
        msgs.append(client.recv_message())
        resp_msg = next((m for m in msgs if m.get("type") == "Response"), None)
        notify_msg = next((m for m in msgs if m.get("type") == "StateChanged"), None)
        if resp_msg is None or notify_msg is None:
            raise VerifyError(f"Stop 后期望收到 Response + StateChanged，实际: {msgs}")
        assert_response(resp_msg, "Stop", success=True, expected_state="Home")
        if notify_msg.get("newState") != "Home":
            raise VerifyError(f"期望 StateChanged → Home，实际: {notify_msg}")

        # ── Step 9: QueryState → Home ──────────────────────────────
        step = 9
        logger.info("═══ Step %d: QueryState 确认回到 Home ═══", step)
        client.send_command("QueryState")
        resp = client.recv_message()
        assert_response(resp, "QueryState", success=True, expected_state="Home")

        logger.info("════════════════════════════════════════")
        logger.info("✓ 全部 %d 步验证通过", step)
        logger.info("════════════════════════════════════════")
        return 0

    except VerifyError as e:
        logger.error("✗ Step %d 验证失败: %s", step, e)
        return 1
    except ConnectionError as e:
        logger.error("✗ 连接异常: %s", e)
        return 1
    except socket.timeout:
        logger.error("✗ Step %d 超时", step)
        return 1
    except Exception as e:
        logger.error("✗ 未预期异常: %s", e, exc_info=True)
        return 1
    finally:
        client.close()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    parser = argparse.ArgumentParser(
        description="视景程序自动化控制接口 — 单轮完整验证脚本",
    )
    parser.add_argument("--host", default="127.0.0.1",
                        help="视景程序 IP (默认: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=50002,
                        help="自动化控制端口 (默认: 50002)")
    parser.add_argument("--timeout", type=float, default=300.0,
                        help="等待状态转换的超时秒数 (默认: 300)")
    args = parser.parse_args()

    return run_verification(args.host, args.port, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
