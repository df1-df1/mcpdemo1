import argparse
import os

from mcp_test_server.logging_config import uvicorn_log_config
from mcp_test_server.server import mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="MCP test server (Streamable HTTP)")
    parser.add_argument("--host", default=os.environ.get("MCP_HTTP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_HTTP_PORT", "8000")))
    args = parser.parse_args()

    mcp.run(
        transport="http",
        host=args.host,
        port=args.port,
        uvicorn_config={"log_config": uvicorn_log_config()},
    )


if __name__ == "__main__":
    main()
