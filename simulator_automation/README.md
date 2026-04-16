# 仿真程序 UI 自动化驱动器

在 Windows 11 上通过固定键盘导航顺序自动启动并操作 Qt 仿真程序，完成参数填写、打开串口、切换为视觉外输入并开始仿真。

## 前置条件

- Windows 11 操作系统
- Python 3.8+
- 仿真程序已安装，启动后主窗口标题固定为 `Widget`

## 安装依赖

```bash
pip install -r requirements.txt
```

依赖项：

| 包          | 用途                         |
| ----------- | ---------------------------- |
| `pywin32`   | 窗口查找、激活、前台检测     |
| `pyautogui` | 键盘按键发送 (Tab / Space / 输入) |

## 运行方式

### 三阶段调用

将仿真流程拆分为 `prepare`、`start`、`close` 三个阶段，可由外部调度器分步编排。

```bash
cd tools

# 1. prepare：启动仿真程序、填写参数、打开串口、切换输入模式，并回退停在"仿真开始"按钮上
python -m simulator_automation prepare <config.json> [--session <session.json>]

# 2. start：在准备好的窗口上触发"仿真开始"按钮
python -m simulator_automation start [--session <session.json>]

# 3. close：关闭由本次会话启动的仿真程序实例
python -m simulator_automation close [--session <session.json>]
```

`--session` 默认为当前目录下的 `sim_session.json`。

### 兼容模式（一次性执行）

等价于改造前的用法，内部依次完成启动、参数填写、打开串口、切换为视觉外输入并开始仿真：

```bash
cd tools
python -m simulator_automation run <config.json>

# 或直接传配置文件（向后兼容旧版命令行格式）
python -m simulator_automation <config.json>
```

兼容模式不创建会话文件。

## 配置文件

| 字段               | 类型   | 必填 | 说明                     |
| ------------------ | ------ | ---- | ------------------------ |
| `sim_program_path` | string | 是   | 仿真程序可执行文件绝对路径 |
| `time_scale`       | string | 是   | 时间膨胀倍数             |
| `target_north`     | string | 是   | 目标北向位置             |
| `target_up`        | string | 是   | 目标天向位置             |
| `target_east`      | string | 是   | 目标东向位置             |

示例配置见 `example_config.json`。

## 会话文件

三阶段模式下，`prepare` 完成后会在 `--session` 指定路径（默认 `sim_session.json`）写入会话状态：

| 字段          | 说明                             |
| ------------- | -------------------------------- |
| `pid`         | 仿真程序进程 ID                  |
| `hwnd`        | 主窗口句柄                       |
| `phase`       | 当前阶段（prepared / started / closed） |
| `config_path` | 本次 prepare 使用的配置文件路径  |
| `created_at`  | 会话创建时间 (ISO 8601)          |

`start` 和 `close` 阶段从会话文件读取上下文继续执行，不需要再次提供配置参数。

## 工作原理

### prepare 阶段

1. 启动仿真程序进程。
2. 轮询等待标题为 `Widget` 的主窗口出现（超时 2 秒）。
3. 激活主窗口到前台。
4. 激活窗口后，初始焦点已位于“串口选择”。
5. 按预定义顺序执行首次前进导航：跳过“串口选择”，写入 `time_scale`、`target_north`、`target_up`、`target_east`，在“打开串口按钮”处发送 `Space`，首次经过“仿真开始按钮”时只跳过不触发。
6. 在“模式切换按钮”前重新确认窗口在前台，发送 `Space` 将输入模式切换为“视觉外输入”。
7. 立即发送一次 `Shift+Tab`，将焦点从“模式切换按钮”回退到“仿真开始按钮”。
8. 保存会话状态（phase = prepared），此时焦点停留在“仿真开始按钮”上且仿真尚未开始。

### start 阶段

1. 加载会话文件，校验 phase 为 `prepared`。
2. 校验进程和窗口仍然有效。
3. 重新激活窗口到前台，并确认“仿真开始按钮”仍可作为当前关键控件被安全触发。
4. 对当前聚焦的“仿真开始”按钮发送 `Space`。
5. 更新会话状态（phase = started）。

### close 阶段

1. 加载会话文件，校验 phase 为 `prepared` 或 `started`。
2. 先发送 WM_CLOSE 温和关闭窗口。
3. 等待进程退出（默认超时 5 秒）。
4. 超时后强制终止进程。
5. 更新会话状态（phase = closed）。

导航顺序定义在 `steps.py` 中，与参数数据分离。如仿真程序界面布局变化，只需更新 `steps.py`。当前 `prepare` 已不再是旧的“单轮导航到开始按钮前一步”，而是“首次前进导航到模式切换按钮，再通过一次 `Shift+Tab` 回退并停在开始按钮”。

## 已知限制

- 仅支持当前已验证的单一仿真程序界面版本，Tab 焦点链与该版本绑定。
- 每轮测试必须从全新进程启动，不支持在已运行的仿真程序实例中复用状态。
- 首版仅支持单 case 运行，不支持批量 case 队列或参数矩阵展开。
- 脚本依赖前台窗口键盘注入，运行时不应手动切换窗口或操作鼠标。
- 建议在专用测试机或专用测试桌面上运行，避免其他程序抢占前台焦点。
- 三阶段模式下，`prepare` 和 `start` 之间不应手工操作仿真程序窗口，否则焦点可能偏移。
- "打开串口"失败时的错误窗口检测策略尚待验证。

## 目录结构

```
tools/simulator_automation/
├── __main__.py          # 入口 (python -m simulator_automation)
├── config.py            # 配置加载与校验
├── launcher.py          # 进程启动、窗口管理与进程关闭
├── navigator.py         # 键盘导航执行
├── steps.py             # 导航步骤定义 (数据)
├── runner.py            # 三阶段执行编排 + 兼容入口
├── session.py           # 会话状态管理
├── example_config.json  # 示例配置
├── requirements.txt     # Python 依赖
└── README.md            # 本文件
```
