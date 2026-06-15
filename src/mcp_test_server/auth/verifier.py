import os

from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from pydantic import AnyHttpUrl


def build_auth(base_url: str) -> RemoteAuthProvider:
    """Minimal Bearer token auth with RFC 9728 metadata (test only)."""
    token = os.environ.get("MCP_TEST_TOKEN", "test-secret-token")
    verifier = StaticTokenVerifier(
        tokens={
            token: {
                "client_id": "test-user",
                "scopes": ["mcp:tools"],
            },
        },
    )
    return RemoteAuthProvider(
        token_verifier=verifier,
        authorization_servers=[AnyHttpUrl("http://localhost:9000")],
        base_url=base_url,
    )
