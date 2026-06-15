"""测试 sync_only_echo：同步工具基准（taskSupport=forbidden）。"""

import asyncio
import sys

from common import mcp_sdk_session


async def run() -> None:
    async with mcp_sdk_session() as session:
        result = await session.call_tool("sync_only_echo", {"message": "hello"})
        text = result.content[0].text if result.content else ""
        expected = "Echo: hello"
        if text != expected:
            raise AssertionError(f"unexpected result: {text!r}, expected {expected!r}")
        print("sync_only_echo:", text)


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
