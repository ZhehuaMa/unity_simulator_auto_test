"""根据三轴距离范围批量生成自动化测试配置文件。

用法示例:
    python -m automation_scheduler.generate_config \
        --output automation_scheduler/generated_config.json
"""

from __future__ import annotations

import argparse
import json
import os
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Tuple

from automation_scheduler.config import (
    DEFAULT_ENDED_TIMEOUT_SEC,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_RUNNING_TIMEOUT_SEC,
)

DEFAULT_OUTPUT_PATH = os.path.join("automation_scheduler", "generated_config.json")
DEFAULT_SIM_PROGRAM_PATH = r"C:\SimProgram\Widget.exe"
DEFAULT_AXIS_RANGE = "100:800"
DEFAULT_AXIS_STEP = "80"
DEFAULT_TIME_SCALE = "4"


def _format_decimal(value: Decimal) -> str:
    """将 Decimal 格式化为普通十进制字符串。"""
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _parse_decimal(value: str, field_name: str) -> Decimal:
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field_name} 不是合法数字: {value}") from exc


def _parse_range(raw: str, axis_name: str) -> Tuple[Decimal, Decimal]:
    parts = raw.split(":", 1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ValueError(f"{axis_name} 范围格式错误，应为 start:end，当前值: {raw}")

    start = _parse_decimal(parts[0].strip(), f"{axis_name} 范围起点")
    end = _parse_decimal(parts[1].strip(), f"{axis_name} 范围终点")
    return start, end


def _build_axis_values(
    axis_name: str,
    range_text: str,
    step_text: str,
) -> List[Decimal]:
    start, end = _parse_range(range_text, axis_name)
    step = _parse_decimal(step_text, f"{axis_name} 步长")
    if step <= 0:
        raise ValueError(f"{axis_name} 步长必须大于 0，当前值: {step_text}")

    if start == end:
        return [start]

    signed_step = step if end > start else -step
    values = [start]
    current = start
    while True:
        next_value = current + signed_step
        if end > start:
            if next_value > end:
                break
        else:
            if next_value < end:
                break
        values.append(next_value)
        current = next_value

    if values[-1] != end:
        values.append(end)
    return values


def _case_id_component(value: Decimal) -> str:
    return _format_decimal(value).replace("-", "m").replace(".", "p")


def _build_cases(
    north_values: List[Decimal],
    east_values: List[Decimal],
    up_values: List[Decimal],
    time_scale: str,
) -> List[Dict[str, str]]:
    cases: List[Dict[str, str]] = []
    for north in north_values:
        for east in east_values:
            for up in up_values:
                cases.append(
                    {
                        "case_id": (
                            f"n{_case_id_component(north)}"
                            f"_e{_case_id_component(east)}"
                            f"_u{_case_id_component(up)}"
                        ),
                        "time_scale": time_scale,
                        "target_north": _format_decimal(north),
                        "target_up": _format_decimal(up),
                        "target_east": _format_decimal(east),
                    }
                )
    return cases


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m automation_scheduler.generate_config",
        description="根据三轴距离范围和步长生成 automation_scheduler JSON 配置文件",
    )
    parser.add_argument(
        "--east-range",
        default=DEFAULT_AXIS_RANGE,
        help=f"东向范围，格式为 start:end，默认值: {DEFAULT_AXIS_RANGE}",
    )
    parser.add_argument(
        "--north-range",
        default=DEFAULT_AXIS_RANGE,
        help=f"北向范围，格式为 start:end，默认值: {DEFAULT_AXIS_RANGE}",
    )
    parser.add_argument(
        "--up-range",
        default=DEFAULT_AXIS_RANGE,
        help=f"天向范围，格式为 start:end，默认值: {DEFAULT_AXIS_RANGE}",
    )
    parser.add_argument(
        "--east-step",
        default=DEFAULT_AXIS_STEP,
        help=f"东向步长，默认值: {DEFAULT_AXIS_STEP}",
    )
    parser.add_argument(
        "--north-step",
        default=DEFAULT_AXIS_STEP,
        help=f"北向步长，默认值: {DEFAULT_AXIS_STEP}",
    )
    parser.add_argument(
        "--up-step",
        default=DEFAULT_AXIS_STEP,
        help=f"天向步长，默认值: {DEFAULT_AXIS_STEP}",
    )
    parser.add_argument(
        "--time-scale",
        default=DEFAULT_TIME_SCALE,
        help=f"时间膨胀系数，默认值: {DEFAULT_TIME_SCALE}",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT_PATH,
        help=f"输出 JSON 文件路径，默认值: {DEFAULT_OUTPUT_PATH}",
    )
    parser.add_argument(
        "--sim-program-path",
        default=DEFAULT_SIM_PROGRAM_PATH,
        help=f"仿真程序绝对路径，默认值: {DEFAULT_SIM_PROGRAM_PATH}",
    )
    return parser


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()

    try:
        east_values = _build_axis_values("东向", args.east_range, args.east_step)
        north_values = _build_axis_values("北向", args.north_range, args.north_step)
        up_values = _build_axis_values("天向", args.up_range, args.up_step)
        time_scale = _format_decimal(_parse_decimal(args.time_scale, "时间膨胀系数"))
    except ValueError as exc:
        parser.error(str(exc))

    config = {
        "host": DEFAULT_HOST,
        "port": DEFAULT_PORT,
        "sim_program_path": args.sim_program_path,
        "running_timeout_sec": DEFAULT_RUNNING_TIMEOUT_SEC,
        "ended_timeout_sec": DEFAULT_ENDED_TIMEOUT_SEC,
        "cases": _build_cases(
            north_values=north_values,
            east_values=east_values,
            up_values=up_values,
            time_scale=time_scale,
        ),
    }

    output_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as fh:
        json.dump(config, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(f"已生成配置文件: {output_path}")
    print(f"共生成 {len(config['cases'])} 个测试用例")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
