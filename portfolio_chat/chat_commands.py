from enum import Enum
from typing import Any

from langchain_core.messages import BaseMessage

EXIT_KEYWORDS = {"exit", "quit", "bye", ":q"}


class ChatCommandResult(Enum):
  CONTINUE = "continue"
  STOP = "stop"


def handle_chat_command(
    user_input: str,
    history: list[BaseMessage],
    system_message: BaseMessage,
    available_tools: list[Any],
) -> ChatCommandResult | None:
  command = user_input.lower()
  if command in EXIT_KEYWORDS:
    print("Goodbye! Closing MCP session.")
    return ChatCommandResult.STOP

  if command == "/tools":
    for tool in available_tools:
      print(f"  - {tool.name}: {tool.description or 'No description'}")
    print()
    return ChatCommandResult.CONTINUE

  if command == "/reset":
    history[:] = [system_message]
    print("Conversation history cleared.\n")
    return ChatCommandResult.CONTINUE

  return None
