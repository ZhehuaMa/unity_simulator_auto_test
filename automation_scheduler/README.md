# automation_scheduler — 自动化测试调度器

批量无人值守测试调度工具。从 JSON 配置文件读取多组测试用例，协调视景程序 TCP 控制接口与仿真程序 UI 自动化工具，按顺序串行执行全部 case。本文档同时包含调度器使用说明和视景程序自动化控制协议说明。

## 前置条件

- 视景程序已在目标 Windows 测试机上启动，自动化控制服务已开启，默认监听 `50002` 端口。
- 仿真程序可执行文件路径有效。
- Python 3.8+，且已安装 `simulator_automation` 的依赖（`pywin32`、`pyautogui`）。

## 运行方式

```bash
python -m automation_scheduler run <config.json>
```

## 配置结构

配置文件为单个 JSON 文件，包含全局连接信息和有序 case 列表。

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `host` | string | 否 | `"127.0.0.1"` | 视景程序 IP |
| `port` | int | 否 | `50002` | 自动化控制端口 |
| `sim_program_path` | string | 是 | — | 仿真程序可执行文件绝对路径 |
| `running_timeout_sec` | float | 否 | `300` | 等待 `Running` 状态超时（秒） |
| `ended_timeout_sec` | float | 否 | `300` | 等待 `Ended` 状态超时（秒） |
| `cases` | array | 是 | — | 测试用例列表（至少一项） |

每个 case 结构：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `case_id` | string | 是 | 唯一标识 |
| `time_scale` | string | 是 | 时间膨胀倍数 |
| `target_north` | string | 是 | 目标北向位置 |
| `target_up` | string | 是 | 目标天向位置 |
| `target_east` | string | 是 | 目标东向位置 |
| `running_timeout_sec` | float | 否 | case 级超时覆盖 |
| `ended_timeout_sec` | float | 否 | case 级超时覆盖 |

示例见 `example_config.json`。

## 配置生成脚本

仓库提供了一个配置生成脚本，可按东向、北向、天向三个维度的范围与步长自动展开全部离散组合：

```bash
python -m automation_scheduler.generate_config \
  --output automation_scheduler/generated_config.json
```

说明：

- 三个范围参数默认值都是 `100:800`，三个步长默认值都是 `80`，`time-scale` 默认值是 `4`。
- 范围参数格式为 `start:end`，起点和终点都参与离散展开。
- 步长必须大于 `0`。如果范围差不能被步长整除，脚本会先按步长展开，再额外补上终点。
- 生成结果中的 `host`、`port`、`running_timeout_sec`、`ended_timeout_sec` 保持当前默认值。
- `sim_program_path` 默认填充为 `C:\SimProgram\Widget.exe`，可通过 `--sim-program-path` 覆盖。
- case 按 `北向 -> 东向 -> 天向` 的顺序展开，`case_id` 格式为 `n*_e*_u*`。

## 视景程序控制协议

本节描述自动化测试程序与视景程序之间的通信机制，约定连接方式、消息格式、状态语义与命令时序。

### 概述

- 视景程序对外提供独立的 TCP 控制接口。
- 调度器通过该接口查询视景程序状态、启动测试流程、停止并复位流程。
- 本协议仅描述两端之间可观察的通信行为，不涉及视景程序内部实现。

### 连接参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| IP | `0.0.0.0` | 视景程序监听地址 |
| 端口 | `50002` | 自动化控制端口 |

### 消息格式

- 传输层协议：TCP
- 编码：UTF-8
- 消息格式：JSON 文本
- 消息边界：每条消息以换行符 `\n` 结尾

请求示例：

```json
{"cmd":"QueryState"}
```

响应示例：

```json
{"type":"Response","cmd":"QueryState","success":true,"state":"Home"}
```

状态通知示例：

```json
{"type":"StateChanged","oldState":"Home","newState":"WaitingForSimulatorData"}
```

结果上报示例：

```json
{"type":"testResult","distanceAtExplosion":0.1,"csvPath":"C:\\path\\to\\state_angle.csv"}
```

### 状态定义

| 状态名 | 含义 |
|--------|------|
| `Home` | 空闲态，可接受 `Start` 命令 |
| `WaitingForSimulatorData` | 已接受 `Start`，等待仿真程序串口数据 |
| `Running` | 已收到仿真程序数据，仿真运行中 |
| `Ended` | 当前仿真已结束，等待 `Stop` 复位 |

状态转换：

```text
                 Start
    Home ─────────────────────────► WaitingForSimulatorData
     ▲                                      │
     │                                      │ 收到仿真程序数据
     │                                      ▼
     │ Stop                            Running
     │◄─────────────────────────────────────│
     │                                      │ 仿真结束
     │              Stop                    ▼
     │◄────────────────────────────────── Ended
```

### 命令定义

#### QueryState

查询当前状态，不改变状态机。

请求：

```json
{"cmd":"QueryState"}
```

成功响应：

