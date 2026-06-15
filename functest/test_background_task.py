"""测试 background_task：MCP Tasks（experimental）完整流程。

验证点：
- initialize 声明 tasks 能力
- tools/list 中 background_task 的 taskSupport=optional
- tools/call + task 立即返回 CreateTaskResult
- poll_task 经历 working → completed
- tasks/result 返回 CallToolResult
"""

import argparse
import asyncio
import sys

from mcp import types

from common import mcp_sdk_session


async def test_background_task(duration: int) -> None:
    async with mcp_sdk_session(read_timeout=120.0) as session:
        caps = session.get_server_capabilities()
        if caps is None or caps.tasks is None:
            raise AssertionError("server did not advertise tasks capability")

        tools = await session.list_tools()
        background = next((tool for tool in tools.tools if tool.name == "background_task"), None)
        if background is None:
            raise AssertionError("background_task not found in tools/list")
        if background.execution is None or background.execution.taskSupport != "optional":
            raise AssertionError(
                f"expected taskSupport=optional, got {background.execution}"
            )

        # task 模式：不阻塞等待工具执行完毕
        created = await session.experimental.call_tool_as_task(
            "background_task",
            {"duration": duration},
        )
        task_id = created.task.taskId
        print(f"task created: {task_id}")

        seen_statuses: list[str] = []
        async for status in session.experimental.poll_task(task_id):
            seen_statuses.append(status.status)
            print(f"task status: {status.status}")

        if seen_statuses[-1] != "completed":
            raise AssertionError(f"expected completed, got timeline {seen_statuses}")

        if "working" not in seen_statuses:
            raise AssertionError(f"expected working status in timeline, got {seen_statuses}")

        result = await session.experimental.get_task_result(task_id, types.CallToolResult)
        text = result.content[0].text if result.content else ""
        expected = f"Task completed after {duration}s"
        if text != expected:
            raise AssertionError(f"unexpected result: {text!r}, expected {expected!r}")
        print("background_task result:", text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Functional test for background_task")
    parser.add_argument("--duration", type=int, default=3, help="task duration seconds")
    args = parser.parse_args()

    try:
        asyncio.run(test_background_task(args.duration))
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
