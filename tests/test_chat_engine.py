import os
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

import chat_engine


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


class ChatModelConfigurationTests(unittest.TestCase):
  @patch("chat_engine.init_chat_model")
  def test_uses_generic_provider_settings_and_legacy_google_key(
      self,
      init_chat_model: MagicMock,
  ) -> None:
    with patch.dict(
        os.environ,
        {
            "MODEL_PROVIDER": "google_genai",
            "MODEL_NAME": "gemini-2.5-flash",
            "GEMINI_API_KEY": "test-key",
        },
        clear=True,
    ):
      chat_engine.create_chat_model()

    init_chat_model.assert_called_once_with(
        model="gemini-2.5-flash",
        model_provider="google_genai",
        api_key="test-key",
    )

  @patch("chat_engine.init_chat_model")
  def test_rejects_empty_provider(self, init_chat_model: MagicMock) -> None:
    with patch.dict(os.environ, {"MODEL_PROVIDER": "  "}, clear=True):
      with self.assertRaisesRegex(RuntimeError, "must not be empty"):
        chat_engine.create_chat_model()
    init_chat_model.assert_not_called()

  @patch("chat_engine.init_chat_model")
  def test_rejects_unreplaced_api_key_placeholder(
      self,
      init_chat_model: MagicMock,
  ) -> None:
    with patch.dict(
        os.environ,
        {"MODEL_API_KEY": "your_provider_api_key"},
        clear=True,
    ):
      with self.assertRaisesRegex(RuntimeError, "placeholder"):
        chat_engine.create_chat_model()
    init_chat_model.assert_not_called()

  @patch("chat_engine.init_chat_model")
  def test_provider_specific_settings_override_generic_fallbacks(
      self,
      init_chat_model: MagicMock,
  ) -> None:
    with patch.dict(
        os.environ,
        {
            "MODEL_PROVIDER": "openai",
            "MODEL_NAME": "generic-model",
            "MODEL_API_KEY": "generic-key",
            "OPENAI_MODEL_NAME": "provider-model",
            "OPENAI_API_KEY": "provider-key",
        },
        clear=True,
    ):
      chat_engine.create_chat_model()

    init_chat_model.assert_called_once_with(
        model="provider-model",
        model_provider="openai",
        api_key="provider-key",
    )

  @patch("chat_engine.init_chat_model")
  def test_selects_defaults_for_openai_and_anthropic(
      self,
      init_chat_model: MagicMock,
  ) -> None:
    provider_defaults = [
        ("openai", "gpt-6.1-sol", "OPENAI_API_KEY"),
        ("anthropic", "claude-sonnet-4-6", "ANTHROPIC_API_KEY"),
    ]
    for provider, model_name, api_key_env in provider_defaults:
      with self.subTest(provider=provider):
        init_chat_model.reset_mock()
        with patch.dict(
            os.environ,
            {"MODEL_PROVIDER": provider, api_key_env: "provider-key"},
            clear=True,
        ):
          chat_engine.create_chat_model()

        expected_options: dict[str, Any] = {
            "model": model_name,
            "model_provider": provider,
            "api_key": "provider-key",
        }
        if provider == "anthropic":
          expected_options["temperature"] = 0.2
        init_chat_model.assert_called_once_with(**expected_options)


class LangChainToolTests(unittest.IsolatedAsyncioTestCase):
  async def test_removes_empty_enum_from_tool_schema_and_preserves_choices(
      self,
  ) -> None:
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

    [tool] = chat_engine.build_mcp_tools(session, [mcp_tool])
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

    [tool] = chat_engine.build_mcp_tools(session, [mcp_tool])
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
    [tool] = chat_engine.build_mcp_tools(session, [mcp_tool])

    result = await tool.ainvoke({})

    self.assertEqual(result, "Tool error: late")


class ModelToolLoopTests(unittest.IsolatedAsyncioTestCase):
  async def test_runs_tool_call_then_returns_final_answer(self) -> None:
    class FakeModel:
      def __init__(self) -> None:
        self.responses = [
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
        ]

      async def ainvoke(self, _messages: list[object]) -> AIMessage:
        assert _messages
        return self.responses.pop(0)

    tool = SimpleNamespace(
        name="networth_snapshot",
        ainvoke=AsyncMock(return_value="Snapshot data"),
    )
    messages = [
        SystemMessage(content="Use portfolio tools."),
        HumanMessage(content="Fetch my portfolio"),
    ]

    answer = await chat_engine.run_model_turn(
        FakeModel(),
        messages,
        {"networth_snapshot": tool},
    )

    self.assertEqual(answer, "Your portfolio is worth $100.")
    tool.ainvoke.assert_awaited_once_with({})
    self.assertIsInstance(messages[2], AIMessage)
    self.assertIsInstance(messages[3], ToolMessage)
    self.assertEqual(messages[3].tool_call_id, "call-1")


if __name__ == "__main__":
  unittest.main()
