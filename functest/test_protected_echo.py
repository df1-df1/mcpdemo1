"""测试 protected_echo 与 Authorization（RFC 9728 最小 Bearer 鉴权）。

验证点：
- 有效 Token 可正常调用工具
- 无 Token / 无效 Token 在 initialize 阶段返回 401
- 401 响应包含 WWW-Authenticate（含 resource_metadata）
"""

import asyncio
import sys

import httpx

from common import MCP_HEADERS_NO_AUTH, MCP_TOKEN, MCP_URL, initialize_body, mcp_sdk_session


async def test_with_token() -> None:
    async with mcp_sdk_session() as session:
        result = await session.call_tool("protected_echo", {"message": "hi"})
        text = result.content[0].text if result.content else ""
        expected = "Authenticated echo: hi"
        if text != expected:
            raise AssertionError(f"unexpected result: {text!r}, expected {expected!r}")
        print("protected_echo (auth):", text)


def test_without_token() -> None:
    client = httpx.Client(headers=MCP_HEADERS_NO_AUTH, timeout=30.0)
    resp = client.post(MCP_URL, json=initialize_body())
    if resp.status_code != 401:
        raise AssertionError(f"expected 401 without token, got {resp.status_code}")
    www_auth = resp.headers.get("www-authenticate", "")
    if "resource_metadata" not in www_auth.lower():
        raise AssertionError(f"missing resource_metadata in WWW-Authenticate: {www_auth!r}")
    print("protected_echo (no auth): HTTP 401 with WWW-Authenticate")


def test_invalid_token() -> None:
    headers = {
        **MCP_HEADERS_NO_AUTH,
        "Authorization": "Bearer invalid-token",
    }
    client = httpx.Client(headers=headers, timeout=30.0)
    resp = client.post(MCP_URL, json=initialize_body())
    if resp.status_code != 401:
        raise AssertionError(f"expected 401 for invalid token, got {resp.status_code}")
    print("protected_echo (invalid token): HTTP 401")


async def run() -> None:
    await test_with_token()
    test_without_token()
    test_invalid_token()
    print(f"token used: {MCP_TOKEN[:4]}...")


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
