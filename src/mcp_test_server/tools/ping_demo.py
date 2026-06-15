def register(mcp) -> None:
    @mcp.tool(task=False)
    def ping_info() -> str:
        """Return ping capability notes (protocol handles ping automatically)."""
        return (
            "Server supports MCP ping. Send JSON-RPC method 'ping' to POST /mcp "
            "after initialize."
        )
