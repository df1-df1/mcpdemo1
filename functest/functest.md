# functest 功能测试说明

`functest/` 目录包含针对 MCP 测试服务器 6 个工具的端到端功能测试脚本，用于验证 [DESIGN.md](../DESIGN.md) 中定义的协议能力。

## 前置条件

1. 已安装 [uv](https://docs.astral.sh/uv/) 并完成项目依赖安装（项目根目录执行 `uv sync`）
2. 测试服务器已启动：

```bash
uv run mcp-test-server --host 127.0.0.1 --port 8000
```

默认端点：`http://127.0.0.1:8000/mcp`

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MCP_URL` | `http://127.0.0.1:8000/mcp` | MCP Streamable HTTP 端点 |
| `MCP_TEST_TOKEN` | `test-secret-token` | Bearer Token（须与服务器 `MCP_TEST_TOKEN` 一致） |

## 一键运行

```bash
cd functest
uv run python run_all.py
```

全部通过时输出 `All 6 tests passed.`，退出码 `0`；任一失败退出码 `1`。

预计耗时约 10–15 秒（`slow_progress` 3 步、`background_task` 3 秒）。

## 单独运行

```bash
cd functest

uv run python test_ping_info.py
uv run python test_sync_only_echo.py
uv run python test_protected_echo.py
uv run python test_slow_progress.py
uv run python test_cancellable_work.py
uv run python test_background_task.py
```

### 可选参数

**test_slow_progress.py**

```bash
uv run python test_slow_progress.py --steps 5          # 步数，默认 5
uv run python test_slow_progress.py --mode client      # 仅 MCP SDK 回调
uv run python test_slow_progress.py --mode sse         # 仅原始 HTTP SSE
uv run python test_slow_progress.py --mode all         # 两种模式都跑（默认）
```

**test_cancellable_work.py**

```bash
uv run python test_cancellable_work.py --duration 30     # 工具总时长（秒），默认 30
uv run python test_cancellable_work.py --wait 2        # 发取消前等待（秒），默认 2
uv run python test_cancellable_work.py --request-id 42 # JSON-RPC 请求 ID，默认 42
```

**test_background_task.py**

```bash
uv run python test_background_task.py --duration 3       # 任务时长（秒），默认 3
```

## 测试矩阵

| 脚本 | 工具 | 协议能力 | 验证内容 |
|------|------|----------|----------|
| `test_ping_info.py` | `ping_info` | Ping（说明） | 服务就绪，返回 ping 使用说明 |
| `test_sync_only_echo.py` | `sync_only_echo` | 同步基准 | `taskSupport=forbidden`，同步 echo 返回 |
| `test_protected_echo.py` | `protected_echo` | Authorization | 有效 Token 可调用；无/无效 Token 返回 401 且含 `WWW-Authenticate` |
| `test_slow_progress.py` | `slow_progress` | Progress | 收到 `notifications/progress`（单调递增），最终 `CallToolResult` |
| `test_cancellable_work.py` | `cancellable_work` | Cancellation | 发送 `notifications/cancelled` 后请求被中断，不返回成功结果 |
| `test_background_task.py` | `background_task` | Tasks | `tasks` 能力协商、`call_tool_as_task`、状态 `working→completed`、`tasks/result` |

## 各测试方法说明

### ping_info

- **方式**：MCP Python SDK（`mcp_sdk_session` + `call_tool`）
- **断言**：返回文本包含 `Server supports MCP ping`

### sync_only_echo

- **方式**：MCP SDK 同步 `tools/call`
- **断言**：`Echo: hello`

### protected_echo

- **方式**：SDK + 原始 HTTP（无鉴权头）
- **场景**：
  1. 携带有效 Bearer Token → `Authenticated echo: hi`
  2. 无 Token → `initialize` 返回 HTTP 401，`WWW-Authenticate` 含 `resource_metadata`
  3. 无效 Token → HTTP 401

### slow_progress

两种路径，对应 DESIGN.md 6.4 测试矩阵：

**client 模式**

- MCP SDK `call_tool`，注册 `progress_callback`（SDK 自动附带 `progressToken`）
- 断言：收到 N 条 progress 通知（N = steps），progress 单调递增，最终 `Completed N steps`

**sse 模式**

- 原始 HTTP：手动 `initialize` → `notifications/initialized` → `tools/call`
- 在 `_meta.progressToken` 中显式传入 token
- 解析 SSE 流中的 `notifications/progress` 与 `CallToolResult`

### cancellable_work

- **方式**：原始 HTTP + 多线程（因需固定 `requestId` 发取消通知）
- **流程**：
  1. 后台线程发起 `tools/call`（`cancellable_work`，较长 `duration`）
  2. 等待 `--wait` 秒后，主线程 POST `notifications/cancelled`（`requestId` 与调用一致）
  3. 断言：不出现 `Finished without cancellation`；通常收到 `Request cancelled` 错误或流提前结束

### background_task

- **方式**：MCP SDK experimental API
- **流程**：
  1. 检查 `initialize` 响应含 `capabilities.tasks`
  2. `list_tools` 确认 `background_task` 的 `taskSupport=optional`
  3. `call_tool_as_task` → 立即得 `taskId`
  4. `poll_task` 轮询至终端状态
  5. `get_task_result` 取 `CallToolResult`
- **断言**：状态经历 `working` → `completed`，结果为 `Task completed after {duration}s`

## Streamable HTTP 请求现象（SDK 测试）

使用 `mcp_sdk_session()` 的脚本（如 `test_ping_info.py`）在代码里往往只写了一次 `call_tool`，但服务器日志可能出现 **6 条** HTTP 记录，这是 **正常现象**，并非重复调用工具。

### 示例日志

运行 `test_ping_info.py` 时，服务端可能显示：

```
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 202 Accepted
2026-06-15 22:57:17 INFO:     127.0.0.1 - "GET /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:18 INFO:     127.0.0.1 - "DELETE /mcp HTTP/1.1" 200 OK
```

### 请求对应关系

| 顺序 | 日志 | 实际动作 | 触发来源 |
|------|------|----------|----------|
| 1 | `POST 200` | `initialize` 握手 | `session.initialize()` |
| 2 | `POST 202` | `notifications/initialized` | initialize 成功后 SDK 自动发送 |
| 3 | `GET 200` | 建立下行 SSE 长连接 | 收到 `initialized` 后 SDK 自动 `GET /mcp` |
| 4 | `POST 200` | `tools/call`（如 `ping_info`） | 测试脚本中的业务调用 |
| 5 | `POST 200` | `tools/list` | SDK 首次 `call_tool` 时拉取 output schema 做结果校验 |
| 6 | `DELETE 200` | 终止会话 | 退出 `mcp_sdk_session()` 时 SDK 自动清理 |

### 原因说明

1. **会话生命周期**：Streamable HTTP 要求先 `initialize` → `notifications/initialized`，再维持 `GET` 下行流；测试结束时会 `DELETE` 销毁会话。
2. **`202 Accepted`**：通知类消息（如 `notifications/initialized`）按规范 **不返回** JSON-RPC 响应体，故 HTTP 状态为 202。
3. **额外的 `tools/list`**：MCP Python SDK 在首次调用某工具时，若本地尚无该工具的 output schema，会先 `list_tools` 再校验 `CallToolResult`。
4. **并非工具重复执行**：第 4 条才是 `ping_info` 本身；其余均为协议握手、传输层与 SDK 行为。

若希望日志中请求更少、步骤更可控，可使用 `test_slow_progress.py --mode sse` 那种 **手动 HTTP** 方式；使用 SDK 时上述多条日志为预期现象。

其他 SDK 测试（`sync_only_echo`、`protected_echo`（有 Token 场景）、`background_task` 等）同样会包含握手与销毁请求，且可能因 `tools/list`、`tasks/get` 等产生 **更多** POST，属同一类行为。

### `test_slow_progress.py --mode client` 补充说明

命令：

```bash
uv run python test_slow_progress.py --steps 5 --mode client
```

服务端日志与 `test_ping_info.py` **同样是 6 条 HTTP 记录**，例如：

```
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 202 Accepted
2026-06-15 22:57:17 INFO:     127.0.0.1 - "GET /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:17 INFO:     127.0.0.1 - "POST /mcp HTTP/1.1" 200 OK
2026-06-15 22:57:18 INFO:     127.0.0.1 - "DELETE /mcp HTTP/1.1" 200 OK
```

与 `ping_info` 的差异不在 **HTTP 条数**，而在 **第 4 条 POST 的持续时间** 与 **Progress 的传递方式**：

| 对比项 | `test_ping_info.py` | `test_slow_progress --mode client` |
|--------|---------------------|-------------------------------------|
| HTTP 条数 | 6 | 6（相同） |
| 第 4 条 `POST` | `tools/call ping_info`，几乎瞬时结束 | `tools/call slow_progress`，约 **steps 秒**（`--steps 5` 约 5 秒） |
| Progress 在服务端日志 | 无 | **不会**多出 5 条 HTTP；progress 在同一 POST 的 SSE 流内推送 |
| 客户端可见输出 | 一行 `ping_info: ...` | 5 行 `[client] 1.0/5.0 - Step 1/5` … 加最终 `Completed 5 steps` |

**时间线（`--steps 5`）**：

```
客户端                              服务端日志
─────────────────────────────────────────────────────────
initialize()                    →  POST 200
notifications/initialized       →  POST 202
建立 GET 下行流                   →  GET 200（保持连接）
call_tool(slow_progress)        →  POST 200 开始（Content-Type: text/event-stream）
  ├─ SSE: notifications/progress  Step 1/5   } 约 1 秒/步，共 5 步
  ├─ SSE: notifications/progress  Step 2/5   } 均在同一条 POST 连接内
  ├─ ...
  └─ SSE: CallToolResult          Completed 5 steps
POST 结束                       →  该条 POST 200 在日志中落盘
_validate → tools/list            →  POST 200
退出 mcp_sdk_session()            →  DELETE 200
```

**要点**：

1. **`progress_callback` 不对应新的 HTTP 请求**：SDK 在 `call_tool` 时自动附带 `progressToken`；服务端在 `tools/call` 的 **SSE 响应流** 中推送 `notifications/progress`，SDK 解析后触发回调，故终端能看到 `[client] 1.0/5.0 - Step 1/5`，但 Uvicorn  access log 不会为每条 progress 多打一行。
2. **第 4、5 条 POST 之间会有约 5 秒间隔**：日志上两条 `POST 200` 不会紧挨着出现，中间是 `slow_progress` 在执行（每步 `sleep(1)`）。
3. **与 `--mode sse` 对比**：sse 模式通常只有 **3 条 POST**（`initialize`、`initialized`、`tools/call`）加握手，无 SDK 的 `tools/list` / `DELETE`；progress 同样出现在 `tools/call` 的 SSE 流里，需自行解析 `parse_sse_response`。


```
functest/
├── functest.md              # 本文档
├── common.py                # 连接配置、会话初始化、SSE 解析
├── run_all.py               # 一键运行全部测试
├── test_ping_info.py
├── test_sync_only_echo.py
├── test_protected_echo.py
├── test_slow_progress.py
├── test_cancellable_work.py
└── test_background_task.py
```

## 常见问题

**连接失败 / `000` HTTP 状态**

- 确认 `mcp-test-server` 已在 8000 端口运行：`curl -I http://127.0.0.1:8000/mcp`

**401 Unauthorized**

- 检查 `MCP_TEST_TOKEN` 是否与服务器环境变量一致（默认 `test-secret-token`）

**progress 通知为 0**

- 确认服务器代码中 `slow_progress` 已调用 `ctx.report_progress()`（见 `progress_demo.py`）
- 修改服务端后需重启 `mcp-test-server`

**cancellable_work 超时**

- 可适当增大 `--wait` 或检查取消通知是否使用了正确的 `requestId`
