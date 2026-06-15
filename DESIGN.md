# MCP 测试服务器 — 项目设计开发文档

> **规范版本**: [MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic)  
> **技术栈**: Python 3.11+ · [uv](https://docs.astral.sh/uv/) · [FastMCP](https://gofastmcp.com) ≥ 2.14  
> **传输**: [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)（唯一传输方式，不支持 stdio）  
> **目标**: 实现一个最小可运行的 MCP 测试服务器，覆盖 Progress、Cancellation、Tasks、Ping、Authorization 五项协议能力。  
> **双传输兼容版**: 见 [DESIGN-DUAL-TRANSPORT.md](./DESIGN-DUAL-TRANSPORT.md)（Streamable HTTP + Legacy HTTP+SSE 并存）

---

## 1. 项目概述

### 1.1 背景与目标

本项目用于 **验证 MCP 客户端/测试工具** 对 [MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic) 规范中核心能力的实现是否正确。服务器本身保持最小化：仅暴露少量演示工具，每个工具对应一项或多项待测能力。

**统一使用 Streamable HTTP 传输**：所有能力（含 Ping、Progress、Cancellation、Tasks、Authorization）均通过 HTTP 端点暴露，便于远程客户端与 MCP Inspector 端到端测试。

### 1.2 非目标

- 不支持 stdio 传输（不面向 Cursor/Claude Desktop 子进程模式）
- 不实现生产级 OAuth 授权服务器（Authorization 采用最小可测方案）
- 不实现 Resources / Prompts / Sampling 等与本测试无关的能力
- 不依赖 Redis 等外部中间件（Tasks 默认使用内存后端）
- 不兼容旧版 HTTP+SSE 传输（2024-11-05）

### 1.3 协议层 vs 传输层

```
┌─────────────────────────────────────────┐
│  MCP 协议层（与传输无关）                  │
│  Ping / Progress / Cancellation / Tasks │
│  Authorization / Tools / Lifecycle      │
├─────────────────────────────────────────┤
│  传输层（本项目唯一选择）                  │
│  Streamable HTTP（POST/GET + 可选 SSE）   │
└─────────────────────────────────────────┘
```

Ping、Progress、Cancellation、Tasks 是 **协议层能力**，不是 Streamable HTTP 专有；本项目选择 Streamable HTTP 作为唯一载体，是因为远程测试与 Authorization 均依赖 HTTP。

### 1.4 五项能力对照

| 能力 | 规范章节 | FastMCP 支持 |
|------|----------|--------------|
| **Ping** | [utilities/ping](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/ping) | 协议内置，框架自动处理 |
| **Progress** | [utilities/progress](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/progress) | `Progress` 依赖注入 |
| **Cancellation** | [utilities/cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation) | 框架处理 `notifications/cancelled` |
| **Tasks** | [utilities/tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks) | `task=True` + Docket 后端 |
| **Authorization** | [basic/authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) | `RemoteAuthProvider` / `TokenVerifier` |

---

## 2. 架构设计

### 2.1 总体架构

```
┌─────────────────────────────────────────────────────────────┐
│                     MCP Test Server                          │
│  ┌─────────────┐  ┌──────────────┐  ┌─────────────────────┐ │
│  │  FastMCP    │  │  Tool Layer  │  │  Auth               │ │
│  │  Core       │──│  demo tools  │──│  TokenVerifier      │ │
│  └─────────────┘  └──────────────┘  └─────────────────────┘ │
│         │                  │                    │            │
│  ┌──────┴──────────────────┴────────────────────┴──────┐    │
│  │         Streamable HTTP Transport                    │    │
│  │  POST /mcp  — 客户端上行（JSON 或 SSE 响应）          │    │
│  │  GET  /mcp  — 服务器下行推送（SSE，可选）             │    │
│  │  /.well-known/oauth-protected-resource — Auth 元数据  │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
         ▲
         │
   MCP Inspector / HTTP Client（Bearer Token）
```

### 2.2 Streamable HTTP 端点

| 端点 | 方法 | 用途 |
|------|------|------|
| `/mcp` | POST | 发送所有 JSON-RPC 消息（initialize、tools/call、ping 等） |
| `/mcp` | GET | 可选 SSE 流，接收服务器主动推送 |
| `/.well-known/oauth-protected-resource` | GET | RFC 9728 Protected Resource Metadata |
| `/.well-known/oauth-protected-resource/mcp` | GET | 路径感知元数据（若挂载在 `/mcp`） |

**响应模式**（由服务器按请求复杂度选择）：
- 简单请求 → `Content-Type: application/json`（单次 JSON 响应）
- 长操作 / 需推送 → `Content-Type: text/event-stream`（SSE 流，承载 progress 通知等）

**会话**：初始化后通过 `MCP-Session-Id` 头维持会话；客户端后续请求须携带该头。

### 2.3 启动命令

```bash
uv run mcp-test-server --host 127.0.0.1 --port 8000
# 默认监听 http://127.0.0.1:8000/mcp
```

### 2.4 目录结构（规划）

```
mcpdemo1/
├── DESIGN.md                 # Streamable HTTP 单传输版（本文档）
├── DESIGN-DUAL-TRANSPORT.md  # 双传输兼容版（+ Legacy HTTP+SSE）
├── README.md                 # 快速启动与测试说明
├── pyproject.toml            # uv 项目配置
├── .python-version           # Python 版本锁定
├── .env.example              # 环境变量示例
└── src/
    └── mcp_test_server/
        ├── __init__.py
        ├── __main__.py       # CLI 入口（Streamable HTTP）
        ├── server.py         # FastMCP 实例与工具注册
        ├── tools/
        │   ├── __init__.py
        │   ├── ping_demo.py      # ping 说明工具（协议层自动处理 ping）
        │   ├── progress_demo.py  # Progress 演示
        │   ├── cancel_demo.py    # Cancellation 演示
        │   └── task_demo.py      # Tasks 演示
        └── auth/
            ├── __init__.py
            └── verifier.py   # 最小 Token 校验 + Protected Resource Metadata
```

---

## 3. 协议能力详细设计

### 3.1 Ping

#### 规范要点

- 任一方可发送 `ping` 请求，对方须立即返回空 `result: {}`
- 用于连接保活与超时检测
- 初始化阶段在 `initialized` 通知之前，仅允许 ping 与 logging 请求

#### 实现方案

**无需自定义代码**。FastMCP / MCP SDK 在协议层自动响应 `ping` 方法。

额外提供一个只读工具 `ping_info`，返回服务器能力与 ping 使用说明，便于测试人员确认服务已就绪：

```python
@mcp.tool()
def ping_info() -> str:
    """返回服务器 ping 能力说明（协议层自动处理 ping 请求）。"""
    return "Server supports MCP ping. Send JSON-RPC method 'ping' to verify connectivity."
```

#### HTTP 传输要点

- 客户端通过 `POST /mcp` 发送 `ping` 请求，须带 `Accept: application/json, text/event-stream`
- 简单 ping 响应为 `application/json`：`{"jsonrpc":"2.0","id":1,"result":{}}`
- 初始化后须携带 `MCP-Session-Id` 与 `MCP-Protocol-Version: 2025-11-25` 头

#### 验收标准

- [ ] `POST /mcp` 发送 `{"method": "ping", "id": 1}` 收到 `{"result": {}}`
- [ ] 响应延迟 < 1s

---

### 3.2 Progress

#### 规范要点

1. 请求方在 `params._meta.progressToken` 中携带 token（string 或 integer，会话内唯一）
2. 接收方通过 `notifications/progress` 发送进度通知：

```json
{
  "method": "notifications/progress",
  "params": {
    "progressToken": "abc123",
    "progress": 50,
    "total": 100,
    "message": "Processing step 2/4..."
  }
}
```

3. `progress` 值必须单调递增；`total` 和 `message` 可选
4. Task 场景下，同一 `progressToken` 贯穿任务生命周期直至终端状态

#### 实现方案

使用 FastMCP `Progress` 依赖注入：

```python
from fastmcp import FastMCP
from fastmcp.dependencies import Progress

@mcp.tool()
async def slow_progress(steps: int = 5, progress: Progress = Progress()) -> str:
    """模拟多步操作并上报进度。"""
    await progress.set_total(steps)
    for i in range(steps):
        await progress.set_message(f"Step {i + 1}/{steps}")
        await asyncio.sleep(1)
        await progress.increment()
    return f"Completed {steps} steps"
```

**同步模式**与 **Task 模式**均可使用同一套 Progress API。

#### HTTP 传输要点

- 长耗时 `tools/call` 建议服务器返回 **SSE 流**，在流中推送 `notifications/progress`，最终返回 `CallToolResult`
- 客户端断开 SSE **不等于**取消；取消须显式发 `notifications/cancelled`

#### 验收标准

- [ ] `POST /mcp` 的 `tools/call` 请求附带 `_meta.progressToken`
- [ ] 通过 SSE 流或 GET 下行流收到 `notifications/progress`，`progress` 单调递增
- [ ] 最终收到工具调用结果
- [ ] Task 模式下，progress 通知在 `CreateTaskResult` 返回后仍持续，直至任务结束

---

### 3.3 Cancellation

#### 规范要点

Cancellation 分两种路径：

| 场景 | 机制 | 消息 |
|------|------|------|
| 普通同步请求 | `notifications/cancelled` | `{ requestId, reason? }` |
| Task 增强请求 | `tasks/cancel` | 返回最终 task 状态 `cancelled` |

行为要求：
- 收到取消通知后 **不应** 再发送原请求的响应
- `initialize` 请求不可被取消
- 存在竞态：取消通知可能在完成后到达，须优雅处理

#### 实现方案

**普通取消** — 编写可中断的长耗时工具：

```python
@mcp.tool()
async def cancellable_work(duration: int = 30) -> str:
    """可被 notifications/cancelled 中断的长时间操作。"""
    for i in range(duration):
        await asyncio.sleep(1)
        # FastMCP 在检测到取消时抛出 CancelledError
    return "Finished without cancellation"
```

FastMCP 在工具执行期间监听 `notifications/cancelled`，取消时中断协程。

**Task 取消** — 由 `task_demo` 工具覆盖（见 3.4），客户端调用 `tasks/cancel`。

#### 验收标准

- [ ] 对 `cancellable_work` 发起调用后发送 `notifications/cancelled`
- [ ] 服务器停止处理，不返回最终结果（或返回取消错误）
- [ ] 对 task 工具调用 `tasks/cancel` 后状态变为 `cancelled`

---

### 3.4 Tasks

#### 规范要点

Tasks 在 2025-11-25 中标记为 **experimental**，核心流程：

```
Client                          Server
  │── tools/call + task ──────────▶│
  │◀── CreateTaskResult ───────────│  (立即返回 taskId)
  │── tasks/get (poll) ───────────▶│
  │◀── Task (status: working) ─────│
  │◀── notifications/progress ─────│  (可选)
  │── tasks/result ───────────────▶│  (阻塞至完成)
  │◀── CallToolResult ─────────────│
```

**能力协商** — 服务器在 `initialize` 响应中声明：

```json
{
  "capabilities": {
    "tasks": {
      "list": {},
      "cancel": {},
      "requests": {
        "tools": { "call": {} }
      }
    }
  }
}
```

**工具级协商** — `tools/list` 中 `execution.taskSupport`:
- `"forbidden"` (默认): 不支持 task
- `"optional"`: 客户端可选 task 或同步
- `"required"`: 必须 task 调用

**Task 状态机**:

```
working → completed | failed | cancelled | input_required
input_required → working | completed | failed | cancelled
终端状态: completed, failed, cancelled
```

#### 实现方案

```python
from fastmcp import FastMCP
from fastmcp.dependencies import Progress

mcp = FastMCP("mcp-test-server", tasks=True)

@mcp.tool(task=True)
async def background_task(duration: int = 10, progress: Progress = Progress()) -> str:
    """后台任务：演示 task 创建、进度、结果获取与取消。"""
    await progress.set_total(duration)
    for i in range(duration):
        await progress.set_message(f"Working... {i + 1}/{duration}")
        await asyncio.sleep(1)
        await progress.increment()
    return f"Task completed after {duration}s"
```

配置要点：
- 服务器构造时 `tasks=True` 启用全局 task 能力
- 默认 Docket 后端 `memory://`（零配置）
- 环境变量 `FASTMCP_DOCKET_URL=redis://...` 可切换 Redis（可选）

额外提供一个同步专用工具作对比：

```python
@mcp.tool(task=False)  # execution.taskSupport = "forbidden"
async def sync_only_echo(message: str) -> str:
    return f"Echo: {message}"
```

#### 验收标准

- [ ] `initialize` 响应包含 `capabilities.tasks`
- [ ] `tools/call` + `task: {}` 立即返回 `CreateTaskResult`
- [ ] `tasks/get` 轮询可见状态变化
- [ ] `tasks/result` 返回完整 `CallToolResult`
- [ ] `tasks/cancel` 可将运行中任务置为 `cancelled`
- [ ] `tasks/list` 可列出任务

---

### 3.5 Authorization

#### 规范要点

- Streamable HTTP 传输须实现 OAuth 2.1 授权框架
- MCP Server 作为 **Resource Server**，须实现 RFC 9728 Protected Resource Metadata
- 客户端通过以下方式发现授权服务器：
  1. `401` 响应的 `WWW-Authenticate` 头（含 `resource_metadata` URL）
  2. Well-Known URI: `/.well-known/oauth-protected-resource[/path]`

#### 实现方案（最小可测）

采用 FastMCP `RemoteAuthProvider` + 自定义 `TokenVerifier`，不部署完整 OAuth AS：

```python
from fastmcp import FastMCP
from fastmcp.server.auth import RemoteAuthProvider, TokenVerifier
from pydantic import AnyHttpUrl

class TestTokenVerifier(TokenVerifier):
  """校验固定测试 Token，用于自动化测试。"""

  async def verify_token(self, token: str) -> dict | None:
      expected = os.environ.get("MCP_TEST_TOKEN", "test-secret-token")
      if token == expected:
          return {"sub": "test-user", "scope": "mcp:tools"}
      return None

auth = RemoteAuthProvider(
    token_verifier=TestTokenVerifier(),
    authorization_servers=[AnyHttpUrl("http://localhost:9000")],  # 占位 AS
    base_url="http://localhost:8000",
)

mcp = FastMCP("mcp-test-server", auth=auth)
```

HTTP 启动时自动暴露：
- `GET /.well-known/oauth-protected-resource` — RFC 9728 元数据
- 无 Token 请求返回 `401` + `WWW-Authenticate` 挑战

受保护工具示例：

```python
@mcp.tool()
def protected_echo(message: str) -> str:
    """需要 Bearer Token 才能调用的工具。"""
    return f"Authenticated echo: {message}"
```

#### 测试 Token

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `MCP_TEST_TOKEN` | `test-secret-token` | 有效 Bearer Token |
| `MCP_HTTP_HOST` | `127.0.0.1` | HTTP 监听地址 |
| `MCP_HTTP_PORT` | `8000` | HTTP 监听端口 |

#### 验收标准

- [ ] 无 Token 访问 HTTP 端点返回 `401`
- [ ] `WWW-Authenticate` 含 `resource_metadata` URL
- [ ] `GET /.well-known/oauth-protected-resource` 返回合法 JSON（含 `authorization_servers`）
- [ ] 携带 `Authorization: Bearer test-secret-token` 可正常调用工具
- [ ] 无效 Token 返回 `401`

---

## 4. 工具清单

| 工具名 | 模式 | 演示能力 | taskSupport |
|--------|------|----------|-------------|
| `ping_info` | 同步 | Ping（说明） | forbidden |
| `slow_progress` | 同步 | Progress | forbidden |
| `cancellable_work` | 同步 | Cancellation | forbidden |
| `background_task` | 异步 Task | Tasks + Progress + Task Cancel | optional |
| `sync_only_echo` | 同步 | 对比基准 | forbidden |
| `protected_echo` | 同步 | Authorization | forbidden |

---

## 5. 依赖与版本

### 5.1 pyproject.toml（规划）

```toml
[project]
name = "mcp-test-server"
version = "0.1.0"
description = "Minimal MCP test server for Progress, Cancellation, Tasks, Ping, Authorization"
requires-python = ">=3.11"
dependencies = [
    "fastmcp>=2.14.0",
]

[project.scripts]
mcp-test-server = "mcp_test_server.__main__:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/mcp_test_server"]
```

### 5.2 版本约束说明

| 包 | 版本 | 原因 |
|----|------|------|
| `fastmcp` | ≥ 2.14.0 | 原生支持 MCP 2025-11-25 Tasks (SEP-1686) |
| Python | ≥ 3.11 | FastMCP 推荐版本 |

---

## 6. 启动与测试

### 6.1 初始化

```bash
# 安装 uv（如未安装）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 创建环境并安装依赖
cd mcpdemo1
uv sync
```

### 6.2 运行

```bash
# 启动 Streamable HTTP 服务（唯一模式）
uv run mcp-test-server --host 127.0.0.1 --port 8000

# 服务端点
# MCP:      http://127.0.0.1:8000/mcp
# Metadata: http://127.0.0.1:8000/.well-known/oauth-protected-resource
```

### 6.3 客户端连接

使用支持 **Streamable HTTP** 的 MCP 客户端或 [MCP Inspector](https://modelcontextprotocol.io/docs/tools/inspector)，配置远程 URL：

```
URL:   http://127.0.0.1:8000/mcp
Token: test-secret-token   # Authorization: Bearer <token>
```

HTTP 请求头示例：

```http
POST /mcp HTTP/1.1
Host: 127.0.0.1:8000
Content-Type: application/json
Accept: application/json, text/event-stream
Authorization: Bearer test-secret-token
MCP-Protocol-Version: 2025-11-25
MCP-Session-Id: <初始化后获得>
```

### 6.4 MCP Inspector 测试矩阵

| 测试项 | 操作 | 预期 |
|--------|------|------|
| Ping | 发送 `ping` 请求 | 空 result |
| Progress | 调用 `slow_progress`，带 progressToken | 收到 progress 通知 |
| Cancel | 调用 `cancellable_work`，发送 cancelled 通知 | 操作中断 |
| Task 创建 | 调用 `background_task`（task 模式） | 立即得 taskId |
| Task 轮询 | `tasks/get` | status 从 working → completed |
| Task 取消 | `tasks/cancel` | status = cancelled |
| Auth 401 | HTTP 无 Token 访问 | 401 + WWW-Authenticate |
| Auth 成功 | HTTP + Bearer Token | 工具正常返回 |

---

## 7. 时序图

### 7.1 初始化与会话（Streamable HTTP）

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /mcp InitializeRequest
    Server->>Client: InitializeResult<br/>MCP-Session-Id: xxx
    Client->>Server: POST /mcp notifications/initialized<br/>MCP-Session-Id: xxx
    Server->>Client: 202 Accepted
```

### 7.2 Progress（同步工具 + SSE）

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /mcp tools/call slow_progress<br/>progressToken=abc
    Note over Server: 响应 Content-Type: text/event-stream
    loop 每步
        Server-->>Client: SSE: notifications/progress
    end
    Server-->>Client: SSE: CallToolResult
```

### 7.3 Cancellation（同步工具）

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /mcp tools/call cancellable_work (id=5)
    Note over Server: SSE 流处理中
    Client->>Server: POST /mcp notifications/cancelled (id=5)
    Server->>Client: 202 Accepted
    Note over Server: 停止处理，不返回最终结果
```

### 7.4 Tasks + Progress + Cancel

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /mcp tools/call background_task + task:{}
    Server->>Client: CreateTaskResult (taskId, working)

    par 轮询
        Client->>Server: POST /mcp tasks/get
        Server->>Client: Task (working)
    and 进度
        Server-->>Client: SSE: notifications/progress
    end

    alt 正常完成
        Client->>Server: POST /mcp tasks/result
        Server->>Client: CallToolResult
    else 取消
        Client->>Server: POST /mcp tasks/cancel
        Server->>Client: Task (cancelled)
    end
```

### 7.5 Authorization

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /mcp (无 Token)
    Server-->>Client: 401 WWW-Authenticate

    Client->>Server: GET /.well-known/oauth-protected-resource
    Server-->>Client: metadata (authorization_servers)

    Note over Client: 获取/使用测试 Token

    Client->>Server: POST /mcp<br/>Authorization: Bearer test-secret-token
    Server->>Client: 200 MCP Response
```

---

## 8. 实现计划

### Phase 1 — 项目脚手架（预计 0.5h）

- [ ] `uv init` + `pyproject.toml`
- [ ] 包结构 `src/mcp_test_server/`
- [ ] CLI 入口 `__main__.py`（Streamable HTTP，`mcp.run(transport="http")`）
- [ ] `server.py` — FastMCP 实例 + `RemoteAuthProvider` + `tasks=True`

### Phase 2 — 核心工具（预计 1h）

- [ ] `progress_demo.py` — slow_progress
- [ ] `cancel_demo.py` — cancellable_work
- [ ] `task_demo.py` — background_task
- [ ] `ping_info` 工具

### Phase 3 — Authorization（预计 0.5h）

- [ ] `auth/verifier.py` — TestTokenVerifier
- [ ] RFC 9728 元数据端点验证
- [ ] `protected_echo` 工具

### Phase 4 — 文档与验证（预计 0.5h）

- [ ] `README.md` 快速启动
- [ ] `.env.example`
- [ ] MCP Inspector 手动测试通过

---

## 9. 风险与限制

| 风险 | 影响 | 缓解 |
|------|------|------|
| Tasks 仍为 experimental | API 可能变更 | 锁定 fastmcp / mcp SDK 版本 |
| Authorization 无真实 AS | 无法端到端测 OAuth 授权码流程 | 仅测 RFC 9728 元数据 + Token 校验 |
| memory:// 后端 | 重启丢任务 | 测试场景可接受；生产换 Redis |
| FastMCP 2.14 pin mcp<1.23 | 依赖版本冲突 | pyproject 中显式约束 |
| 仅 HTTP 无 stdio | Cursor/Claude Desktop 子进程模式不可用 | 使用 MCP Inspector 或支持远程 HTTP 的客户端 |
| 本地绑定 127.0.0.1 | 规范建议防 DNS rebinding | 默认只监听 localhost |

---

## 10. 参考链接

- [MCP 2025-11-25 Overview](https://modelcontextprotocol.io/specification/2025-11-25/basic)
- [Progress](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/progress)
- [Cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)
- [Tasks](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/tasks)
- [Ping](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/ping)
- [Authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
- [Lifecycle & Capability Negotiation](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)
- [Transports (Streamable HTTP)](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- [FastMCP Background Tasks](https://gofastmcp.com/v2/servers/tasks)
- [FastMCP Authentication](https://gofastmcp.com/servers/auth/authentication)
- [uv 文档](https://docs.astral.sh/uv/)

---

*文档版本: 0.2.0 · 更新日期: 2026-06-15 · 变更: 移除 stdio，统一 Streamable HTTP*
