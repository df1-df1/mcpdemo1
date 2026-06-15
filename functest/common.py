"""functest 公共模块：连接配置、会话初始化、SSE 解析。"""

import json
import os
import uuid
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# 可通过环境变量覆盖，便于指向不同实例
MCP_URL = os.environ.get("MCP_URL", "http://127.0.0.1:8000/mcp")
MCP_TOKEN = os.environ.get("MCP_TEST_TOKEN", "test-secret-token")

# Streamable HTTP 要求 Accept 同时包含 json 与 event-stream
MCP_HEADERS = {
    "Authorization": f"Bearer {MCP_TOKEN}",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
MCP_HEADERS_NO_AUTH = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def initialize_body() -> dict:
    """构造 MCP initialize 请求体。"""
    return {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "functest", "version": "0.1.0"},
        },
    }


def init_http_session(client: httpx.Client) -> str:
    """完成 initialize + initialized 握手，返回 MCP-Session-Id。"""
    with client.stream("POST", MCP_URL, json=initialize_body()) as resp:
        if resp.status_code != 200:
            raise AssertionError(f"initialize failed: HTTP {resp.status_code}")
        session_id = resp.headers.get("mcp-session-id")
        parse_sse_response(resp)

    if not session_id:
        raise AssertionError("initialize did not return mcp-session-id")

    client.headers["MCP-Session-Id"] = session_id
    client.post(
        MCP_URL,
        json={"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
    )
    return session_id


@asynccontextmanager
async def mcp_sdk_session(*, read_timeout: float = 120.0):
    """基于 MCP Python SDK 的已初始化会话（适合 tools/call、tasks 等）。"""
    client = httpx.AsyncClient(
        headers=MCP_HEADERS,
        timeout=httpx.Timeout(30.0, read=read_timeout),
    )
    async with client:
        async with streamable_http_client(MCP_URL, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


def parse_sse_response(resp: httpx.Response) -> list[dict]:
    """解析 Streamable HTTP 返回的 SSE 流，提取 JSON-RPC 消息列表。"""
    events: list[dict[str, str | None]] = []
    current: dict[str, str | None] = {"event": None, "data": ""}
    for line in resp.iter_lines():
        if not line:
            if current["data"]:
                events.append(current.copy())
            current = {"event": None, "data": ""}
            continue
        if line.startswith("event:"):
            current["event"] = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            current["data"] += line.split(":", 1)[1].strip()
    if current["data"]:
        events.append(current)

    messages: list[dict] = []
    for event in events:
        try:
            messages.append(json.loads(event["data"]))
        except json.JSONDecodeError:
            messages.append({"raw": event["data"], "event": event["event"]})
    return messages


def progress_notifications(messages: list[dict]) -> list[dict]:
    """从 SSE 消息中筛选 notifications/progress 的 params。"""
    return [
        msg["params"]
        for msg in messages
        if isinstance(msg, dict) and msg.get("method") == "notifications/progress"
    ]


def assert_progress_monotonic(notifications: list[dict]) -> None:
    """MCP 规范要求 progress 值单调递增。"""
    previous = 0.0
    for note in notifications:
        progress = float(note["progress"])
        if progress <= previous:
            raise AssertionError(
                f"progress must increase monotonically: {previous} -> {progress}"
            )
        previous = progress
