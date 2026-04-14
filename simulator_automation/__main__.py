"""仿真程序 UI 自动化驱动器入口。

用法:
    python -m simulator_automation prepare <config.json> [--session <path>]
    python -m simulator_automation start   [--session <path>]
    python -m simulator_automation close   [--session <path>]
    python -m simulator_automation run     <config.json>

    # 兼容旧版：等价于 run
    python -m simulator_automation <config.json>
"""

import argparse
import sys
import logging

from .config import load_config
from .runner import close, prepare, run_single_case, start
from .session import DEFAULT_SESSION_FILENAME


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


_SUBCOMMANDS = {"prepare", "start", "close", "run"}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="simulator_automation",
        description="仿真程序 UI 自动化驱动器",
    )
    sub = parser.add_subparsers(dest="command")

    # prepare
    p_prepare = sub.add_parser("prepare", help="准备阶段：启动仿真程序并导航到仿真开始按钮")
    p_prepare.add_argument("config", help="JSON 配置文件路径")
    p_prepare.add_argument(
        "--session", default=DEFAULT_SESSION_FILENAME,
        help=f"会话文件路径（默认: {DEFAULT_SESSION_FILENAME}）",
    )

    # start
    p_start = sub.add_parser("start", help="开始阶段：触发仿真开始按钮")
    p_start.add_argument(
        "--session", default=DEFAULT_SESSION_FILENAME,
        help=f"会话文件路径（默认: {DEFAULT_SESSION_FILENAME}）",
    )

    # close
    p_close = sub.add_parser("close", help="关闭阶段：关闭仿真程序进程")
    p_close.add_argument(
        "--session", default=DEFAULT_SESSION_FILENAME,
        help=f"会话文件路径（默认: {DEFAULT_SESSION_FILENAME}）",
    )

    # run (compat)
    p_run = sub.add_parser("run", help="兼容模式：一次完成准备并开始仿真")
    p_run.add_argument("config", help="JSON 配置文件路径")

    return parser


def main() -> int:
    _setup_logging()
    logger = logging.getLogger(__name__)

    # 兼容旧版：如果第一个参数不是已知子命令，视为 config 路径执行 run
    if len(sys.argv) >= 2 and sys.argv[1] not in _SUBCOMMANDS and not sys.argv[1].startswith("-"):
        config_path = sys.argv[1]
        logger.info("兼容模式: 加载配置 %s", config_path)
        try:
            config = load_config(config_path)
        except Exception as exc:
            logger.error("配置加载失败: %s", exc)
            return 1
        return run_single_case(config)

    parser = _build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 1

    if args.command == "prepare":
        logger.info("加载配置: %s", args.config)
        try:
            config = load_config(args.config)
        except Exception as exc:
            logger.error("配置加载失败: %s", exc)
            return 1
        return prepare(config, args.session, config_path=args.config)

    if args.command == "start":
        return start(args.session)

    if args.command == "close":
        return close(args.session)

    if args.command == "run":
        logger.info("加载配置: %s", args.config)
        try:
            config = load_config(args.config)
        except Exception as exc:
            logger.error("配置加载失败: %s", exc)
            return 1
        return run_single_case(config)

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
