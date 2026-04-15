# automation_scheduler — 自动化测试调度器

批量无人值守测试调度工具。从 JSON 配置文件读取多组测试用例，协调视景程序远程控制接口与仿真程序 UI 自动化工具，按顺序串行执行全部用例。

## 前置条件

- 视景程序已在目标 Windows 测试机上启动，自动化控制服务已开启（默认监听 `50002`）。
- 仿真程序可执行文件路径有效。
- Python 3.8+，且已安装 `simulator_automation` 的依赖（`pywin32`、`pyautogui`）。

## 运行方式

```bash
cd tools
python -m automation_scheduler run <config.json>
```

## 配置结构

配置文件为单个 JSON 文件，包含全局连接信息和有序 case 列表。

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `host` | string | 否 | `"127.0.0.1"` | 视景程序 IP |
| `port` | int | 否 | `50002` | 自动化控制端口 |
| `sim_program_path` | string | 是 | — | 仿真程序可执行文件绝对路径 |
| `running_timeout_sec` | float | 否 | `300` | 等待 Running 状态超时（秒） |
| `ended_timeout_sec` | float | 否 | `300` | 等待 Ended 状态超时（秒） |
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

## 单 case 执行时序

```
调度器                   视景程序            仿真程序
  │                        │                   │
  │── 连接 TCP ───────────►│                   │
  │── QueryState ─────────►│                   │
  │◄── state: Home ────────│                   │
  │                        │                   │
  │── sim_prepare ─────────┼──────────────────►│ 启动、填参、打开串口
  │                        │                   │
  │── Start ──────────────►│                   │
  │◄── WaitingForSimData ──│                   │
  │                        │                   │
  │── sim_start ───────────┼──────────────────►│ 触发仿真开始
  │                        │                   │
  │◄── StateChanged:Running│◄── 串口首帧 ──────│
  │                        │                   │
  │◄── StateChanged:Ended  │                   │
  │◄── testResult          │                   │
  │                        │                   │
  │── Stop ───────────────►│                   │
  │◄── Home ───────────────│                   │
  │                        │                   │
  │── sim_close ───────────┼──────────────────►│ 关闭仿真程序
```

其中 `testResult` 消息格式如下：

```json
{
  "type": "testResult",
  "distanceAtExplosion": 0.1,
  "csvPath": "C:\\path\\to\\state_angle.csv"
}
```

## 标准输出结果

批次执行完成后，调度器先输出执行状态汇总，再输出一张结果明细表，并在当前工作目录生成一份 CSV 汇总文件（文件名格式：`automation_scheduler_results_YYYYMMDD_HHMMSS.csv`）。

结果明细表与 CSV 的列如下：

| case id | target north | target up | target east | time scale | explosion distance | csv path |

标准输出示例：

```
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
| `passed` | 完整走通 prepare → Running → Ended → testResult → Home → close |
| `failed` | 某阶段失败，或 `Ended` 后未收到合法 `testResult`，但环境清理成功，后续 case 可继续 |
| `aborted` | 失败且环境无法恢复，后续 case 不再执行 |
| `skipped` | 因前一轮 aborted 未执行 |

## 限制

- 仅支持串行执行，不支持并行调度或多机分发。
- 不负责启动或编译视景 Unity 工程。
- 不定义业务层"命中是否正确"的判定规则。
- 仅生成批次级 CSV 汇总文件，不负责搬运或校验 `testResult.csvPath` 指向的原始结果文件。
