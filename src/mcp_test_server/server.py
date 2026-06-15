import os

from fastmcp import FastMCP

from mcp_test_server.auth import build_auth
from mcp_test_server.tools import register_all


def create_mcp() -> FastMCP:
    host = os.environ.get("MCP_HTTP_HOST", "127.0.0.1")
    port = os.environ.get("MCP_HTTP_PORT", "8000")
    base_url = os.environ.get("MCP_BASE_URL", f"http://{host}:{port}")

    mcp = FastMCP(
        "mcp-test-server",
        auth=build_auth(base_url),
        tasks=True,
    )
    register_all(mcp)
    return mcp


mcp = create_mcp()
