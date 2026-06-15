"""Demo tools for MCP protocol capabilities."""

from mcp_test_server.tools import cancel_demo, ping_demo, progress_demo, task_demo

__all__ = ["cancel_demo", "ping_demo", "progress_demo", "task_demo"]


def register_all(mcp) -> None:
    ping_demo.register(mcp)
    progress_demo.register(mcp)
    cancel_demo.register(mcp)
    task_demo.register(mcp)
