from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError

from .mcp_auth import INDMONEY_MCP_URL, create_oauth_provider


@asynccontextmanager
async def connected_mcp_session() -> AsyncGenerator[ClientSession, None]:
  oauth_provider = create_oauth_provider()
  async with (
      httpx2.AsyncClient(auth=oauth_provider) as http_client,
      streamable_http_client(
          INDMONEY_MCP_URL,
          http_client=http_client,
      ) as (read_stream, write_stream),
      ClientSession(read_stream, write_stream) as session,
  ):
    try:
      await session.initialize()
    except MCPError as exc:
      if getattr(exc, "code", None) in {-32000, -32001}:
        raise RuntimeError(
            "INDmoney MCP rejected the OAuth credentials. Revoke this "
            "connection in INDmoney and restart the app to authorize again."
        ) from exc
      raise RuntimeError(f"INDmoney MCP initialization failed: {exc}") from exc
    yield session
