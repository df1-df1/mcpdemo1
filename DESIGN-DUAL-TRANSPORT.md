# MCP 测试服务器 — 双传输兼容版设计文档

> **规范版本**: [MCP 2025-11-25](https://modelcontextprotocol.io/specification/2025-11-25/basic)（协议层）  
> **兼容传输**: [Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) + [HTTP+SSE 2024-11-05](https://modelcontextprotocol.io/specification/2024-11-05/basic/transports)  
> **技术栈**: Python 3.11+ · [uv](https://docs.astral.sh/uv/) · [FastMCP](https://gofastmcp.com) ≥ 2.14  
> **关联文档**: [DESIGN.md](./DESIGN.md)（Streamable HTTP 单传输版，工具与协议能力细节以该文档为准）

---

## 0. 文档定位

| 文档 | 传输策略 | 适用场景 |
|------|----------|----------|
| **DESIGN.md** | 仅 Streamable HTTP | 新客户端、Tasks、完整 Authorization 测试 |
| **DESIGN-DUAL-TRANSPORT.md**（本文） | Streamable HTTP + Legacy HTTP+SSE 并存 | 需验证旧客户端连通性与基础协议能力 |

本文在 `DESIGN.md` 基础上 **仅增量描述双传输挂载、端点、兼容策略与测试矩阵**；工具定义、五项能力实现代码、Auth 配置与 `DESIGN.md` 共用，不重复展开。

---

## 1. 目标与非目标

### 1.1 目标

- 同一进程、同一 `FastMCP` 实例，**同时**暴露：
  - **新版** Streamable HTTP：`POST/GET /mcp`
  - **旧版** HTTP+SSE：`GET /sse` + `POST /messages`
- 旧客户端可通过 `http://host:port/sse` 连接并完成 initialize / tools / ping 等基础流程
- 新客户端继续使用 `http://host:port/mcp`，完整支持 Tasks、Session、RFC 9728 等

### 1.2 非目标

- 不支持 stdio
- 不在旧传输上保证 Tasks 端到端（旧客户端通常无 `tasks` 能力，服务端对 legacy 连接做同步降级）
- 不在旧传输上保证 RFC 9728 OAuth 发现流程（可支持静态 Bearer Token）
- 不实现旧版 HTTP+SSE 的独立部署（必须与 Streamable HTTP 同进程挂载）

---

## 2. 双传输架构

### 2.1 总体架构

```
┌──────────────────────────────────────────────────────────────────┐
│                     MCP Test Server (单进程)                       │
│  ┌─────────────┐  ┌──────────────┐  ┌─────────────────────────┐  │
│  │  FastMCP    │  │  Tool Layer  │  │  Auth (共享)             │  │
│  │  (单实例)   │──│  demo tools  │──│  RemoteAuthProvider     │  │
│  └─────────────┘  └──────────────┘  └─────────────────────────┘  │
│         │                                                         │
│  ┌──────┴───────────────────────────────────────────────────┐  │
│  │              Starlette 组合 ASGI App                        │  │
│  │  ┌────────────────────────┐  ┌──────────────────────────┐  │  │
│  │  │ Streamable HTTP App    │  │ Legacy SSE App           │  │  │
│  │  │ transport="http"       │  │ transport="sse"          │  │  │
│  │  │ POST/GET /mcp          │  │ GET /sse, POST /messages │  │  │
│  │  └────────────────────────┘  └──────────────────────────┘  │  │
│  │  /.well-known/oauth-protected-resource (Auth 元数据)        │  │
│  └────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────┘
         ▲                                    ▲
         │                                    │
   新客户端 (Inspector)                  旧客户端 (SSETransport)
   URL: /mcp                             URL: /sse
```

### 2.2 端点对照

| 传输 | 端点 | 方法 | 规范 |
|------|------|------|------|
| **Streamable HTTP** | `/mcp` | POST | 所有 JSON-RPC 上行 |
| **Streamable HTTP** | `/mcp` | GET | 可选 SSE 下行推送 |
| **Legacy HTTP+SSE** | `/sse` | GET | 建立 SSE 长连接，首条 `endpoint` 事件 |
| **Legacy HTTP+SSE** | `/messages` | POST | 客户端发送 JSON-RPC（URL 由 `endpoint` 事件下发） |
| **共用** | `/.well-known/oauth-protected-resource` | GET | RFC 9728（主要服务 Streamable HTTP 客户端） |

FastMCP 默认 legacy 路径：
- SSE 连接：`/sse`
- 消息 POST：`/messages`

可通过 `http_app(path=..., transport="sse")` 调整 SSE 挂载路径；`/messages` 由 FastMCP 内部 `message_path` 配置。

### 2.3 客户端如何识别传输

按 [2025-11-25 Transports - Backwards Compatibility](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)：

```
新客户端探测流程:
  1. POST /mcp + InitializeRequest + Accept: application/json, text/event-stream
     → 成功 → 使用 Streamable HTTP
  2. 若 400/404/405 → GET 同一 URL，期望 SSE + endpoint 事件
     → 使用 Legacy HTTP+SSE

旧客户端典型流程:
  1. GET /sse → 收到 endpoint 事件（含 POST URL）
  2. POST /messages → 发送 JSON-RPC
  3. 响应经 SSE message 事件返回
```

本服务器 **同时提供两种入口**，客户端按自身能力选择，无需在同一 URL 上探测。

---

## 3. 实现设计

### 3.1 目录增量（相对 DESIGN.md）

```
src/mcp_test_server/
├── __main__.py          # 修改：组合 ASGI，支持 --dual-transport（默认开启）
├── asgi.py              # 新增：create_app() 双传输挂载
├── server.py            # 不变：共享 FastMCP 实例
├── tools/               # 不变
└── auth/                # 不变
```

### 3.2 ASGI 组合挂载（核心代码）

```python
# asgi.py
from starlette.applications import Starlette
from starlette.routing import Mount

from mcp_test_server.server import mcp


def create_app() -> Starlette:
    """同时挂载 Streamable HTTP 与 Legacy HTTP+SSE。"""
    streamable_app = mcp.http_app(path="/mcp", transport="http")
    legacy_sse_app = mcp.http_app(path="/sse", transport="sse")

    return Starlette(
        routes=[
            Mount("/", app=streamable_app),
            Mount("/", app=legacy_sse_app),
        ],
        lifespan=streamable_app.lifespan,
    )
```

要点：
- **同一 `mcp` 实例**生成两个 Starlette 子应用
- `lifespan` 必须来自 `streamable_app`（FastMCP session manager 初始化）
- Auth、`tasks=True`、工具注册在 `server.py` 一处配置，两传输共享

### 3.3 CLI 入口

```python
# __main__.py
import argparse
import uvicorn

from mcp_test_server.asgi import create_app
from mcp_test_server.server import mcp


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--dual-transport",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="同时启用 Streamable HTTP 与 Legacy HTTP+SSE（默认开启）",
    )
    args = parser.parse_args()

    if args.dual_transport:
        app = create_app()
    else:
        app = mcp.http_app(path="/mcp", transport="http")

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
```

| 命令 | 行为 |
|------|------|
| `uv run mcp-test-server` | 双传输（默认） |
| `uv run mcp-test-server --no-dual-transport` | 等同 DESIGN.md 单传输模式 |
| `uvicorn mcp_test_server.asgi:create_app --factory` | ASGI 部署 |

### 3.4 与 DESIGN.md 的差异汇总

| 项目 | DESIGN.md | 本文（双传输版） |
|------|-----------|------------------|
| 入口 | `mcp.run(transport="http")` | `uvicorn` + 组合 `Starlette` |
| 端点 | 仅 `/mcp` | `/mcp` + `/sse` + `/messages` |
| 依赖 | `fastmcp` | `fastmcp` + `uvicorn`（通常随 fastmcp 带入） |
| 工具/Auth | 相同 | 相同 |
| 测试矩阵 | 单列 | 新/旧两列 |

---

## 4. 五项能力 × 传输兼容矩阵

| 能力 | Streamable HTTP (`/mcp`) | Legacy HTTP+SSE (`/sse`) | 说明 |
|------|--------------------------|--------------------------|------|
| **Ping** | ✅ 完整 | ✅ 完整 | 协议层相同；legacy 经 SSE `message` 返回 |
| **Progress** | ✅ SSE 响应流 / GET 下行 | ✅ SSE `message` 事件 | 载体不同，语义相同 |
| **Cancellation** | ✅ `notifications/cancelled` | ✅ 同步请求可取消 | Task 取消见下行 |
| **Tasks** | ✅ 完整（task 模式） | ⚠️ 降级为同步 | 旧客户端无 tasks 能力协商 |
| **Authorization** | ✅ RFC 9728 + Bearer | ⚠️ 仅 Bearer（若客户端支持） | 旧客户端通常无元数据发现 |

### 4.1 Tasks 在 Legacy 上的降级策略

旧传输客户端调用 `background_task` 时：
- 客户端 **不** 附带 `task: {}` → 服务端按 `taskSupport: optional` **同步执行**
- 不测试 `tasks/get`、`tasks/cancel`、`tasks/result`
- 验收重点：工具能跑通、Progress 通知能收到

### 4.2 Authorization 在 Legacy 上的策略

- `RemoteAuthProvider` 对 `/sse`、`/messages` **同样生效**（FastMCP auth 挂在 server 层）
- 旧客户端须在 POST `/messages` 时带 `Authorization: Bearer <token>`（若实现支持）
- RFC 9728 `/.well-known/...` 与 `WWW-Authenticate` 主要为 Streamable HTTP 客户端服务；legacy 测试以 **静态 Token** 为主

---

## 5. 时序图

### 5.1 Legacy HTTP+SSE 初始化

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: GET /sse
    Server-->>Client: SSE: event=endpoint<br/>data={"url":"/messages?sessionId=..."}
    Client->>Server: POST /messages InitializeRequest
    Server-->>Client: SSE: event=message<br/>data=InitializeResult
    Client->>Server: POST /messages notifications/initialized
    Server-->>Client: HTTP 202 Accepted
```

### 5.2 Legacy Progress

```mermaid
sequenceDiagram
    participant Client
    participant Server

    Client->>Server: POST /messages tools/call<br/>progressToken=abc
    loop 每步
        Server-->>Client: SSE message: notifications/progress
    end
    Server-->>Client: SSE message: CallToolResult
```

### 5.3 双传输并存（部署视角）

```mermaid
flowchart LR
    subgraph clients [客户端]
        NC[新客户端]
        OC[旧客户端]
    end
    subgraph server [单进程 Server :8000]
        MCP["/mcp<br/>Streamable HTTP"]
        SSE["/sse + /messages<br/>Legacy HTTP+SSE"]
        AUTH["/.well-known/oauth-protected-resource"]
    end
    NC --> MCP
    NC --> AUTH
    OC --> SSE
```

---

## 6. 启动与客户端配置

### 6.1 启动

```bash
uv sync
uv run mcp-test-server --host 127.0.0.1 --port 8000

# 端点一览
# Streamable HTTP:  http://127.0.0.1:8000/mcp
# Legacy SSE:       http://127.0.0.1:8000/sse
# Auth metadata:    http://127.0.0.1:8000/.well-known/oauth-protected-resource
```

### 6.2 客户端 URL

| 客户端类型 | 连接 URL | Transport |
|------------|----------|-----------|
| MCP Inspector（新） | `http://127.0.0.1:8000/mcp` | Streamable HTTP |
| FastMCP Client | `StreamableHttpTransport(url=".../mcp")` | Streamable HTTP |
| 旧版 / 兼容客户端 | `http://127.0.0.1:8000/sse` | Legacy SSE |
| FastMCP Client（legacy） | `SSETransport(url=".../sse")` | Legacy SSE |

Bearer Token（两传输通用）：

```
Authorization: Bearer test-secret-token
```

### 6.3 双传输测试矩阵

| 测试项 | Streamable HTTP | Legacy HTTP+SSE |
|--------|-----------------|-----------------|
| Initialize | POST `/mcp` → 200 + Session-Id | GET `/sse` → endpoint → POST `/messages` |
| Ping | POST `/mcp` ping → `{}` | POST `/messages` ping → SSE message |
| Progress | SSE 响应流 progress 通知 | SSE message progress 通知 |
| Cancel | POST cancelled 通知 | POST `/messages` cancelled |
| Task 创建 | `task:{}` → CreateTaskResult | N/A（同步降级） |
| Task 轮询/取消 | tasks/get, tasks/cancel | N/A |
| Auth 401 | POST `/mcp` 无 Token | GET `/sse` 或 POST `/messages` 无 Token |
| Auth 成功 | Bearer + `/mcp` | Bearer + `/messages` |

---

## 7. 实现计划（相对 DESIGN.md 增量）

在 [DESIGN.md 第 8 节](./DESIGN.md#8-实现计划) Phase 1 完成后追加：

### Phase 1b — 双传输挂载（预计 0.5h）

- [ ] 新增 `asgi.py` — `create_app()` 双 Mount
- [ ] 修改 `__main__.py` — `uvicorn` 启动 + `--dual-transport` 开关
- [ ] 验证 `/mcp` 与 `/sse` 可同时 initialize

### Phase 4b — 双传输验证（预计 0.5h）

- [ ] Streamable HTTP 全矩阵（同 DESIGN.md）
- [ ] Legacy SSE：Initialize / Ping / Progress / Cancel / Bearer Auth
- [ ] 确认 Legacy 下 `background_task` 同步降级可完成

**总增量工时**：约 **1h**（在 DESIGN.md 实现基础上）

---

## 8. 风险与限制

| 风险 | 影响 | 缓解 |
|------|------|------|
| 两传输共享单 FastMCP 实例 | Session 模型不同，偶发边界问题 | 分传输独立测试；问题隔离到 transport 层 |
| Legacy 无 MCP-Session-Id | 与 Streamable HTTP 会话不互通 | 预期行为，文档标明 |
| Legacy 无 Tasks | 无法测 SEP-1686 旧客户端路径 | Tasks 测试仅走 `/mcp` |
| SSE 不支持 auto-reload | 开发体验 | 开发时用 `--no-dual-transport` 或 HTTP 单传输 + reload |
| 路径冲突 | Mount 顺序不当 | 固定先 streamable 后 legacy；路径前缀已分离 |
| FastMCP legacy SSE 维护模式 | 未来可能移除 | 文档标注 legacy；新功能仅保证 `/mcp` |

---

## 9. 版本选型建议

```
需要测旧客户端连通？
  ├─ 是 → 按本文实现（DESIGN-DUAL-TRANSPORT.md）
  └─ 否 → 按 DESIGN.md（更简单，推荐默认）

需要 Tasks + RFC 9728 完整测试？
  └─ 必须包含 Streamable HTTP（两文档均满足）

仅维护一套代码？
  └─ 实现双传输版即可；--no-dual-transport 等价单传输
```

---

## 10. 参考链接

- [DESIGN.md](./DESIGN.md) — 单传输版主设计
- [MCP 2025-11-25 Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) — Streamable HTTP + 向后兼容说明
- [MCP 2024-11-05 Transports](https://modelcontextprotocol.io/specification/2024-11-05/basic/transports) — Legacy HTTP+SSE
- [FastMCP Running Server — SSE Legacy](https://gofastmcp.com/deployment/running-server)
- [FastMCP Client Transports — SSETransport](https://gofastmcp.com/clients/transports)
- [FastMCP HTTP Deployment — ASGI Mount](https://gofastmcp.com/deployment/http)

---

*文档版本: 0.1.0 · 创建日期: 2026-06-15 · 双传输兼容增量设计*