```json
{"type":"Response","cmd":"QueryState","success":true,"state":"Home"}
```

#### Start

启动一轮仿真流程，仅允许在 `Home` 状态下调用。

请求：

```json
{"cmd":"Start"}
```

成功响应：

```json
{"type":"Response","cmd":"Start","success":true,"state":"WaitingForSimulatorData"}
```

失败响应示例：

```json
{"type":"Response","cmd":"Start","success":false,"state":"Running","error":"InvalidStateTransition"}
```

#### Stop

停止当前流程并复位到 `Home`，仅允许在非 `Home` 状态下调用。

请求：

```json
{"cmd":"Stop"}
```

成功响应：

```json
{"type":"Response","cmd":"Stop","success":true,"state":"Home"}
```

失败响应示例：

```json
{"type":"Response","cmd":"Stop","success":false,"state":"Home","error":"InvalidStateTransition"}
```

### 异步消息

当视景程序状态发生变化时，会主动向已连接客户端发送 `StateChanged` 消息。

示例：

```json
{"type":"StateChanged","oldState":"Home","newState":"WaitingForSimulatorData"}
{"type":"StateChanged","oldState":"WaitingForSimulatorData","newState":"Running"}
{"type":"StateChanged","oldState":"Running","newState":"Ended"}
{"type":"StateChanged","oldState":"Ended","newState":"Home"}
```

单轮仿真自然结束后，视景程序会主动发送一条 `testResult` 消息，用于上报仿真结果摘要。

消息格式：

```json
{
  "type": "testResult",
  "distanceAtExplosion": 0.1,
  "csvPath": "C:\\path\\to\\state_angle.csv"
}
```

字段说明：

| 字段 | 类型 | 说明 |
|------|------|------|
| `type` | string | 固定为 `testResult` |
| `distanceAtExplosion` | number | 爆炸时距离 |
| `csvPath` | string | 视景程序生成的结果 CSV 文件路径 |

### 推荐交互时序

完整单轮自动化流程的推荐交互如下：

```text
调度器                            视景程序                    仿真程序
  │                                 │                           │
  │── 连接 TCP ────────────────────►│                           │
  │── QueryState ──────────────────►│                           │
  │◄── Response(Home) ─────────────│                           │
  │                                 │                           │
  │── sim_prepare ──────────────────┼──────────────────────────►│ 启动、填参、打开串口
  │                                 │                           │
  │── Start ───────────────────────►│                           │
  │◄── Response(WaitingForSimulatorData)                        │
  │◄── StateChanged(WaitingForSimulatorData)                    │
  │                                 │                           │
  │── sim_start ────────────────────┼──────────────────────────►│ 触发仿真开始
  │                                 │                           │
  │                                 │◄── 串口首帧 ─────────────│
  │◄── StateChanged(Running) ──────│                           │
  │                                 │                           │
  │◄── StateChanged(Ended) ────────│                           │
  │◄── testResult ─────────────────│                           │
  │                                 │                           │
  │── Stop ────────────────────────►│                           │
  │◄── Response(Home) ─────────────│                           │
  │◄── StateChanged(Home) ─────────│                           │
  │                                 │                           │
  │── sim_close ────────────────────┼──────────────────────────►│ 关闭仿真程序
```

### 错误处理约定

- 命令执行失败时，返回：
  - `type = "Response"`
  - `success = false`
  - `state = <当前状态>`
  - `error = <错误码>`
- 当前已定义的典型错误码：
  - `InvalidStateTransition`：当前状态下不允许执行该命令

### 使用约束

- 发送 `Start` 前，应先通过 `QueryState` 确认当前状态为 `Home`。
- 进入 `Ended` 后，不会自动回到 `Home`；客户端应先接收本轮的 `testResult`，再显式发送 `Stop` 完成复位。
- 客户端需要同时处理三类消息：
  - 针对命令的 `Response`
  - 异步推送的 `StateChanged`
  - 异步推送的 `testResult`
- `Start` 和 `Stop` 执行后，客户端应准备接收一条对应的 `Response`，以及后续状态变化通知。
- 正常单轮流程中，客户端应按 `StateChanged(Ended) -> testResult -> Stop -> Response(Home)` 的顺序完成收尾。

### 验证建议

- 联调时至少验证以下场景：
  - `Home` 状态下 `QueryState` 成功
  - `Home` 状态下 `Start` 成功
  - 非 `Home` 状态下 `Start` 失败
  - 非 `Home` 状态下 `Stop` 成功
  - `Home` 状态下 `Stop` 失败
  - `WaitingForSimulatorData -> Running -> Ended -> testResult -> Home` 流程完整
- 仓库内可使用 `automation_verify.py` 进行接口联调验证。

## 结果可视化

调度器提供了一个结果可视化子命令，可从批次结果 CSV 中读取目标点位和爆炸距离，以交互式三维散点图展示不同命中阈值下的通过/未通过分布。

### 额外依赖

```bash
pip install matplotlib
```

