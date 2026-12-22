import time
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from .chat_commands import ChatCommandResult, handle_chat_command
from .mcp_client import connected_mcp_session
from .mcp_tools import build_mcp_tools
from .model_factory import create_chat_model


def message_to_text(message: BaseMessage) -> str:
  content = message.content
  if isinstance(content, str):
    return content
  if isinstance(content, list):
    text_parts = []
    for block in content:
      if isinstance(block, str):
        text_parts.append(block)
      elif isinstance(block, Mapping) and isinstance(block.get("text"), str):
        text_parts.append(block["text"])
    return "\n".join(text_parts)
  return str(content)


async def run_model_turn(
    model: Any,
    messages: list[BaseMessage],
    tools_by_name: Mapping[str, Any],
) -> str:
  turn = 0
  while True:
    turn += 1
    print(
        f"[Model] Sending request (turn {turn}); waiting for response...",
        flush=True,
    )
    started = time.perf_counter()
    response = await model.ainvoke(messages)
    elapsed = time.perf_counter() - started
    messages.append(response)

    tool_calls = response.tool_calls if isinstance(response, AIMessage) else []
    print(
        f"[Model] Response received in {elapsed:.1f}s; "
        f"{len(tool_calls)} tool call(s).",
        flush=True,
    )
    if not tool_calls:
      return message_to_text(response)

    for call in tool_calls:
      name = call["name"]
      call_id = call.get("id")
      if not call_id:
        raise RuntimeError(f"Model tool call {name!r} did not include an ID.")
      tool = tools_by_name.get(name)
      if tool is None:
        result_text = f"Tool error: unknown MCP tool {name!r}."
        print(f"[MCP] {result_text}", flush=True)
      else:
        arguments = call.get("args", {})
        if not isinstance(arguments, dict):
          raise TypeError(f"Arguments for MCP tool {name!r} must be an object.")
        result_text = str(await tool.ainvoke(arguments))
      messages.append(
          ToolMessage(
              content=result_text,
              tool_call_id=call_id,
              name=name,
          )
      )

    print("[Model] Sending MCP results back to Model...\n", flush=True)


async def run_chat_loop(
    input_provider: Callable[[], Awaitable[str]] | None = None,
    response_handler: Callable[[str], None] | None = None,
) -> None:
  model = create_chat_model()

  system_instruction = (
      "You are a portfolio analysis assistant connected to the user's "
      "read-only INDmoney MCP tools. Fetch relevant portfolio data before "
      "making numerical claims, cite exact numbers from tool outputs, and "
      "never invent holdings or prices."
  )

  system_message = SystemMessage(content=system_instruction)
  history: list[BaseMessage] = [system_message]
  print("Connecting to INDmoney MCP server...")
  async with connected_mcp_session() as session:
    tools_resp = await session.list_tools()
    mcp_tools = tools_resp.tools
    print(f"Connected. Loaded {len(mcp_tools)} tools.")
    print(
        "Commands: /tools (list tools), /reset (clear history), exit/quit to"
        " stop.\n"
    )

    tools = build_mcp_tools(session, mcp_tools)
    tools_by_name = {tool.name: tool for tool in tools}
    model_with_tools = model.bind_tools(tools)

    while True:
      if input_provider is not None:
        user_input = (await input_provider()).strip()
      else:
        try:
          user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
          print("\nExiting chat.")
          break

      if not user_input:
        continue

      command_result = handle_chat_command(
          user_input,
          history,
          system_message,
          mcp_tools,
      )
      if command_result is ChatCommandResult.STOP:
        break
      if command_result is ChatCommandResult.CONTINUE:
        continue

      print("Processing your message...", flush=True)
      history.append(HumanMessage(content=user_input))
      response_text = await run_model_turn(
          model_with_tools,
          history,
          tools_by_name,
      )
      response_text = response_text or "(Model returned no usable response)"
      if response_handler is None:
        print(f"\nModel: {response_text}\n", flush=True)
      else:
        response_handler(response_text)
