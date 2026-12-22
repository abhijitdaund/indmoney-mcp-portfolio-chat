import json
import time
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from langchain_core.tools import StructuredTool
from mcp.client.streamable_http import StreamableHTTPError
from mcp.shared.exceptions import MCPError


class MCPToolSession(Protocol):
  async def call_tool(
      self,
      name: str,
      arguments: dict[str, Any],
  ) -> Any: ...


def build_mcp_tools(
    session: MCPToolSession,
    mcp_tools: list[Any],
) -> list[StructuredTool]:
  tools = []
  for mcp_tool in mcp_tools:
    name = mcp_tool.name
    schema = _normalize_tool_schema(
        dict(mcp_tool.input_schema or {"type": "object", "properties": {}})
    )
    schema.setdefault("type", "object")

    def make_executor(tool_name: str) -> Callable[..., Awaitable[str]]:
      async def execute(**arguments: Any) -> str:
        print(f"[MCP] Calling {tool_name} with {arguments}...", flush=True)
        tool_started = time.perf_counter()
        try:
          result = await session.call_tool(tool_name, arguments=arguments)
          result_text = extract_mcp_text(result)
          print(
              f"[MCP] {tool_name} completed in "
              f"{time.perf_counter() - tool_started:.1f}s "
              f"({len(result_text)} characters).",
              flush=True,
          )
          return result_text
        except (
            MCPError,
            StreamableHTTPError,
            TimeoutError,
            ConnectionError,
        ) as exc:
          print(f"[MCP] {tool_name} failed: {exc}", flush=True)
          return f"Tool error: {exc}"

      return execute

    tools.append(
        StructuredTool.from_function(
            coroutine=make_executor(name),
            name=name,
            description=mcp_tool.description or f"INDmoney MCP tool: {name}",
            args_schema=schema,
        )
    )
  return tools


def _normalize_tool_schema(schema: Any) -> Any:
  if isinstance(schema, dict):
    normalized = {
        key: _normalize_tool_schema(value)
        for key, value in schema.items()
    }
    enum_values = normalized.get("enum")
    if isinstance(enum_values, list) and "" in enum_values:
      normalized.pop("enum")
      allowed_values = ", ".join(json.dumps(value) for value in enum_values)
      enum_description = f"Allowed values: {allowed_values}."
      description = normalized.get("description")
      normalized["description"] = (
          f"{description} {enum_description}"
          if isinstance(description, str) and description
          else enum_description
      )
    return normalized
  if isinstance(schema, list):
    return [_normalize_tool_schema(value) for value in schema]
  return schema


def extract_mcp_text(call_result: Any) -> str:
  parts = []
  for item in call_result.content:
    if hasattr(item, "text") and item.text:
      parts.append(item.text)
    elif hasattr(item, "data"):
      parts.append(json.dumps(item.data))
    else:
      parts.append(str(item))
  return "\n".join(parts) if parts else "(empty response)"
