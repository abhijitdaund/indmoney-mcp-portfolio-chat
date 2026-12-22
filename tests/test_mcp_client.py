import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from mcp.shared.exceptions import MCPError

from portfolio_chat.mcp_client import connected_mcp_session


class AsyncContextManager:
  def __init__(self, value: object) -> None:
    self.value = value
    self.exit_count = 0

  async def __aenter__(self) -> object:
    return self.value

  async def __aexit__(self, *_: object) -> bool:
    self.exit_count += 1
    return False


class MCPClientLifecycleTests(unittest.IsolatedAsyncioTestCase):
  def _patch_connection(self, initialize_error: Exception | None = None):
    session = SimpleNamespace(initialize=AsyncMock())
    if initialize_error is not None:
      session.initialize.side_effect = initialize_error

    http_client = object()
    http_context = AsyncContextManager(http_client)
    transport_context = AsyncContextManager(("read-stream", "write-stream"))
    session_context = AsyncContextManager(session)
    patchers = [
        patch(
            "portfolio_chat.mcp_client.create_oauth_provider",
            return_value="oauth-provider",
        ),
        patch(
            "portfolio_chat.mcp_client.httpx2.AsyncClient",
            return_value=http_context,
        ),
        patch(
            "portfolio_chat.mcp_client.streamable_http_client",
            return_value=transport_context,
        ),
        patch(
            "portfolio_chat.mcp_client.ClientSession",
            return_value=session_context,
        ),
    ]
    for patcher in patchers:
      patcher.start()
      self.addCleanup(patcher.stop)

    return session, http_context, transport_context, session_context

  async def test_closes_connection_resources_after_use(self) -> None:
    session, http_context, transport_context, session_context = (
        self._patch_connection()
    )

    with self.assertRaisesRegex(ValueError, "caller failure"):
      async with connected_mcp_session() as connected_session:
        self.assertIs(connected_session, session)
        session.initialize.assert_awaited_once_with()
        raise ValueError("caller failure")

    self.assertEqual(http_context.exit_count, 1)
    self.assertEqual(transport_context.exit_count, 1)
    self.assertEqual(session_context.exit_count, 1)

  async def test_translates_auth_initialization_error_and_closes_resources(
      self,
  ) -> None:
    session, http_context, transport_context, session_context = (
        self._patch_connection(MCPError(-32000, "unauthorized"))
    )

    with self.assertRaisesRegex(RuntimeError, "rejected the OAuth credentials"):
      async with connected_mcp_session():
        self.fail("A failed initialization must not yield the session")

    session.initialize.assert_awaited_once_with()
    self.assertEqual(http_context.exit_count, 1)
    self.assertEqual(transport_context.exit_count, 1)
    self.assertEqual(session_context.exit_count, 1)

  async def test_translates_other_initialization_errors_and_closes_resources(
      self,
  ) -> None:
    _, http_context, transport_context, session_context = self._patch_connection(
        MCPError(-1, "server unavailable")
    )

    with self.assertRaisesRegex(RuntimeError, "initialization failed"):
      async with connected_mcp_session():
        self.fail("A failed initialization must not yield the session")

    self.assertEqual(http_context.exit_count, 1)
    self.assertEqual(transport_context.exit_count, 1)
    self.assertEqual(session_context.exit_count, 1)


if __name__ == "__main__":
  unittest.main()
