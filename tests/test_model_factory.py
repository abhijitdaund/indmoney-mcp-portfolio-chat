import os
import unittest
from typing import Any
from unittest.mock import MagicMock, patch

from portfolio_chat.model_factory import create_chat_model


class ModelFactoryTests(unittest.TestCase):
  @patch("portfolio_chat.model_factory.init_chat_model")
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
      create_chat_model()

    init_chat_model.assert_called_once_with(
        model="gemini-2.5-flash",
        model_provider="google_genai",
        api_key="test-key",
        temperature=0.4
    )

  @patch("portfolio_chat.model_factory.init_chat_model")
  def test_rejects_empty_provider(self, init_chat_model: MagicMock) -> None:
    with patch.dict(os.environ, {"MODEL_PROVIDER": "  "}, clear=True), self.assertRaisesRegex(
        RuntimeError, "must not be empty"
    ):
      create_chat_model()
    init_chat_model.assert_not_called()

  @patch("portfolio_chat.model_factory.init_chat_model")
  def test_rejects_unreplaced_api_key_placeholder(
      self,
      init_chat_model: MagicMock,
  ) -> None:
    with patch.dict(
        os.environ,
        {"MODEL_API_KEY": "your_provider_api_key"},
        clear=True,
    ), self.assertRaisesRegex(RuntimeError, "placeholder"):
      create_chat_model()
    init_chat_model.assert_not_called()

  @patch("portfolio_chat.model_factory.init_chat_model")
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
      create_chat_model()

    init_chat_model.assert_called_once_with(
        model="provider-model",
        model_provider="openai",
        api_key="provider-key",
    )

  @patch("portfolio_chat.model_factory.init_chat_model")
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
          create_chat_model()

        expected_options: dict[str, Any] = {
            "model": model_name,
            "model_provider": provider,
            "api_key": "provider-key",
        }
        if provider == "anthropic":
          expected_options["temperature"] = 0.2
        init_chat_model.assert_called_once_with(**expected_options)
