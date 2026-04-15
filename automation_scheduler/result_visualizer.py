"""批次结果 CSV 三维散点可视化。

读取 automation_scheduler 输出的批次结果 CSV，
按爆炸距离阈值（<= 3m / <= 1m）对目标点位着色，
以交互式三维散点图展示通过/未通过分布。
"""

from __future__ import annotations

import csv
import logging
import sys
from dataclasses import dataclass
from typing import List, Sequence, Tuple

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = {"target north", "target east", "target up", "explosion distance"}

_COL_NORTH = "target north"
_COL_EAST = "target east"
_COL_UP = "target up"
_COL_DIST = "explosion distance"


@dataclass
class ScatterPoint:
    """解析后的单个可绘制数据点。"""

    north: float
    east: float
    up: float
    explosion_distance: float


def parse_result_csv(path: str) -> Tuple[List[ScatterPoint], int]:
    """解析批次结果 CSV，返回 (有效数据点列表, 跳过行数)。

    - 缺少必需列时直接抛出 ValueError。
    - 单行数值无法解析时跳过并累计。
    """
    with open(path, encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)

        if reader.fieldnames is None:
            raise ValueError(f"CSV 文件为空或缺少表头: {path}")

        actual = set(reader.fieldnames)
        missing = REQUIRED_COLUMNS - actual
        if missing:
            raise ValueError(
                f"CSV 缺少必需列: {', '.join(sorted(missing))}。"
                f"实际列: {', '.join(sorted(actual))}"
            )

        points: List[ScatterPoint] = []
        skipped = 0

        for line_no, row in enumerate(reader, start=2):
            try:
                point = ScatterPoint(
                    north=float(row[_COL_NORTH]),
                    east=float(row[_COL_EAST]),
                    up=float(row[_COL_UP]),
                    explosion_distance=float(row[_COL_DIST]),
                )
            except (ValueError, KeyError, TypeError):
                skipped += 1
                logger.warning("跳过第 %d 行: 数值解析失败", line_no)
                continue
            points.append(point)

    return points, skipped


def _plot_results(points: Sequence[ScatterPoint]) -> None:
    """创建包含两张三维散点子图的交互式窗口。"""
    try:
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d import Axes3D  # noqa: F401 — 注册 3D 投影
    except ImportError:
        print(
            "错误: 未安装 matplotlib，请先执行: pip install matplotlib",
            file=sys.stderr,
        )
        sys.exit(1)

    norths = [p.north for p in points]
    easts = [p.east for p in points]
    ups = [p.up for p in points]
    dists = [p.explosion_distance for p in points]

    thresholds = [
        (3.0, "爆炸距离 ≤ 3m"),
        (1.0, "爆炸距离 ≤ 1m"),
    ]

    fig = plt.figure(figsize=(14, 6))

    for idx, (threshold, title) in enumerate(thresholds, start=1):
        ax = fig.add_subplot(1, 2, idx, projection="3d")

        colors = ["green" if d <= threshold else "red" for d in dists]
        ax.scatter(norths, easts, ups, c=colors, s=30, edgecolors="none")

        ax.set_xlabel("北向 (North)")
        ax.set_ylabel("东向 (East)")
        ax.set_zlabel("天向 (Up)")
        ax.set_title(title)

        ax.scatter([], [], [], c="green", s=30, label=f"≤ {threshold}m")
        ax.scatter([], [], [], c="red", s=30, label=f"> {threshold}m")
        ax.legend(loc="upper left")

    fig.suptitle("批次结果三维散点分布", fontsize=14)
    fig.tight_layout()
    plt.show()


def visualize(csv_path: str) -> int:
    """可视化入口：解析 CSV 并展示三维散点图。返回退出码。"""
    logger.info("读取结果 CSV: %s", csv_path)

    try:
        points, skipped = parse_result_csv(csv_path)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("CSV 解析失败: %s", exc)
        return 1

    logger.info("有效数据点: %d, 跳过行数: %d", len(points), skipped)

    if not points:
        logger.error("没有任何可绘制的数据点，无法生成图表")
        return 1

    _plot_results(points)
    return 0
