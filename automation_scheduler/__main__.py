"""自动化测试调度器 CLI 入口。

用法:
    cd tools
    python -m automation_scheduler run <config.json>
"""

import argparse
import logging
import sys

from .config import load_batch_config
from .scheduler import export_results_csv, print_summary, run_batch

EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_CONFIG_ERROR = 2


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="automation_scheduler",
        description="自动化测试调度器 — 批量无人值守测试执行",
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="根据配置文件执行批量测试")
    p_run.add_argument("config", help="JSON 配置文件路径")

    return parser


def main() -> int:
    _setup_logging()
    logger = logging.getLogger(__name__)

    parser = _build_parser()
    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return EXIT_CONFIG_ERROR

    if args.command == "run":
        logger.info("加载配置: %s", args.config)
        try:
            config = load_batch_config(args.config)
        except (FileNotFoundError, ValueError) as exc:
            logger.error("配置加载失败: %s", exc)
            return EXIT_CONFIG_ERROR
        except Exception as exc:
            logger.error("配置加载异常: %s", exc)
            return EXIT_CONFIG_ERROR

        logger.info("配置加载成功: %d 个 case", len(config.cases))
        try:
            batch = run_batch(config)
            result_csv_path = export_results_csv(batch)
            print_summary(batch, result_csv_path)
        except Exception as exc:
            logger.error("批次执行或结果导出异常: %s", exc)
            return EXIT_FAILURE
        return EXIT_SUCCESS if batch.all_passed else EXIT_FAILURE

    parser.print_help()
    return EXIT_CONFIG_ERROR


if __name__ == "__main__":
    sys.exit(main())
