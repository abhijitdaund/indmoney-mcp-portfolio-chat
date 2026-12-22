import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from portfolio_chat.chat_engine import run_model_turn


class StaticModel:
  def __init__(self, *responses: AIMessage) -> None:
    self.responses = list(responses)
    self.messages_received: list[list[BaseMessage]] = []

  async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
    self.messages_received.append(list(messages))
    return self.responses.pop(0)


class ModelToolLoopTests(unittest.IsolatedAsyncioTestCase):
  async def test_runs_tool_call_then_returns_final_answer(self) -> None:
    tool = SimpleNamespace(
        name="networth_snapshot",
        ainvoke=AsyncMock(return_value="Snapshot data"),
    )
    messages = [
        SystemMessage(content="Use portfolio tools."),
        HumanMessage(content="Fetch my portfolio"),
    ]

    model = StaticModel(
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "networth_snapshot",
                    "args": {},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        AIMessage(content="Your portfolio is worth $100."),
    )

    answer = await run_model_turn(
        model,
        messages,
        {"networth_snapshot": tool},
    )

    self.assertEqual(answer, "Your portfolio is worth $100.")
    tool.ainvoke.assert_awaited_once_with({})
    self.assertIsInstance(messages[2], AIMessage)
    self.assertIsInstance(messages[3], ToolMessage)
    self.assertEqual(messages[3].tool_call_id, "call-1")
    self.assertEqual(model.messages_received[0], messages[:2])

  async def test_rejects_tool_call_without_an_id(self) -> None:
    response = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "networth_snapshot",
                "args": {},
                "id": "call-1",
                "type": "tool_call",
            }
        ],
    )
    response.__dict__["tool_calls"][0]["id"] = None

    with self.assertRaisesRegex(RuntimeError, "did not include an ID"):
      await run_model_turn(StaticModel(response), [], {})

  async def test_rejects_non_object_tool_arguments(self) -> None:
    response = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "networth_snapshot",
                "args": {},
                "id": "call-1",
                "type": "tool_call",
            }
        ],
    )
    response.__dict__["tool_calls"][0]["args"] = ["not", "an", "object"]

    with self.assertRaisesRegex(TypeError, "must be an object"):
      await run_model_turn(
          StaticModel(response),
          [],
          {"networth_snapshot": SimpleNamespace()},
      )

  async def test_unknown_tool_call_is_reported_to_the_model(self) -> None:
    messages: list[BaseMessage] = [
        SystemMessage(content="Use portfolio tools.")
    ]

    answer = await run_model_turn(
        StaticModel(
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "unknown_tool",
                        "args": {},
                        "id": "call-unknown",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="I could not access that tool."),
        ),
        messages,
        {},
    )

    self.assertEqual(answer, "I could not access that tool.")
    self.assertEqual(
        messages[2].content,
        "Tool error: unknown MCP tool 'unknown_tool'.",
    )
