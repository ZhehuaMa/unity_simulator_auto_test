"""批次结果 CSV 三维散点可视化。

读取 automation_scheduler 输出的批次结果 CSV，
按爆炸距离阈值（<= 3m / <= 1m）对目标点位着色，
以交互式三维散点图展示通过/未通过分布。
"""

from __future__ import annotations

import argparse
import csv
import logging
import math
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = {"target north", "target east", "target up", "explosion distance"}

_COL_NORTH = "target north"
_COL_EAST = "target east"
_COL_UP = "target up"
_COL_DIST = "explosion distance"
_DISTANCE_EPSILON = 1e-9

_CHINESE_FONT_CANDIDATES = [
    "Microsoft YaHei",
    "Microsoft YaHei UI",
    "微软雅黑",
    "DengXian",
    "等线",
    "SimHei",
    "黑体",
    "SimSun",
    "宋体",
    "NSimSun",
    "新宋体",
]

_LABELS_ZH = {
    "x": "东向 (East)",
    "y": "北向 (North)",
    "z": "天向 (Up)",
    "figure_title": "批次结果三维散点分布",
    "farthest_strike_distance": "最远打击距离",
    "in_range_hit_rate": "距离内命中率",
    "hit_count": "命中数",
    "unavailable": "不可用",
    "threshold_titles": {
        3.0: "爆炸距离 ≤ 3m",
        1.0: "爆炸距离 ≤ 1m",
    },
}

_LABELS_EN = {
    "x": "East",
    "y": "North",
    "z": "Up",
    "figure_title": "Batch Result 3D Scatter Distribution",
    "farthest_strike_distance": "Farthest strike distance",
    "in_range_hit_rate": "In-range hit rate",
    "hit_count": "Hit count",
    "unavailable": "N/A",
    "threshold_titles": {
        3.0: "Explosion Distance ≤ 3m",
        1.0: "Explosion Distance ≤ 1m",
    },
}


@dataclass
class ScatterPoint:
    """解析后的单个可绘制数据点。"""

    north: float
    east: float
    up: float
    explosion_distance: float


@dataclass(frozen=True)
class HitStats:
    """单个爆炸距离阈值下的命中统计。"""

    threshold: float
    farthest_strike_distance: Optional[float]
    hit_count: int
    in_range_total_count: int
    hit_rate: Optional[float]


def _target_distance(point: ScatterPoint) -> float:
    """计算目标点到原点的三维距离。"""
    return math.sqrt(point.north**2 + point.east**2 + point.up**2)


def _calculate_hit_stats(
    points: Sequence[ScatterPoint],
    threshold: float,
) -> HitStats:
    """按爆炸距离阈值计算最远打击距离与距离内命中率。"""
    distances = [(point, _target_distance(point)) for point in points]
    hit_distances = [
        distance
        for point, distance in distances
        if point.explosion_distance <= threshold
    ]

    if not hit_distances:
        return HitStats(
            threshold=threshold,
            farthest_strike_distance=None,
            hit_count=0,
            in_range_total_count=0,
            hit_rate=None,
        )

    farthest_strike_distance = max(hit_distances)
    in_range_points = [
        point
        for point, distance in distances
        if distance <= farthest_strike_distance + _DISTANCE_EPSILON
    ]
    hit_count = sum(
        1 for point in in_range_points if point.explosion_distance <= threshold
    )
    in_range_total_count = len(in_range_points)
    hit_rate = hit_count / in_range_total_count if in_range_total_count else None

    return HitStats(
        threshold=threshold,
        farthest_strike_distance=farthest_strike_distance,
        hit_count=hit_count,
        in_range_total_count=in_range_total_count,
        hit_rate=hit_rate,
    )


def _find_available_chinese_font(font_manager) -> Optional[str]:
    """返回首个可用中文字体名；若不存在则返回 None。"""
    available_names = {font.name for font in font_manager.fontManager.ttflist}

    for candidate in _CHINESE_FONT_CANDIDATES:
        if candidate in available_names:
            return candidate

    return None


def _configure_plot_text(plt, font_manager) -> Dict[str, object]:
    """配置绘图文本字体，返回当前应使用的标签集。"""
    font_name = _find_available_chinese_font(font_manager)
    plt.rcParams["axes.unicode_minus"] = False

    if font_name is None:
        logger.warning(
            "未找到可用中文字体，结果可视化将回退为英文标题和坐标轴标签。"
            "可安装以下任一字体以显示中文: %s",
            ", ".join(_CHINESE_FONT_CANDIDATES),
        )
        return _LABELS_EN

    existing_sans_serif = list(plt.rcParams.get("font.sans-serif", []))
    plt.rcParams["font.sans-serif"] = [
        font_name,
        *[name for name in existing_sans_serif if name != font_name],
    ]
    plt.rcParams["font.family"] = "sans-serif"
    logger.info("结果可视化使用中文字体: %s", font_name)
    return _LABELS_ZH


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


def _format_hit_stats(stats: HitStats, labels: Dict[str, object]) -> str:
    """格式化单个阈值的统计摘要。"""
    unavailable = labels["unavailable"]

    if (
        stats.farthest_strike_distance is None
        or stats.hit_rate is None
        or stats.in_range_total_count == 0
    ):
        distance_text = unavailable
        rate_text = unavailable
    else:
        distance_text = f"{stats.farthest_strike_distance:.2f}m"
        rate_text = f"{stats.hit_rate:.1%}"

    return "\n".join(
        [
            f"{labels['farthest_strike_distance']}: {distance_text}",
            f"{labels['in_range_hit_rate']}: {rate_text}",
            (
                f"{labels['hit_count']}: "
                f"{stats.hit_count}/{stats.in_range_total_count}"
            ),
        ]
    )


def _plot_results(points: Sequence[ScatterPoint]) -> None:
    """创建包含两张三维散点子图的交互式窗口。"""
    try:
        import matplotlib.font_manager as font_manager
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
    labels = _configure_plot_text(plt, font_manager)

    thresholds = [
        (3.0, labels["threshold_titles"][3.0]),
        (1.0, labels["threshold_titles"][1.0]),
    ]
    hit_stats_by_threshold = {
        threshold: _calculate_hit_stats(points, threshold)
        for threshold, _title in thresholds
    }

    fig = plt.figure(figsize=(14, 6))

    for idx, (threshold, title) in enumerate(thresholds, start=1):
        ax = fig.add_subplot(1, 2, idx, projection="3d")
        stats = hit_stats_by_threshold[threshold]

        colors = ["green" if d <= threshold else "red" for d in dists]
        ax.scatter(easts, norths, ups, c=colors, s=30, edgecolors="none")

        ax.set_xlabel(labels["x"])
        ax.set_ylabel(labels["y"])
        ax.set_zlabel(labels["z"])
        ax.set_title(title)
        ax.text2D(
            0.02,
            0.98,
            _format_hit_stats(stats, labels),
            transform=ax.transAxes,
            va="top",
            ha="left",
            fontsize=9,
        )

        ax.scatter([], [], [], c="green", s=30, label=f"≤ {threshold}m")
        ax.scatter([], [], [], c="red", s=30, label=f"> {threshold}m")
        ax.legend(loc="upper right")

    fig.suptitle(labels["figure_title"], fontsize=14)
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


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="result_visualizer",
        description="可视化批次结果 CSV 的三维散点分布",
    )
    parser.add_argument("csv_file", help="批次结果 CSV 文件路径")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """独立命令行入口。"""
    _setup_logging()
    parser = _build_parser()
    args = parser.parse_args(argv)
    return visualize(args.csv_file)


if __name__ == "__main__":
    sys.exit(main())
