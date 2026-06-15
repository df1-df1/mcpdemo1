"""测试 ping_info 工具：确认服务就绪并返回 ping 使用说明。

前置条件：mcp-test-server 已启动（默认 http://127.0.0.1:8000/mcp）。
"""

import asyncio
import sys

from common import mcp_sdk_session


async def run() -> None:
    async with mcp_sdk_session() as session:
        result = await session.call_tool("ping_info", {})
        text = result.content[0].text if result.content else ""
        if "Server supports MCP ping" not in text:
            raise AssertionError(f"unexpected ping_info result: {text!r}")
        print("ping_info:", text)


def main() -> int:
    try:
        asyncio.run(run())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
