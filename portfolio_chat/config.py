import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class ModelProviderSettings:
  model_env: str
  api_key_env: str
  default_model: str
  temperature: float | None = None


@dataclass(frozen=True)
class ModelSettings:
  provider: str
  model: str
  api_key: str | None
  temperature: float | None


MODEL_PROVIDER_SETTINGS = {
    "google_genai": ModelProviderSettings(
        model_env="GEMINI_MODEL_NAME",
        api_key_env="GEMINI_API_KEY",
        default_model="gemini-2.5-flash",
        temperature=0.4,
    ),
    "openai": ModelProviderSettings(
        model_env="OPENAI_MODEL_NAME",
        api_key_env="OPENAI_API_KEY",
        default_model="gpt-6.1-sol",
    ),
    "anthropic": ModelProviderSettings(
        model_env="ANTHROPIC_MODEL_NAME",
        api_key_env="ANTHROPIC_API_KEY",
        default_model="claude-sonnet-4-6",
        temperature=0.2,
    ),
}


def load_model_settings() -> ModelSettings:
  provider = os.environ.get("MODEL_PROVIDER", "google_genai").strip().lower()
  if not provider:
    raise RuntimeError("MODEL_PROVIDER must not be empty.")

  provider_settings = MODEL_PROVIDER_SETTINGS.get(provider)
  generic_model_name = os.environ.get("MODEL_NAME", "").strip()
  generic_api_key = os.environ.get("MODEL_API_KEY", "").strip()
  if provider_settings is None:
    model_name = generic_model_name
    api_key = generic_api_key
  else:
    model_name = (
        os.environ.get(provider_settings.model_env, "").strip()
        or generic_model_name
        or provider_settings.default_model
    )
    api_key = (
        os.environ.get(provider_settings.api_key_env, "").strip()
        or generic_api_key
    )

  if not model_name:
    if provider_settings is None:
      raise RuntimeError(
          f"Set MODEL_NAME for model provider {provider!r}."
      )
    raise RuntimeError(
        f"Set {provider_settings.model_env} or MODEL_NAME for provider "
        f"{provider!r}."
    )
  if api_key in {"your_provider_api_key", "your_gemini_api_key_here"}:
    raise RuntimeError("Replace the model API key placeholder with a valid key.")

  return ModelSettings(
      provider=provider,
      model=model_name,
      api_key=api_key or None,
      temperature=provider_settings.temperature if provider_settings else None,
  )
