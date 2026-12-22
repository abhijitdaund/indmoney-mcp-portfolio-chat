import unittest
from types import SimpleNamespace
from typing import Any

from portfolio_chat.mcp_tools import build_mcp_tools


class FakeMcpSession:
  def __init__(self, result: Any = None, error: Exception | None = None) -> None:
    self.result = result
    self.error = error
    self.call_args: tuple[str, dict[str, Any]] | None = None

  async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
    self.call_args = (name, arguments)
    if self.error is not None:
      raise self.error
    return self.result


class MCPToolTests(unittest.IsolatedAsyncioTestCase):
  async def test_removes_empty_enum_and_preserves_choices(self) -> None:
    session = FakeMcpSession(
        result=SimpleNamespace(content=[SimpleNamespace(text="Portfolio result")])
    )
    mcp_tool = SimpleNamespace(
        name="holdings",
        description="Fetch holdings.",
        input_schema={
            "type": "object",
            "properties": {
                "product_type": {
                    "type": "string",
                    "description": "Product type.",
                    "enum": ["", "MF", "STOCK"],
                }
            },
            "required": ["product_type"],
        },
    )

    [tool] = build_mcp_tools(session, [mcp_tool])
    result = await tool.ainvoke({"product_type": ""})

    self.assertEqual(result, "Portfolio result")
    self.assertNotIn("enum", tool.args["product_type"])
    self.assertIn(
        'Allowed values: "", "MF", "STOCK".',
        tool.args["product_type"]["description"],
    )
    self.assertEqual(session.call_args, ("holdings", {"product_type": ""}))

  async def test_builds_tool_from_mcp_schema_and_returns_tool_text(self) -> None:
    session = FakeMcpSession(
        result=SimpleNamespace(
            content=[SimpleNamespace(text="Portfolio result")]
        )
    )
    mcp_tool = SimpleNamespace(
        name="networth_snapshot",
        description="Fetch the portfolio snapshot.",
        input_schema={
            "type": "object",
            "properties": {"asset_type": {"type": "string"}},
            "required": ["asset_type"],
        },
    )

    [tool] = build_mcp_tools(session, [mcp_tool])
    result = await tool.ainvoke({"asset_type": "MF"})

    self.assertEqual(result, "Portfolio result")
    self.assertEqual(tool.args["asset_type"]["type"], "string")
    self.assertEqual(session.call_args, ("networth_snapshot", {"asset_type": "MF"}))

  async def test_converts_mcp_tool_failure_to_tool_result(self) -> None:
    session = FakeMcpSession(error=TimeoutError("late"))
    mcp_tool = SimpleNamespace(
        name="slow_tool",
        description=None,
        input_schema={"type": "object", "properties": {}},
    )
    [tool] = build_mcp_tools(session, [mcp_tool])

    result = await tool.ainvoke({})

    self.assertEqual(result, "Tool error: late")