结果可视化窗口中的中文标题和坐标轴标签依赖本机存在可用中文字体。程序会优先尝试常见 Windows 中文字体（如 `Microsoft YaHei`、`DengXian`、`SimHei`、`SimSun`）；若一个都找不到，则会回退为英文标题与坐标轴标签，并在日志中输出明确提示。

### 运行方式

```bash
python -m automation_scheduler visualize <result.csv>
```

也可以直接调用可视化模块：

```bash
python -m automation_scheduler.result_visualizer <result.csv>
python automation_scheduler/result_visualizer.py <result.csv>
```

其中 `<result.csv>` 是调度器输出的批次结果 CSV 文件路径（格式为 `automation_scheduler_results_YYYYMMDD_HHMMSS.csv`）。

### 功能说明

- 脚本启动后打开一个图形窗口，在同一窗口中展示两张三维散点图：
  - 左图：按"爆炸距离 ≤ 3m"对 case 着色
  - 右图：按"爆炸距离 ≤ 1m"对 case 着色
- 三维图使用 ENU 坐标轴映射：X 轴表示目标东向距离，Y 轴表示目标北向距离，Z 轴表示目标天向距离。
- 满足阈值的点使用绿色圆点，不满足的点使用红色圆点。
- 每张阈值图会展示该阈值下的最远打击距离。最远打击距离按命中点的三维目标距离计算，即 `sqrt(target north^2 + target east^2 + target up^2)` 的最大值。
- 每张阈值图会展示该阈值最远打击距离以内（含）的命中率，分子为该距离范围内满足当前爆炸距离阈值的点数，分母为该距离范围内的有效点总数。
- 如果某个阈值下没有任何命中点，最远打击距离和命中率会显示为不可用，不会显示为 `0`。
- 图形窗口支持鼠标拖动旋转三维视角，缩放能力取决于本机 matplotlib 图形后端。
- 当系统存在可用中文字体时，窗口标题与坐标轴标签以中文显示；若缺少候选中文字体，程序会自动回退为英文标签并输出提示日志。

### 输入要求

CSV 文件必须包含以下列：`target north`、`target east`、`target up`、`explosion distance`。

- 缺少必需列时脚本直接报错退出。
- 个别行的数值无法解析时跳过该行，并在终端输出跳过提示。
- 若没有任何可绘制的数据点，脚本报错退出，不会打开空图窗口。

## 标准输出结果

批次开始时，调度器会在当前工作目录确定一份 CSV 汇总文件路径，文件名格式为 `automation_scheduler_results_YYYYMMDD_HHMMSS.csv`。随后每完成一个 case，调度器就会以追加方式向该文件写入一行结果；首次写入时会补齐表头，后续写入不会截断已有内容。批次执行完成后，调度器仍会输出执行状态汇总和结果明细表，并打印该 CSV 文件路径。

结果明细表与 CSV 的列如下：

| case id | target north | target up | target east | time scale | explosion distance | csv path |

标准输出示例：

```text
════════════════════════════════════════
  批次执行汇总
════════════════════════════════════════

  ✓ [ passed] case-001
  ✗ [ failed] case-002  (等待状态 Ended 超时 (300s))
  - [skipped] case-003

  总计: 3  通过: 1  失败: 1  中止: 0  跳过: 1

  结果: 存在失败或中止 ✗
════════════════════════════════════════

结果明细表
+---------+--------------+-----------+-------------+------------+--------------------+----------------------------+
| case id | target north | target up | target east | time scale | explosion distance | csv path                   |
+---------+--------------+-----------+-------------+------------+--------------------+----------------------------+
| case-001| 100          | 200       | 300         | 1.0        | 0.1                | C:\path\to\state_angle.csv |
| case-002| 110          | 210       | 310         | 2.0        |                    |                            |
+---------+--------------+-----------+-------------+------------+--------------------+----------------------------+

CSV 汇总文件: /path/to/automation_scheduler_results_20260414_210000.csv
```

## 退出码

| 退出码 | 含义 |
|--------|------|
| `0` | 全部 case 通过 |
| `1` | 存在失败或中止的 case |
| `2` | 配置加载失败（文件不存在、格式错误等） |

## case 结果状态

| 状态 | 含义 |
|------|------|
| `passed` | 完整走通 `prepare -> Running -> Ended -> testResult -> Home -> close` |
| `failed` | 某阶段失败，或 `Ended` 后未收到合法 `testResult`，但环境清理成功，后续 case 可继续 |
| `aborted` | 失败且环境无法恢复，后续 case 不再执行 |
| `skipped` | 因前一轮 `aborted` 未执行 |

## 限制

- 仅支持串行执行，不支持并行调度或多机分发。
- 不负责启动或编译视景 Unity 工程。
- 不定义业务层“命中是否正确”的判定规则。
- 仅生成批次级 CSV 汇总文件，并在每个 case 完成后立即追加结果行；不负责搬运或校验 `testResult.csvPath` 指向的原始结果文件。
