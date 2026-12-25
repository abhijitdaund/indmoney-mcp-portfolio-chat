import os
import unittest
from unittest.mock import patch

from portfolio_chat.config import load_model_settings


class ModelSettingsTests(unittest.TestCase):
  def test_uses_google_defaults_when_no_provider_is_configured(self) -> None:
    with patch.dict(os.environ, {}, clear=True):
      settings = load_model_settings()

    self.assertEqual(settings.provider, "google_genai")
    self.assertEqual(settings.model, "gemini-2.5-flash")
    self.assertIsNone(settings.api_key)
    self.assertIsNotNone(settings.temperature)

  def test_unknown_provider_uses_generic_model_and_key(self) -> None:
    with patch.dict(
        os.environ,
        {
            "MODEL_PROVIDER": "ollama",
            "MODEL_NAME": "local-model",
            "MODEL_API_KEY": "local-key",
        },
        clear=True,
    ):
      settings = load_model_settings()

    self.assertEqual(settings.provider, "ollama")
    self.assertEqual(settings.model, "local-model")
    self.assertEqual(settings.api_key, "local-key")
    self.assertIsNone(settings.temperature)

  def test_unknown_provider_requires_a_generic_model_name(self) -> None:
    with (
        patch.dict(os.environ, {"MODEL_PROVIDER": "ollama"}, clear=True),
        self.assertRaisesRegex(RuntimeError, "Set MODEL_NAME"),
    ):
      load_model_settings()
