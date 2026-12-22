import contextlib
import io
import unittest
from types import SimpleNamespace

from langchain_core.messages import HumanMessage, SystemMessage

from portfolio_chat.chat_commands import ChatCommandResult, handle_chat_command


class ChatCommandTests(unittest.TestCase):
  def test_reset_restores_only_the_system_message(self) -> None:
    system_message = SystemMessage(content="Use portfolio tools.")
    history = [
        system_message,
        HumanMessage(content="Previous question"),
    ]

    result = handle_chat_command("/reset", history, system_message, [])

    self.assertIs(result, ChatCommandResult.CONTINUE)
    self.assertEqual(history, [system_message])

  def test_exit_and_unknown_inputs_are_distinguished(self) -> None:
    system_message = SystemMessage(content="Use portfolio tools.")
    with contextlib.redirect_stdout(io.StringIO()):
      result = handle_chat_command("QUIT", [system_message], system_message, [])
    unknown = handle_chat_command(
        "Show my holdings",
        [system_message],
        system_message,
        [],
    )

    self.assertIs(result, ChatCommandResult.STOP)
    self.assertIsNone(unknown)

  def test_tools_command_lists_available_tools(self) -> None:
    system_message = SystemMessage(content="Use portfolio tools.")
    tool = SimpleNamespace(name="holdings", description="List holdings")
    output = io.StringIO()

    with contextlib.redirect_stdout(output):
      result = handle_chat_command(
          "/tools",
          [system_message],
          system_message,
          [tool],
      )

    self.assertIs(result, ChatCommandResult.CONTINUE)
    self.assertIn("holdings: List holdings", output.getvalue())
