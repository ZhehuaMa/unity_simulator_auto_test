"""固定焦点链导航定义。

每一项描述仿真程序界面中按 Tab 顺序依次到达的控件，以及到达后应执行的动作。
该顺序已在 Windows 11 上多次启动仿真程序后验证保持一致。

修改须知：
- 仅当仿真程序 UI 布局变化后才需要更新此文件。
- 新增 / 删除可编辑参数时同步更新 config.py 中的字段定义。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Optional


class Action(Enum):
    """到达某控件后执行的动作类型。"""
    WRITE = "write"   # Ctrl+A → 输入新值 → Tab
    PRESS = "press"   # Space 触发按钮
    SKIP = "skip"     # 仅 Tab 跳过
    BACKTAB = "backtab"  # Shift+Tab 回退到上一个控件


@dataclass(frozen=True)
class NavStep:
    """单个导航步骤。

    Attributes:
        label:     人类可读的控件名称（用于日志）。
        action:    到达后的动作。
        param_key: action == WRITE 时，对应 case 参数字典的键名。
        critical:  为 True 时触发前后需要额外的窗口检查与等待。
        advance:   动作完成后是否继续向前 Tab 到下一个控件。
    """
    label: str
    action: Action
    param_key: Optional[str] = None
    critical: bool = False
    advance: bool = True


PREPARE_STEPS: List[NavStep] = [
    NavStep("串口选择",       Action.SKIP),
    NavStep("时间膨胀倍数",   Action.WRITE, param_key="time_scale"),
    NavStep("打开串口按钮",   Action.PRESS, critical=True),
    NavStep("波特率",         Action.SKIP),
    NavStep("目标北向位置",   Action.WRITE, param_key="target_north"),
    NavStep("目标天向位置",   Action.WRITE, param_key="target_up"),
    NavStep("目标倾角",       Action.SKIP),
    NavStep("目标偏角",       Action.SKIP),
    NavStep("目标速度",       Action.SKIP),
    NavStep("未知输入框1",    Action.SKIP),
    NavStep("未知输入框2",    Action.SKIP),
    NavStep("目标东向位置",   Action.WRITE, param_key="target_east"),
    NavStep("未知输入框3",    Action.SKIP),
    NavStep("收数频率",       Action.SKIP),
    NavStep("精度",           Action.SKIP),
    NavStep("仿真开始按钮",   Action.SKIP),
    NavStep("模式切换按钮",   Action.PRESS, critical=True, advance=False),
    NavStep("回退到仿真开始按钮", Action.BACKTAB, advance=False),
]
"""prepare 阶段执行的步骤。

窗口激活后，焦点会先落在“串口选择”上，然后完成首次前进导航，在“模式切换按钮”
处切换为视觉外输入，再立即通过一次 Shift+Tab 回退到“仿真开始按钮”并结束。
"""

START_STEP: NavStep = NavStep(
    "仿真开始按钮",
    Action.PRESS,
    critical=True,
    advance=False,
)
"""start 阶段触发的步骤：对已聚焦的“仿真开始”按钮发送 Space。"""
