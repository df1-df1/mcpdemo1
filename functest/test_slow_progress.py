"""测试 slow_progress：Progress 通知与最终结果。

支持两种验证路径（对应 DESIGN.md 6.4）：
- client：MCP SDK progress_callback（自动附带 progressToken）
- sse：原始 HTTP SSE，在 _meta 中显式传入 progressToken
"""

import argparse
import asyncio
import sys
import uuid
from datetime import timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from common import (
    MCP_HEADERS,
    MCP_URL,
    assert_progress_monotonic,
    parse_sse_response,
    progress_notifications,
)


async def test_with_client(steps: int) -> list[dict]:
    """通过 SDK 回调接收 notifications/progress。"""
    progress_events: list[dict] = []

    async def on_progress(progress: float, total: float | None, message: str | None) -> None:
        event = {"progress": progress, "total": total, "message": message}
        progress_events.append(event)
        print(f"[client] {progress}/{total} - {message}")

    client = httpx.AsyncClient(headers=MCP_HEADERS, timeout=httpx.Timeout(30.0, read=60.0))
    async with client:
        async with streamable_http_client(MCP_URL, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(
                    "slow_progress",
                    {"steps": steps},
                    progress_callback=on_progress,
                    read_timeout_seconds=timedelta(seconds=60),
                )
                text = result.content[0].text if result.content else ""
                expected = f"Completed {steps} steps"
                if text != expected:
                    raise AssertionError(f"unexpected result: {text!r}, expected {expected!r}")
                print(f"[client] final: {text}")

    if len(progress_events) != steps:
        raise AssertionError(
            f"expected {steps} progress notifications, got {len(progress_events)}"
        )
    assert_progress_monotonic(progress_events)
    return progress_events


def test_with_sse(steps: int) -> list[dict]:
    """不经 SDK，直接解析 SSE 流中的 progress 与 CallToolResult。"""
    client = httpx.Client(headers=MCP_HEADERS, timeout=60.0)

    # 手动完成会话握手
    init_body = {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "functest", "version": "0.1.0"},
        },
    }
    with client.stream("POST", MCP_URL, json=init_body) as resp:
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

    call_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "slow_progress",
            "arguments": {"steps": steps},
            # 显式 progressToken，服务端据此推送 notifications/progress
            "_meta": {"progressToken": "functest-progress-token"},
        },
    }
    with client.stream("POST", MCP_URL, json=call_body) as resp:
        if resp.status_code != 200:
            raise AssertionError(f"tools/call failed: HTTP {resp.status_code}")
        messages = parse_sse_response(resp)

    notifications = progress_notifications(messages)
    for note in notifications:
        print(
            f"[sse] {note.get('progress')}/{note.get('total')} - {note.get('message')}"
        )

    if len(notifications) != steps:
        raise AssertionError(
            f"expected {steps} progress notifications, got {len(notifications)}"
        )
    assert_progress_monotonic(notifications)

    final = next(
        (msg for msg in messages if isinstance(msg, dict) and "result" in msg),
        None,
    )
    if final is None:
        raise AssertionError("missing CallToolResult in SSE stream")
    text = final["result"]["content"][0]["text"]
    expected = f"Completed {steps} steps"
    if text != expected:
        raise AssertionError(f"unexpected result: {text!r}, expected {expected!r}")
    print(f"[sse] final: {text}")
    return notifications


async def run(mode: str, steps: int) -> None:
    if mode in ("client", "all"):
        await test_with_client(steps)
    if mode in ("sse", "all"):
        test_with_sse(steps)


def main() -> int:
    parser = argparse.ArgumentParser(description="Functional test for slow_progress")
    parser.add_argument(
        "--mode",
        choices=("client", "sse", "all"),
        default="all",
        help="client: MCP SDK callback; sse: raw HTTP SSE; all: both",
    )
    parser.add_argument("--steps", type=int, default=5, help="number of progress steps")
    args = parser.parse_args()

    try:
        asyncio.run(run(args.mode, args.steps))
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
