# 视景程序自动化控制通信协议

本文档描述**自动化测试程序**与**视景程序**之间的通信机制，约定连接方式、消息格式、状态语义与命令时序。

## 概述

- 视景程序对外提供一个独立的 TCP 控制接口。
- 自动化测试程序通过该接口查询视景程序状态、启动测试流程、停止并复位流程。
- 本协议仅描述二者之间可观察的通信行为，不涉及视景程序内部实现。

## 连接参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| IP | `0.0.0.0` | 视景程序监听地址 |
| 端口 | `50002` | 自动化控制端口 |

## 协议格式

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

## 状态定义

| 状态名 | 含义 |
|--------|------|
| `Home` | 空闲态，可接受 `Start` 命令 |
| `WaitingForSimulatorData` | 已接受 `Start`，等待仿真程序串口数据 |
| `Running` | 已收到仿真程序数据，仿真运行中 |
| `Ended` | 当前仿真已结束，等待 `Stop` 复位 |

## 状态转换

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

## 命令定义

### QueryState

查询当前状态，不改变状态机。

请求：

```json
{"cmd":"QueryState"}
```

成功响应：

```json
{"type":"Response","cmd":"QueryState","success":true,"state":"Home"}
```

### Start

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

### Stop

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

## 状态变更通知

当视景程序状态发生变化时，会主动向已连接客户端发送 `StateChanged` 消息。

示例：

```json
{"type":"StateChanged","oldState":"Home","newState":"WaitingForSimulatorData"}
{"type":"StateChanged","oldState":"WaitingForSimulatorData","newState":"Running"}
{"type":"StateChanged","oldState":"Running","newState":"Ended"}
{"type":"StateChanged","oldState":"Ended","newState":"Home"}
```

## 测试结果上报

当单轮仿真自然结束后，视景程序会向当前连接的客户端主动发送一条 `testResult` 消息，用于上报仿真结果摘要。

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

## 推荐交互时序

完整单轮自动化流程的推荐交互如下：

```text
自动化测试程序                       视景程序
      │                                │
      │── 连接 TCP ───────────────────►│
      │── QueryState ─────────────────►│
      │◄── Response(Home) ────────────│
      │                                │
      │── Start ──────────────────────►│
      │◄── Response(WaitingForSimulatorData)
      │◄── StateChanged(WaitingForSimulatorData)
      │                                │
      │   （仿真程序开始发送串口数据）  │
      │◄── StateChanged(Running) ─────│
      │                                │
      │   （等待仿真自然结束）         │
      │◄── StateChanged(Ended) ───────│
      │◄── testResult ────────────────│
      │                                │
      │── Stop ───────────────────────►│
      │◄── Response(Home) ────────────│
      │◄── StateChanged(Home) ────────│
```

## 错误处理约定

- 命令执行失败时，返回：
  - `type = "Response"`
  - `success = false`
  - `state = <当前状态>`
  - `error = <错误码>`
- 当前已定义的典型错误码为：
  - `InvalidStateTransition`：当前状态下不允许执行该命令

## 使用约束

- 自动化测试程序在发送 `Start` 前，应先通过 `QueryState` 确认当前状态为 `Home`。
- 进入 `Ended` 后，不会自动回到 `Home`；自动化测试程序应先接收当前轮次的 `testResult`，再显式发送 `Stop` 完成复位。
- 客户端应同时处理两类消息：
  - 针对命令的 `Response`
  - 异步推送的 `StateChanged`
  - 异步推送的 `testResult`
- `Start` 和 `Stop` 执行后，客户端应准备接收一条对应的 `Response`，以及后续状态变化通知。
- 正常单轮流程中，客户端应按 `StateChanged(Ended) -> testResult -> Stop -> Response(Home)` 的顺序完成收尾。

## 验证建议

- 联调时至少验证以下场景：
  - `Home` 状态下 `QueryState` 成功
  - `Home` 状态下 `Start` 成功
  - 非 `Home` 状态下 `Start` 失败
  - 非 `Home` 状态下 `Stop` 成功
  - `Home` 状态下 `Stop` 失败
  - `WaitingForSimulatorData -> Running -> Ended -> testResult -> Home` 流程完整
- 仓库内可使用 [`automation_verify.py`](/Users/mazhehua/projects/unity_simulator_auto_test/automation_verify.py) 进行接口联调验证。
